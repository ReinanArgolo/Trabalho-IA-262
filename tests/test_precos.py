"""Verifica a adaptação de observações reais ao contrato do motor."""

import os
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch

from segunda_parada.precos import lote_neon


class LoteNeonTest(unittest.TestCase):
    """Confere a seleção restrita e a proveniência das ofertas."""

    def test_ignora_sem_catalogo_e_preserva_identidade_e_preco_mais_recente(self):
        """Selecione preços por filial e embalagem, sem fabricar vínculo."""
        data = datetime(2026, 12, 4, 18, tzinfo=timezone.utc)
        base = {
            "lote_id": "lote-teste", "fonte": "fonte-teste", "data_lote": data,
            "cidade": "Itabuna", "filial": "Mercado", "endereco": "Centro",
            "filial_id": 1, "produto_embalagem_id": 2, "produto": "leite",
            "marca": "Exemplo", "variante": "integral UHT", "gtin": None,
            "quantidade": Decimal(1), "unidade": "l", "preco_centavos": 600,
            "observado_em": data, "registro_csv": 3,
        }
        linhas = [
            base,
            {**base, "preco_centavos": 650, "registro_csv": 2},
            {**base, "filial_id": 2, "endereco": "Bairro", "registro_csv": 4},
            {**base, "produto_embalagem_id": None, "registro_csv": 1},
        ]
        with (
            patch.dict(os.environ, {"DATABASE_URL": "postgresql://ficticio", "LOTE_PRECOS": "lote-teste"}),
            patch("segunda_parada.precos.psycopg.connect") as conectar,
        ):
            conexao = conectar.return_value.__enter__.return_value
            cursor = conexao.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = linhas
            lote = lote_neon("Itabuna")
        self.assertTrue(conexao.read_only)
        self.assertEqual(cursor.execute.call_args.args[1],
                         {"cidade": "Itabuna", "lote_id": "lote-teste",
                          "incluir_atualizacoes": False})
        self.assertEqual(lote["observacoes_sem_catalogo"], 1)
        self.assertEqual([oferta["filial_id"] for oferta in lote["ofertas"]], [1, 2])
        self.assertEqual(lote["ofertas"][0]["preco_centavos"], 600)
        self.assertEqual(lote["ofertas"][0]["unidade"], "L")
        self.assertEqual(lote["ofertas"][0]["observado_em"], data.isoformat())

    def test_atualizacao_preserva_lote_base_e_proveniencia_da_oferta(self):
        """Escolha o preço recente do mesmo SKU sem perder suas referências."""
        data = datetime(2026, 12, 4, 18, tzinfo=timezone.utc)
        base = {
            "lote_id": "base", "fonte": "histórica", "data_lote": data, "base": True,
            "cidade": "Itabuna", "filial_id": 1, "produto_embalagem_id": 2,
            "quantidade": Decimal(1), "unidade": "l", "preco_centavos": 600,
            "observado_em": data,
        }
        nova = {**base, "base": False, "lote_id": "novo", "fonte": "nova", "preco_centavos": 550}
        with (
            patch.dict(os.environ, {"DATABASE_URL": "postgresql://ficticio", "LOTE_PRECOS": "base"}),
            patch("segunda_parada.precos.psycopg.connect") as conectar,
        ):
            conexao = conectar.return_value.__enter__.return_value
            cursor = conexao.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [nova, base]
            lote = lote_neon("Itabuna", incluir_atualizacoes=True)
        self.assertEqual(lote["lote_id"], "base")
        self.assertEqual(lote["lotes_atualizados"], ["novo"])
        unica, = lote["ofertas"]
        self.assertEqual((unica["lote_id"], unica["fonte"], unica["preco_centavos"]),
                         ("novo", "nova", 550))
