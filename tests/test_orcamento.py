"""Verifica a busca em largura com preferências de marca e orçamento."""

import json
import unittest
from pathlib import Path

from segunda_parada.cesta import ajustar_orcamento


class OrcamentoTest(unittest.TestCase):
    """Exercita o cenário didático e as restrições da compra."""

    def setUp(self):
        """Carrega uma cópia isolada da cesta simulada."""
        caminho = Path(__file__).resolve().parents[1] / "exemplos" / "cesta_marcas.json"
        self.dados = json.loads(caminho.read_text(encoding="utf-8"))

    def test_camadas(self):
        """Confere zero, uma e duas trocas, o desempate e o orçamento inviável."""
        for limite, total, produtos in [(5400, 5400, []), (5000, 4700, ["feijão"]),
                                        (4300, 4200, ["leite", "feijão"]),
                                        (4100, 4200, ["leite", "feijão"])]:
            with self.subTest(limite=limite):
                resposta = ajustar_orcamento(**self.dados, orcamento_centavos=limite)
                plano = resposta["plano"]
                self.assertEqual(total, plano["total_centavos"])
                self.assertEqual(produtos, [t["produto"] for t in plano["trocas"]])
                self.assertEqual(plano["compras"][2]["marca"], "Original")
                if limite < total:
                    self.assertEqual(resposta["status"], "acima_do_orcamento")
                    self.assertEqual(resposta["excesso_minimo_centavos"], 100)
                else:
                    self.assertEqual(resposta["status"], "dentro_do_orcamento")

    def test_filiais(self):
        """Considera a taxa e sinaliza quando ela precisa ser informada."""
        for oferta in self.dados["lote"]["ofertas"]:
            if oferta["produto"] == "café":
                oferta["filial"] = "B"
        resposta = ajustar_orcamento(**self.dados, orcamento_centavos=5000)
        self.assertEqual(resposta["status"], "depende_do_deslocamento")
        self.assertEqual(resposta["alternativa_condicional"]["taxa_maxima_centavos"], 300)
        resposta = ajustar_orcamento(**self.dados, orcamento_centavos=5000, taxa_centavos=301)
        self.assertEqual(resposta["plano"]["total_centavos"], 4501)
        self.assertEqual(len(resposta["plano"]["trocas"]), 2)
        resposta = ajustar_orcamento(**self.dados, orcamento_centavos=5000, limite_filiais=1)
        self.assertEqual(resposta["status"], "sem_cobertura")

    def test_marca_livre_e_gtin(self):
        """Escolhe livremente uma marca sem preferência e preserva GTIN exigido."""
        cafe = self.dados["itens"][2]
        del cafe["marca"]
        resposta = ajustar_orcamento(**self.dados, orcamento_centavos=5000)
        self.assertEqual(resposta["plano"]["trocas"], [])
        self.dados["itens"][0]["gtin"] = "exato"
        resposta = ajustar_orcamento(**self.dados, orcamento_centavos=5000)
        self.assertEqual(resposta["status"], "sem_cobertura")
        self.assertEqual(resposta["sem_oferta"][0]["produto"], "leite")
