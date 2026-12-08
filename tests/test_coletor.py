"""Testes das regras de validação e normalização do coletor."""

import unittest
from unittest.mock import Mock

from playwright.sync_api import TimeoutError as PlaywrightTimeout

from segunda_parada.coletor import (
    BUSCA,
    CARTOES,
    _clicar_sem_avisos,
    _TempoAberturaPortal,
    consultar,
    extrair_observacao,
    preparar_cidade,
)


class ConsultaTest(unittest.TestCase):
    """Valida o reenvio do formulário sem acessar o portal em testes."""

    def test_timeout_de_navegacao_independe_da_carga_de_imagens(self):
        """Espera o DOM inicial e distingue timeout de busca sem resultados."""
        pagina = Mock(url="https://precodahora.ba.gov.br/")
        pagina.goto.side_effect = PlaywrightTimeout("sem resposta")
        with self.assertRaises(_TempoAberturaPortal):
            preparar_cidade(pagina, "Itabuna")
        self.assertEqual(pagina.goto.call_args.kwargs["wait_until"], "domcontentloaded")
        pagina.locator.assert_not_called()

    def test_fecha_anuncio_tardio_e_repete_clique_de_localizacao(self):
        """Recupera o menu interceptado por um anúncio já conhecido."""
        pagina, alvo = Mock(), Mock()
        app, manutencao = Mock(), Mock()
        pagina.locator.side_effect = [app, manutencao]
        fechar_app = app.get_by_role.return_value.first
        fechar_app.is_visible.return_value = True
        manutencao.first.is_visible.return_value = False
        alvo.click.side_effect = [PlaywrightTimeout("anúncio interceptou o clique"), None]
        eventos = []

        _clicar_sem_avisos(pagina, alvo, eventos)

        self.assertEqual(alvo.click.call_count, 2)
        fechar_app.click.assert_called_once()
        manutencao.first.click.assert_not_called()
        self.assertEqual(eventos[0]["motivo"], "aviso_tardio_fechado")

    def test_nao_reenvia_quando_portal_exige_verificacao_humana(self):
        """Interrompe a consulta em vez de repetir envios após o desafio."""
        pagina = Mock(url="https://precodahora.ba.gov.br/")
        campo = pagina.locator.return_value.first
        campo.get_attribute.return_value = "fake-sbar"
        confirmacao = pagina.get_by_text.return_value.filter.return_value.or_.return_value
        confirmacao = confirmacao.or_.return_value.locator.return_value.first

        def redirecionar(**_opcoes):
            pagina.url = "https://precodahora.ba.gov.br/challenge/"
            raise PlaywrightTimeout("sem resultado após o desafio")

        confirmacao.wait_for.side_effect = redirecionar
        with self.assertRaisesRegex(RuntimeError, "verificação humana"):
            consultar(pagina, "Itabuna", "presunto")
        pagina.locator.return_value.click.assert_called_once()

    def test_reenvia_uma_vez_se_o_primeiro_clique_nao_iniciar_a_busca(self):
        """Recupere o clique sem efeito, mantendo as validações de município."""
        pagina = Mock(url="https://precodahora.ba.gov.br/")
        campo, cartoes, botao = Mock(), Mock(), Mock()
        campo.first = campo
        campo.get_attribute.return_value = "fake-sbar"
        cartoes.locator.return_value = cartoes
        cartoes.first = cartoes
        cartoes.evaluate_all.return_value = [{"descricao": "Leite zero lactose 1 L"}]
        pagina.locator.side_effect = {BUSCA: campo, CARTOES: cartoes, "#fake-sbar-btn": botao}.get
        validacao = Mock()
        validacao.first = validacao
        validacao.filter.return_value = validacao
        validacao.locator.return_value = validacao
        validacao.or_.return_value = validacao
        validacao.count.return_value = 0
        validacao.wait_for.side_effect = [PlaywrightTimeout("sem navegação"), None, None]
        pagina.get_by_text.return_value = validacao
        eventos = []

        resultado = consultar(pagina, "Itabuna", "leite sem lactose", eventos=eventos)

        self.assertEqual(botao.click.call_count, 2)
        self.assertEqual(eventos[0]["motivo"], "formulario_sem_confirmacao")
        self.assertEqual(resultado, cartoes.evaluate_all.return_value)


