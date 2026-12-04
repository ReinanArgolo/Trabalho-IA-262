"""Testes do contrato do LLM e do encaminhamento das intenções."""

import io
import json
import unittest
from unittest.mock import patch

from segunda_parada.chatbot import _responder
from segunda_parada.llm import Ollama
from segunda_parada.pedidos import PedidosColeta


class InterpretacaoLLMTest(unittest.TestCase):
    """Valide a integração sem depender de um modelo durante os testes unitários."""

    def setUp(self):
        """Prepare uma interpretação de café com marca explícita."""
        self.item = {
            "produto": "café", "variante": "", "embalagem": "500 g", "marca": "Marca X",
            "gtin": "", "recurso": "", "mesma_marca": False,
        }
        self.interpretacao = {
            "acao": "pedir", "cidade": "Itabuna", "itens": [self.item], "resposta": "",
        }
        self.llm = Ollama("http://localhost:11434", "llama3")

    def _interpretar(self, interpretacao):
        resposta = io.BytesIO(json.dumps({
            "message": {"content": json.dumps(interpretacao)},
        }).encode())
        historico = [{"role": "user", "content": "Quero saber o preço do café em Itabuna."}]
        with patch("segunda_parada.llm.urlopen", return_value=resposta) as abrir:
            resultado = self.llm.interpretar(historico, ["café"])
        requisicao = abrir.call_args.args[0]
        corpo = json.loads(requisicao.data)
        self.assertEqual(requisicao.full_url, "http://localhost:11434/api/chat")
        self.assertEqual(corpo["model"], "llama3")
        self.assertEqual(corpo["messages"][1:], historico)
        self.assertIn("itens", corpo["format"]["properties"])
        return resultado

    def test_aceita_uma_interpretacao_estruturada(self):
        """Envie o histórico ao servidor e aceite os campos previstos."""
        self.assertEqual(self._interpretar(self.interpretacao), self.interpretacao)

    def test_recusa_campo_de_execucao_injetado(self):
        """Rejeite uma mensagem do modelo com campo fora do contrato do item."""
        self.item["comando"] = "fora do contrato"
        with self.assertRaisesRegex(ValueError, "campos inesperados"):
            self._interpretar(self.interpretacao)

    def test_registra_a_mesma_marca_sem_criar_novo_pedido(self):
        """Delegue a decisão ao código e não à resposta livre do modelo."""
        pedidos = PedidosColeta()
        _, primeira = _responder(self.interpretacao, pedidos)
        item_repetido = {**self.item, "marca": "", "mesma_marca": True}
        texto, segunda = _responder({**self.interpretacao, "itens": [item_repetido]}, pedidos)
        self.assertEqual(segunda[0]["acao"], "reutilizar")
        self.assertEqual(primeira[0]["id"], segunda[0]["id"])
        self.assertIn("em andamento", texto)

    def test_ignora_gtin_gerado_pelo_modelo_sem_evidencia(self):
        """Use o GTIN exato apenas quando ele aparece em uma mensagem do usuário."""
        self.item["gtin"] = "0123456789012"
        pedidos = PedidosColeta()
        _, [sem_gtin] = _responder(self.interpretacao, pedidos, "Quero café da marca X.")
        _, [com_gtin] = _responder(self.interpretacao, pedidos, "Meu código é 0123456789012.")
        self.assertEqual(sem_gtin["gtin"], "")
        self.assertIn("gtin_nao_informado_pelo_usuario", sem_gtin["ajustes"])
        self.assertEqual(com_gtin["termo_busca"], "0123456789012")
