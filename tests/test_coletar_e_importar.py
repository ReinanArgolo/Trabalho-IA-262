"""Testes do comando que encadeia a coleta e a importação."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from segunda_parada.coletar_e_importar import main


class ColetaEImportacaoTest(unittest.TestCase):
    """Verifique o encaminhamento do lote e o registro do resultado da carga."""

    def setUp(self):
        """Prepare uma pasta que representa o lote salvo pelo coletor."""
        temporario = tempfile.TemporaryDirectory()
        self.addCleanup(temporario.cleanup)
        self.lote = Path(temporario.name)
        (self.lote / "relatorio.json").write_text("{}", encoding="utf-8")

    def _executar(self, codigo_coleta, status_importacao):
        with (
            patch.object(sys, "argv", ["coletar_e_importar", "--termo", "arroz", "--pedir-senha"]),
            patch("segunda_parada.coletar_e_importar.coletar_lote",
                  return_value=(self.lote, codigo_coleta)),
            patch("segunda_parada.coletar_e_importar.importar_lote",
                  return_value={"status": status_importacao}) as importar,
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            codigo = main()

        importar.assert_called_once_with(
            self.lote, tipo_dado="real", pedir_senha=True, arquivo_env=None,
        )
        resumo = json.loads((self.lote / "importacao.json").read_text(encoding="utf-8"))
        return codigo, resumo

    def test_importa_o_lote_salvo_e_registra_o_sucesso(self):
        """Registre o sucesso sem exigir um segundo comando."""
        codigo, resumo = self._executar(0, "importado")
        self.assertEqual(codigo, 0)
        self.assertEqual(resumo["status"], "importado")

    def test_falha_no_banco_preserva_o_relatorio_original(self):
        """Preserve a entrada para reimportação se o banco falhar."""
        codigo, resumo = self._executar(0, "erro")
        self.assertEqual(codigo, 1)
        self.assertEqual(resumo["status"], "erro")
        self.assertEqual((self.lote / "relatorio.json").read_text(encoding="utf-8"), "{}")

    def test_coleta_parcial_e_importada_sem_esconder_falha(self):
        """Grave o lote parcial e mantenha o código de saída de erro."""
        codigo, resumo = self._executar(1, "importado")
        self.assertEqual(codigo, 1)
        self.assertEqual(resumo["codigo_coleta"], 1)
