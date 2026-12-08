"""Testes unitários do classificador ID3 para correspondência sem GTIN."""

import unittest

from segunda_parada.id3 import (
    ExemploID3,
    avaliar_id3,
    classificar_id3,
    dividir_por_produto,
    entropia,
    extrair_atributos_par,
    ganho_informacao,
    treinar_id3,
)


class ID3Test(unittest.TestCase):
    """Verifica a indução da árvore, métricas e isolamento de grupos de teste."""

    def setUp(self):
        """Prepara pares rotulados agrupados por produto do piloto."""
        self.dataset = [
            ExemploID3(
                {"categoria_na_descricao": "sim", "marca_na_descricao": "sim", "medida_embalagem": "exata"},
                "sim",
                grupo="arroz",
            ),
            ExemploID3(
                {"categoria_na_descricao": "sim", "marca_na_descricao": "nao", "medida_embalagem": "exata"},
                "nao",
                grupo="arroz",
            ),
            ExemploID3(
                {"categoria_na_descricao": "sim", "marca_na_descricao": "sim", "medida_embalagem": "divergente"},
                "nao",
                grupo="feijão",
            ),
            ExemploID3(
                {"categoria_na_descricao": "nao", "marca_na_descricao": "sim", "medida_embalagem": "exata"},
                "nao",
                grupo="feijão",
            ),
            ExemploID3(
                {"categoria_na_descricao": "sim", "marca_na_descricao": "sim", "medida_embalagem": "exata"},
                "sim",
                grupo="café",
            ),
            ExemploID3(
                {"categoria_na_descricao": "sim", "marca_na_descricao": "nao", "medida_embalagem": "exata"},
                "nao",
                grupo="café",
            ),
        ]

    def test_entropia_e_ganho_informacao(self):
        """Confere o cálculo exato de entropia binária e redução de incerteza."""
        self.assertAlmostEqual(entropia(["sim", "nao"]), 1.0)
        self.assertAlmostEqual(entropia(["sim", "sim"]), 0.0)
        ganho = ganho_informacao(self.dataset, "marca_na_descricao")
        self.assertGreater(ganho, 0.0)

    def test_treina_classifica_e_avalia_isolando_produto(self):
        """Separa produtos inteiros entre treino e teste e valida as previsões."""
        treino, teste = dividir_por_produto(self.dataset, {"café"})
        self.assertEqual({ex.grupo for ex in treino}, {"arroz", "feijão"})
        self.assertEqual({ex.grupo for ex in teste}, {"café"})

        arvore = treinar_id3(treino)
        metricas = avaliar_id3(arvore, teste)
        self.assertEqual(metricas["acuracia"], 1.0)
        self.assertEqual(metricas["f1"], 1.0)

    def test_fallback_para_valor_nao_visto_no_treino(self):
        """Usa a classe majoritária do nó atual diante de um valor inédito."""
        arvore = treinar_id3(self.dataset)
        previsao = classificar_id3(
            arvore,
            {"categoria_na_descricao": "sim", "marca_na_descricao": "sim", "medida_embalagem": "proxima"},
        )
        self.assertIn(previsao, {"sim", "nao"})

    def test_extrair_atributos_par_sem_gtin(self):
        """Extrai atributos discretos a partir de observação e item do catálogo."""
        obs = {
            "descricao_original": "CAFE TORRADO MOIDO PILAO 500G",
            "quantidade_embalagem": "500",
            "unidade_embalagem": "g",
        }
        cat = {
            "categoria": "café",
            "marca": "Pilão",
            "variante": "tradicional",
            "quantidade": 500,
            "unidade": "g",
        }
        atributos = extrair_atributos_par(obs, cat)
        self.assertEqual(atributos["categoria_na_descricao"], "sim")
        self.assertEqual(atributos["marca_na_descricao"], "sim")
        self.assertEqual(atributos["unidade_igual"], "sim")
        self.assertEqual(atributos["medida_embalagem"], "exata")