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

    def test_embalagem_e_conteudo_nao_se_confundem_com_quantidade_pedida(self):
        """Conta duas latas de 370 g e rejeita sachê, lata menor e tipo desconhecido."""
        item = {"produto": "feijão", "quantidade": "2", "unidade": "un",
                "tipo_embalagem": "lata", "conteudo_embalagem": {"quantidade": "370", "unidade": "g"}}
        oferta = {"produto": "feijão", "cidade": "Itabuna", "filial": "A",
                  "quantidade": "0.370", "unidade": "kg", "preco_centavos": 850}
        opcoes = [
            {**oferta, "descricao": "FEIJÃO SACHÊ 370 G", "preco_centavos": 450},
            {**oferta, "descricao": "FEIJÃO LATA 300 G", "quantidade": "0.300"},
            {**oferta, "descricao": "FEIJÃO 370 G", "preco_centavos": 600},
            {**oferta, "descricao": "FEIJÃO LATA 370 G"},
        ]
        dados = {**self.dados, "itens": [item], "lote": {**self.dados["lote"], "ofertas": opcoes}}
        plano = comparar_cesta(**dados)["planos"][1]
        self.assertEqual(plano["total_centavos"], 1700)
        confirma, = plano["compras"]
        self.assertEqual((confirma["embalagens"], confirma["comprado"]), (2, 740))

    def test_reconhece_atributo_do_catalogo_sem_aceitar_subtipos_distintos(self):
        """Casa zero lactose com sem lactose, sem tratar cápsulas como café padrão."""
        oferta = {"cidade": "Itabuna", "filial": "A", "quantidade": 1,
                  "preco_centavos": 599, "unidade": "L"}
        itens = [{"produto": "leite", "variante": "sem lactose", "quantidade": 2, "unidade": "L"}]
        leite = {**oferta, "produto": "leite", "variante": "UHT ZERO LACTOSE"}
        lote = {**self.dados["lote"], "ofertas": [leite]}
        self.assertEqual(comparar_cesta(itens, lote, "Itabuna")["planos"][1]["total_centavos"], 1198)
        itens = [{"produto": "café", "quantidade": 1, "unidade": "pct"}]
        lote["ofertas"] = [{**oferta, "produto": "café", "variante": "cápsulas"}]
        self.assertFalse(comparar_cesta(itens, lote, "Itabuna")["planos"])

    def test_preserva_preco_recente_quando_sku_aparece_em_duas_origens(self):
        """Impede um preço bruto mais antigo de substituir o preço recente do mesmo SKU."""
        recente = {**self.dados["lote"]["ofertas"][0], "gtin": "7891000000000",
                   "observado_em": "2026-12-05T12:00:00+00:00"}
        anterior = {**recente, "preco_centavos": 299,
                    "observado_em": "2026-12-04T12:00:00+00:00", "formato_venda": "embalagem"}
        lote = {**self.dados["lote"], "ofertas": [recente, anterior]}
        plano = comparar_cesta([self.dados["itens"][0]], lote, "Itabuna")["planos"][1]
        self.assertEqual(plano["total_centavos"], 1200)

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
