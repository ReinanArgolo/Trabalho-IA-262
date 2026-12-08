"""Testes unitários da clusterização K-Means para perfis de filiais."""

import unittest

from segunda_parada.kmeans import (
    PerfilFilial,
    agrupar_perfis_filiais,
    executar_kmeans,
    extrair_perfis_filiais,
)
from segunda_parada.precos import lote_simulado


class KMeansTest(unittest.TestCase):
    """Verifica convergência, reprodutibilidade e agrupamento de filiais."""

    def test_separa_clusters_bem_definidos(self):
        """Agrupa dois conjuntos distantes e converge de forma determinística."""
        pontos = [(1.0, 1.0), (1.05, 0.95), (1.5, 0.4), (1.55, 0.35)]
        resultado = executar_kmeans(pontos, k=2, semente=42)
        grupos = resultado["atribuicoes"]
        self.assertEqual(grupos[0], grupos[1])
        self.assertEqual(grupos[2], grupos[3])
        self.assertNotEqual(grupos[0], grupos[2])
        self.assertLess(resultado["inercia"], 0.1)

    def test_valida_parametros_invalidos(self):
        """Rejeita k maior que a amostra ou lista de pontos vazia."""
        with self.assertRaises(ValueError):
            executar_kmeans([], k=1)
        with self.assertRaises(ValueError):
            executar_kmeans([(1.0, 2.0)], k=2)

    def test_nao_compara_embalagens_ou_cidades_diferentes(self):
        """Calcule o índice pela embalagem do produto, sem referência de outra cidade."""
        primeira = {
            "produto": "café", "quantidade": 250, "unidade": "g", "filial": "A",
            "cidade": "Itabuna", "preco_centavos": 1000,
        }
        lote = {"ofertas": [
            primeira,
            {**primeira, "filial": "B", "quantidade": 500, "preco_centavos": 2000},
            {**primeira, "cidade": "Ilhéus", "preco_centavos": 500},
        ]}
        with self.assertRaises(ValueError):
            extrair_perfis_filiais(lote)
        perfis = extrair_perfis_filiais(lote, "Itabuna")
        self.assertEqual([perfil.indice_preco_medio for perfil in perfis], [1.0, 1.0])
        self.assertEqual([perfil.cobertura_itens for perfil in perfis], [0.5, 0.5])

    def test_extrai_e_agrupa_perfis_do_lote_simulado(self):
        """Extrai indicadores das filiais de Itabuna e separa perfis distintos."""
        lote = lote_simulado("Itabuna")
        perfis = extrair_perfis_filiais(lote, cidade="Itabuna")
        self.assertGreaterEqual(len(perfis), 2)

        perfis_sinteticos = [
            PerfilFilial("1", "Atacado Econômico", "Centro", 1.02, 0.95, 10),
            PerfilFilial("2", "Mercado Bairro Barato", "Bairro A", 1.05, 0.90, 9),
            PerfilFilial("3", "Empório Conveniência", "Bairro B", 1.38, 0.45, 4),
            PerfilFilial("4", "Mini Mercado Express", "Bairro C", 1.42, 0.40, 4),
        ]
        agrupados = agrupar_perfis_filiais(perfis_sinteticos, k=2, semente=7)
        clusters_por_id = {item["filial_id"]: item["cluster"] for item in agrupados}
        self.assertEqual(clusters_por_id["1"], clusters_por_id["2"])
        self.assertEqual(clusters_por_id["3"], clusters_por_id["4"])
        self.assertNotEqual(clusters_por_id["1"], clusters_por_id["3"])