class ExtracaoTest(unittest.TestCase):
    """Verifica a conversão de cartões do portal em observações confiáveis."""

    def setUp(self):
        """Prepara um cartão válido reutilizado pelos cenários do teste."""
        self.cartao = {
            "descricao": "ARROZ TIPO 1 EXEMPLO 1KG",
            "preco": "R$ 3,48",
            "gtin": "7896047200045",
            "venda": "há 26 minuto(s) e 53 segundo(s)",
            "loja": "MERCADO EXEMPLO",
            "endereco": "RODOVIA BR 415 S/N, ITABUNA",
        }

    def extrair(self, termo="arroz 1kg"):
        """Executa a extração usando o cartão preparado no caso de teste."""
        return extrair_observacao(
            self.cartao, "Itabuna", termo, "lote-teste", "2026-11-27T16:00:00+00:00",
        )

    def test_preco_em_centavos_e_referencia_original(self):
        """Conserva a referência da venda e converte o preço para centavos."""
        observacao, motivo = self.extrair()
        self.assertIsNone(motivo)
        self.assertEqual(observacao["preco_centavos"], 348)
        self.assertEqual(observacao["referencia_venda_exibida"], self.cartao["venda"])
        self.assertEqual(observacao["municipio_ibge"], "2914802")
        self.assertEqual(observacao["quantidade_embalagem"], "1")
        self.assertEqual(observacao["unidade_embalagem"], "kg")

    def test_coleta_retem_preco_explicito_por_kg_sem_inventar_embalagem(self):
        """Preserva o sufixo exibido junto ao preço, não o confunde com a descrição."""
        self.cartao.update(descricao="CARNE DO SOL PICADA KG", preco="R$ 22,83 / kg", gtin="")
        observacao, motivo = self.extrair("carne do sol")
        self.assertIsNone(motivo)
        self.assertEqual(observacao["preco_centavos"], 2283)
        self.assertEqual(observacao["quantidade_embalagem"], "")
        self.assertTrue(observacao["referencia_venda_exibida"].endswith("/ kg"))

    def test_interpreta_gr_como_gramas(self):
        """Normaliza a abreviação fiscal GR sem mudar o texto original."""
        self.cartao["descricao"] = "PRESUNTO FATIADO 150GR"
        observacao, motivo = self.extrair("presunto fatiado")
        self.assertIsNone(motivo)
        self.assertEqual(observacao["descricao_original"], self.cartao["descricao"])
        self.assertEqual(observacao["quantidade_embalagem"], "150")
        self.assertEqual(observacao["unidade_embalagem"], "g")

    def test_filial_de_outra_cidade_nao_entra_no_lote(self):
        """Descarta cartões cujo município não é o município consultado."""
        self.cartao["endereco"] = "RODOVIA BR 415, ILHÉUS"
        self.assertEqual(self.extrair(), (None, "filial_fora_do_municipio"))

    def test_municipio_do_endereco_pode_vir_sem_acento(self):
        """Aceita o município quando o portal omite seus acentos."""
        self.cartao["endereco"] = "RODOVIA BR 415, ILHEUS"
        observacao, motivo = extrair_observacao(
            self.cartao, "Ilhéus", "arroz 1kg", "lote-teste", "2026-11-27T16:00:00+00:00",
        )
        self.assertIsNone(motivo)
        self.assertEqual(observacao["municipio_ibge"], "2913606")

    def test_gtin_diferente_nao_entra_na_busca_exata(self):
        """Descarta um GTIN diferente do termo numérico pesquisado."""
        self.assertEqual(self.extrair("7890000000000"), (None, "gtin_diferente_da_consulta"))

    def test_multipack_nao_vira_embalagem_simples(self):
        """Evita inferir uma embalagem simples a partir de um multipack."""
        self.cartao["descricao"] = "CAFÉ EXEMPLO 2 X 500G"
        observacao, _ = self.extrair("café 500g")
        self.assertEqual(observacao["quantidade_embalagem"], "")
        self.assertEqual(observacao["unidade_embalagem"], "")

    def test_preco_nao_pode_conter_dois_valores(self):
        """Descarta cartões cujo texto mistura mais de um preço."""
        self.cartao["preco"] = "R$ 3,99 por R$ 3,48"
        self.assertEqual(self.extrair(), (None, "cartao_incompleto"))
