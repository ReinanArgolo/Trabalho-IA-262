"""Testes das decisões do chatbot sem consultar serviços externos."""

import unittest

from segunda_parada.pedidos import Cobertura, Pedido, PedidosColeta


class PedidosColetaTest(unittest.TestCase):
    """Verifique esclarecimentos, reaproveitamento e destinos das solicitações."""

    def setUp(self):
        """Inicie uma sessão independente para cada cenário."""
        self.pedidos = PedidosColeta()

    def test_marca_ausente_exige_esclarecimento(self):
        """Não abra uma busca sem conhecer a marca que deve ser mantida."""
        resultado = self.pedidos.decidir(Pedido("Itabuna", "café", mesma_marca=True))
        self.assertEqual(resultado["acao"], "esclarecer")
        self.assertEqual(self.pedidos.listar(), [])

    def test_repete_a_mesma_busca_sem_duplicar(self):
        """Reaproveite uma solicitação com restrições equivalentes normalizadas."""
        primeiro = self.pedidos.decidir(Pedido("Itabuna", "café", marca="Marca X"))
        segundo = self.pedidos.decidir(Pedido("itabuna", "CAFE", embalagem="500G", mesma_marca=True))
        self.assertEqual(segundo["acao"], "reutilizar")
        self.assertEqual(primeiro["id"], segundo["id"])
        self.assertEqual(len(self.pedidos.listar()), 1)

    def test_marca_e_municipio_diferentes_nao_reutilizam_o_pedido(self):
        """Separe localidades e marcas obrigatórias em pedidos distintos."""
        primeiro = self.pedidos.decidir(Pedido("Itabuna", "café", marca="Marca X"))
        outra_marca = self.pedidos.decidir(Pedido("Itabuna", "café", marca="Marca Y"))
        outra_cidade = self.pedidos.decidir(Pedido("Ilhéus", "café", marca="Marca X"))
        self.assertEqual(len({primeiro["id"], outra_marca["id"], outra_cidade["id"]}), 3)

    def test_mesma_marca_preserva_variante_e_embalagem_quando_omitidas(self):
        """Mantenha as restrições anteriores sem ignorar uma mudança explícita."""
        primeiro = self.pedidos.decidir(Pedido(
            "Ilhéus", "café", variante="extra forte", embalagem="250 g", marca="Marca X",
        ))
        mesmo = self.pedidos.decidir(Pedido("Ilhéus", "café", mesma_marca=True))
        outro = self.pedidos.decidir(Pedido(
            "Ilhéus", "café", embalagem="500 g", mesma_marca=True,
        ))
        self.assertEqual(mesmo["id"], primeiro["id"])
        self.assertNotEqual(outro["id"], primeiro["id"])
        self.assertEqual(outro["variante"], "extra forte")

    def test_cobertura_parcial_solicita_busca_e_recente_e_reaproveitada(self):
        """Busque dados parciais e use dados revisados recentes sem criar outro pedido."""
        arroz = Pedido("Ilhéus", "arroz", gtin="0123456789012")
        parcial = self.pedidos.decidir(arroz, Cobertura.PARCIAL)
        recente = self.pedidos.decidir(arroz, Cobertura.RECENTE)
        self.assertEqual(parcial["motivo"], "cobertura_parcial")
        self.assertEqual(parcial["termo_busca"], "0123456789012")
        self.assertEqual(recente["acao"], "usar_dados")
        self.assertEqual(len(self.pedidos.listar()), 1)

    def test_item_novo_e_capacidade_ausente_tem_destinos_distintos(self):
        """Não converta pedidos para revisão ou implementação em buscas autorizadas."""
        novo = self.pedidos.decidir(Pedido("Ilhéus", "biscoito"))
        recurso = self.pedidos.decidir(Pedido("Ilhéus", "banana", recurso="venda a granel"))
        self.assertEqual(novo["tipo"], "novo_produto")
        self.assertEqual(recurso["tipo"], "implementacao")
        self.assertNotIn("termo_busca", novo)
        self.assertNotIn("termo_busca", recurso)

    def test_busca_vazia_e_falha_ficam_registradas_separadamente(self):
        """Diferencie resultado vazio de falha e permita uma nova solicitação."""
        arroz = Pedido("Itabuna", "arroz")
        primeiro = self.pedidos.decidir(arroz)
        vazio = self.pedidos.simular_resultado(primeiro["id"], "sem_resultados")
        segundo = self.pedidos.decidir(arroz)
        falha = self.pedidos.simular_resultado(segundo["id"], "falhou")
        self.assertNotEqual(primeiro["id"], segundo["id"])
        self.assertEqual(vazio["status"], "sem_resultados")
        self.assertEqual(falha["status"], "falhou")
        self.assertTrue(falha["resultado_simulado"])
