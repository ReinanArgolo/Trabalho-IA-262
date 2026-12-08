"""Testes do contrato do LLM e do encaminhamento das intenções."""

import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from segunda_parada.chatbot import _responder
from segunda_parada.llm import Gemini
from segunda_parada.pedidos import PedidosColeta
from segunda_parada.sessao import Alteracao, Cesta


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
        self.llm = Gemini("chave-ficticia")

    def test_repete_uma_indisponibilidade_temporaria(self):
        """Repita HTTP 503 uma vez, sem exigir que a pessoa redigite o turno."""
        dados = {"candidates": [{"content": {"parts": [{"text": '{"acao":"conversar"}'}]}}]}
        erro = HTTPError("https://example.invalid", 503, "indisponível", {}, None)
        resposta = io.BytesIO(json.dumps(dados).encode())
        with (
            patch("segunda_parada.llm.urlopen", side_effect=[erro, resposta]) as abrir,
            patch("segunda_parada.llm.sleep"),
        ):
            alteracao = self.llm.interpretar_cesta("Olá", Cesta())
        self.assertEqual(alteracao.acao, "conversar")
        self.assertEqual(abrir.call_count, 2)

    def test_tempo_excedido_repete_sem_substituir_interpretacao(self):
        """Repete um timeout transitório e mantém a resposta do provedor."""
        dados = {"candidates": [{"content": {"parts": [{"text": '{"acao":"conversar"}'}]}}]}
        resposta = io.BytesIO(json.dumps(dados).encode())
        with (
            patch("segunda_parada.llm.urlopen", side_effect=[TimeoutError(), resposta]) as abrir,
            patch("segunda_parada.llm.sleep"),
        ):
            self.assertEqual(self.llm.interpretar_cesta("Olá", Cesta()).acao, "conversar")
        self.assertEqual(abrir.call_count, 2)

    def _interpretar(self, interpretacao):
        resposta = io.BytesIO(json.dumps({
            "candidates": [{"content": {"parts": [{"text": json.dumps(interpretacao)}]}}],
        }).encode())
        historico = [
            {"role": "user", "content": "Estou em Itabuna."},
            {"role": "assistant", "content": "Qual produto você procura?"},
            {"role": "user", "content": "Quero saber o preço do café."},
        ]
        with patch("segunda_parada.llm.urlopen", return_value=resposta) as abrir:
            resultado = self.llm.interpretar(historico, ["café"])
        requisicao = abrir.call_args.args[0]
        corpo = json.loads(requisicao.data)
        self.assertEqual(
            requisicao.full_url,
            "https://generativelanguage.googleapis.com/v1beta/models/"
            "gemini-3.1-flash-lite:generateContent",
        )
        self.assertEqual(requisicao.get_header("X-goog-api-key"), "chave-ficticia")
        self.assertNotIn("chave-ficticia", requisicao.data.decode())
        self.assertEqual([turno["role"] for turno in corpo["contents"]], ["user", "model", "user"])
        self.assertIn("café", corpo["systemInstruction"]["parts"][0]["text"])
        config = corpo["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertIn("itens", config["responseJsonSchema"]["properties"])
        return resultado

    def test_aceita_uma_interpretacao_estruturada(self):
        """Envie o histórico ao servidor e aceite os campos previstos."""
        self.assertEqual(self._interpretar(self.interpretacao), self.interpretacao)

    def test_recusa_campo_de_execucao_injetado(self):
        """Rejeite uma mensagem do modelo com campo fora do contrato do item."""
        self.item["comando"] = "fora do contrato"
        with self.assertRaisesRegex(ValueError, "campos inesperados"):
            self._interpretar(self.interpretacao)

    def test_informa_cota_sem_expor_detalhes_da_api(self):
        """Não exponha credenciais ou o conteúdo do erro bruto do provedor."""
        erro_api = HTTPError("https://example.com", 429, "chave-ficticia", {}, None)
        with (
            patch("segunda_parada.llm.urlopen", side_effect=erro_api),
            self.assertRaisesRegex(RuntimeError, "HTTP 429.*cota") as erro,
        ):
            self.llm.interpretar([], [])
        self.assertNotIn("chave-ficticia", str(erro.exception))

    def test_recusa_resposta_sem_candidato(self):
        """Não interprete uma resposta bloqueada como lista vazia de produtos."""
        resposta = io.BytesIO(b'{"promptFeedback":{"blockReason":"SAFETY"}}')
        with (
            patch("segunda_parada.llm.urlopen", return_value=resposta),
            self.assertRaisesRegex(ValueError, "interpretação estruturada"),
        ):
            self.llm.interpretar([], [])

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

    def test_interpretar_cesta_envia_produtos_do_piloto_e_valida_alteracao(self):
        """Envia contexto e termos estruturados sem replicar limites locais."""
        alteracao = {
            "acao": "atualizar",
            "itens": [{"produto": "óleo", "variante": "de soja",
                       "quantidade": "900", "unidade": "mL", "termos_busca": ["óleo de soja"]}],
        }
        resposta = io.BytesIO(json.dumps({
            "candidates": [{"content": {"parts": [{"text": json.dumps(alteracao)}]}}],
        }).encode())
        with patch("segunda_parada.llm.urlopen", return_value=resposta) as abrir:
            resultado = self.llm.interpretar_cesta("Quero 900 mL de óleo de soja", Cesta())
        abrir.assert_called_once()
        corpo = json.loads(abrir.call_args.args[0].data)
        instrucao = corpo["systemInstruction"]["parts"][0]["text"]
        self.assertIn("Produtos de referência do piloto:", instrucao)
        self.assertIn("farinha de trigo", instrucao)
        self.assertIn("molho de tomate", instrucao)
        definicoes = corpo["generationConfig"]["responseJsonSchema"]["$defs"]
        campo = definicoes["EdicaoItem"]["properties"]["termos_busca"]
        self.assertEqual(campo, {"type": "array", "items": {"type": "string"}})
        self.assertIsInstance(resultado, Alteracao)
        self.assertEqual(resultado.itens[0].produto, "óleo")
        self.assertEqual(resultado.itens[0].termos_busca, ["óleo de soja"])
