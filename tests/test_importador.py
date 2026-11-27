"""Testes de validação do contrato entre o coletor e o importador."""

import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import psycopg

from segunda_parada.coletor import CAMPOS, URL
from segunda_parada.importador import _configurar_conexao, _ler_lote, importar_lote

_HORARIO = "2026-11-27T16:00:00+00:00"


class ValidacaoLoteTest(unittest.TestCase):
    """Confirme integridade, proveniência e compatibilidade com lotes antigos."""

    def setUp(self):
        """Prepare um lote sintético com uma consulta bem-sucedida e outra vazia."""
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.diretorio = Path(pasta.name)
        self.linha = dict.fromkeys(CAMPOS, "")
        self.linha.update(
            lote_id="teste",
            cidade="Ilhéus",
            municipio_ibge="2913606",
            consulta="arroz",
            descricao_original="Arroz Exemplo",
            loja="Mercado Exemplo",
            endereco="Rua Um, ILHEUS",
            preco_centavos="399",
            referencia_venda_exibida="há 2 horas",
            coletado_em=_HORARIO,
            fonte=URL,
        )
        self.relatorio = {
            "lote_id": "teste",
            "consultas": [
                {"cidade": "Ilhéus", "consulta": "arroz", "status": "ok", "aceitos": 1},
                {"cidade": "Itabuna", "consulta": "arroz", "status": "sem_resultados"},
            ],
        }

    def _ler(self):
        with (self.diretorio / "precos.csv").open("w", encoding="utf-8", newline="") as arquivo:
            escritor = csv.DictWriter(arquivo, fieldnames=CAMPOS)
            escritor.writeheader()
            escritor.writerow(self.linha)
        (self.diretorio / "relatorio.json").write_text(
            json.dumps(self.relatorio), encoding="utf-8",
        )
        resumo = {}
        _, consultas, observacoes = _ler_lote(self.diretorio, URL, resumo)
        return resumo, consultas, observacoes

    def test_aceita_lote_com_consulta_vazia_e_sem_gtin(self):
        """Aceite a consulta sem resultado e preserve a referência textual da venda."""
        resumo, consultas, observacoes = self._ler()
        self.assertEqual(consultas[("2914802", "arroz")], ("sem_resultados", None, 0))
        self.assertEqual(resumo["observacoes_validadas"], 1)
        self.assertEqual(len(resumo["sha256_csv"]), 64)
        self.assertEqual(observacoes[0][3][1:6], (None, None, None, 399, "há 2 horas"))

    def test_rejeita_endereco_de_outro_municipio(self):
        """Identifique o registro quando o endereço diverge da cidade consultada."""
        self.linha["endereco"] = "Rua Dois, Itabuna"
        with self.assertRaisesRegex(ValueError, r"Registro CSV 1.*município da consulta"):
            self._ler()

    def test_rejeita_csv_truncado_com_base_no_relatorio(self):
        """Rejeite o lote quando faltam observações registradas como aceitas."""
        self.relatorio["consultas"][0]["aceitos"] = 2
        with self.assertRaisesRegex(ValueError, "CSV tem 1, relatório informa 2"):
            self._ler()

    def test_rejeita_horario_sem_fuso(self):
        """Rejeite datas que o PostgreSQL poderia interpretar no fuso da sessão."""
        self.linha["coletado_em"] = "2026-11-27T16:00:00"
        with self.assertRaisesRegex(ValueError, "sem fuso"):
            self._ler()

    def test_conexao_por_arquivo_nao_expoe_credencial_no_erro(self):
        """Passe a URL ao driver sem incluí-la no diagnóstico do lote."""
        self._ler()
        arquivo_env = self.diretorio / ".env"
        url = "postgresql://usuario:senha-ficticia@local/neondb"
        arquivo_env.write_text(f"DATABASE_URL='{url}'\n", encoding="utf-8")
        with patch("psycopg.connect", side_effect=psycopg.OperationalError(url)) as conectar:
            resumo = importar_lote(self.diretorio, tipo_dado="real", arquivo_env=arquivo_env)
        conectar.assert_called_once_with(url)
        self.assertEqual(resumo["origem_conexao"], "arquivo_env")
        self.assertEqual(resumo["status"], "erro")
        self.assertNotIn(url, json.dumps(resumo))

    def test_arquivo_explicito_tem_prioridade_sobre_ambiente(self):
        """Use apenas o arquivo selecionado, sem expandir referências na URL."""
        arquivo_env = self.diretorio / ".env.teste"
        url = "postgresql://usuario:${VALOR}@local/neondb"
        arquivo_env.write_text(f"DATABASE_URL='{url}'\n", encoding="utf-8")
        with patch.dict(os.environ, {"DATABASE_URL": "outra-conexao", "VALOR": "outro"}):
            self.assertEqual(_configurar_conexao(arquivo_env), (url, "arquivo_env"))

    def test_env_do_diretorio_funciona_sem_exportar(self):
        """Encontre a URL local quando não houver configuração no ambiente."""
        (self.diretorio / ".env").write_text("DATABASE_URL='postgresql://local/neondb'\n")
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.diretorio)
        with patch.dict(os.environ, clear=True):
            conexao = _configurar_conexao(None)
            self.assertNotIn("DATABASE_URL", os.environ)
        self.assertEqual(conexao, ("postgresql://local/neondb", "arquivo_env"))
