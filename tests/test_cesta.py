"""Confere a otimização da cesta com uma enumeração independente."""

import json
import unittest
from itertools import product
from pathlib import Path

from segunda_parada.cesta import comparar_cesta


class CestaTest(unittest.TestCase):
    """Usa a cesta simulada de Itabuna para verificar os planos completos."""

    def setUp(self):
        """Carrega uma cópia independente do cenário para cada teste."""
        caminho = Path(__file__).resolve().parents[1] / "exemplos" / "cesta_itabuna.json"
        self.dados = json.loads(caminho.read_text(encoding="utf-8"))

    def test_enumeracao(self):
        """Confere as 16 distribuições, os totais e a atribuição escolhida."""
        subtotais = [(1200, 1400), (900, 700), (500, 600), (2400, 2100)]
        for taxa in (0, 300, 700):
            resultado = comparar_cesta(**self.dados, taxa_centavos=taxa)
            for numero in (1, 2):
                candidatos = {}
                for atribuicao in product(range(2), repeat=4):
                    if len(set(atribuicao)) == numero:
                        valor = sum(par[indice] for par, indice in zip(subtotais, atribuicao))
                        candidatos[atribuicao] = valor + (numero - 1) * taxa
                plano = resultado["planos"][numero]
                atribuicao = tuple(("A", "B").index(c["filial"]) for c in plano["compras"])
                self.assertEqual(candidatos[atribuicao], min(candidatos.values()))
                self.assertEqual(plano["total_centavos"], candidatos[atribuicao])
            self.assertEqual(resultado["taxa_de_empate_centavos"], 300)

    def test_taxa_desconhecida(self):
        """Mantém o subtotal dividido separado do custo final desconhecido."""
        plano = comparar_cesta(**self.dados)["planos"][2]
        self.assertEqual(plano["subtotal_centavos"], 4500)
        self.assertIsNone(plano["total_centavos"])

    def test_quantidade_e_limite(self):
        """Arredonda pacotes inteiros e respeita o limite de uma filial."""
        self.dados["itens"] = [{"produto": "macarrão", "quantidade": 1.2, "unidade": "kg"}]
        planos = comparar_cesta(**self.dados, limite_filiais=1)["planos"]
        self.assertEqual(set(planos), {1})
        compra, = planos[1]["compras"]
        self.assertEqual((compra["embalagens"], compra["comprado"]), (3, 1500))
        self.assertEqual(planos[1]["total_centavos"], 1500)

    def test_lacunas(self):
        """Ignora marcas incompatíveis e ofertas de outra cidade."""
        self.dados["itens"][0]["marca"] = "Outra"
        oferta = self.dados["lote"]["ofertas"][0]
        self.dados["lote"]["ofertas"].append({**oferta, "marca": "Outra", "cidade": "Ilhéus"})
        resultado = comparar_cesta(**self.dados)
        self.assertFalse(resultado["planos"])
        self.assertEqual(resultado["sem_oferta"], self.dados["itens"][:1])

    def test_pacotes_contam_embalagens_e_lacunas_mostram_precos_parciais(self):
        """Calcule dois pacotes sem confundir embalagem com unidades avulsas."""
        dados = {**self.dados, "itens": [
            {"produto": "macarrão", "quantidade": 2, "unidade": "pct"},
            {"produto": "pão", "quantidade": 1, "unidade": "pct"},
        ]}
        resultado = comparar_cesta(**dados)
        self.assertFalse(resultado["planos"])
        self.assertEqual(resultado["sem_oferta"], dados["itens"][1:])
        parcial, = resultado["ofertas_parciais"]
        compra = parcial["compra"]
        self.assertEqual(parcial["indice"], 0)
        self.assertEqual((compra["solicitado"], compra["unidade_solicitada"]), (2, "pct"))
        self.assertEqual((compra["embalagens"], compra["comprado"], compra["subtotal_centavos"]),
                         (2, 1000, 1000))

    def test_outras_marcas_nao_substituem_marca_exigida(self):
        """Mostre marcas disponíveis, sem incluí-las no plano da cesta original."""
        produto = {"produto": "macarrão", "quantidade": 2, "unidade": "pct",
                   "marca": "Inexistente"}
        resultado = comparar_cesta(**{**self.dados, "itens": [produto]})
        self.assertFalse(resultado["planos"])
        self.assertFalse(resultado["ofertas_parciais"])
        alternativa, = resultado["outras_marcas"]
        self.assertEqual(alternativa["marca_pedida"], "Inexistente")
        self.assertTrue(alternativa["marcas_disponiveis"])

    def test_mesmo_nome_nao_funde_filiais_distintas(self):
        """Separe duas lojas homônimas pelo ID, não pelo rótulo exibido."""
        leite, feijao = self.dados["itens"][:2]
        lote = self.dados["lote"]
        ofertas = lote["ofertas"]
        lote["ofertas"] = [
            {**oferta, "filial": "Mercado", "filial_id": indice + 1}
            for indice, oferta in enumerate(
                next(o for o in ofertas if o["produto"] == item["produto"])
                for item in (leite, feijao)
            )
        ]
        dados = {"itens": [leite, feijao], "lote": lote, "cidade": "Itabuna"}
        self.assertFalse(comparar_cesta(**dados, limite_filiais=1)["planos"])
        planos = comparar_cesta(**dados, taxa_centavos=700)["planos"]
        self.assertEqual(set(planos), {2})
        self.assertEqual({compra["filial_id"] for compra in planos[2]["compras"]}, {1, 2})
