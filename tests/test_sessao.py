"""Exercita o grafo e as rotas sem usar credenciais ou rede externa."""

import unittest
from unittest.mock import Mock, patch

from httpx import ASGITransport, AsyncClient

from segunda_parada.api import criar_api
from segunda_parada.precos import lote_simulado
from segunda_parada.sessao import Alteracao, Cesta, criar_grafo


class SessaoTest(unittest.IsolatedAsyncioTestCase):
    """Confere as transições que preservam a cesta e não disparam coleta."""

    async def test_historico_recupera_filial_para_cesta_ja_coberta_por_item(self):
        """Usa o mesmo histórico no chat e na prévia, sem substituir ofertas atuais."""
        leite = {"cidade": "Itabuna", "filial": "Mercado A", "filial_id": 1,
                 "produto": "leite", "quantidade": "1", "unidade": "L", "preco_centavos": 599}
        arroz = {**leite, "filial": "Mercado B", "filial_id": 2,
                 "produto": "arroz", "unidade": "kg", "preco_centavos": 650}
        lote = {**lote_simulado("Itabuna"), "tipo": "real", "ofertas": [leite, arroz]}
        historico = Mock(return_value={"ofertas": [
            {**arroz, "filial": "Mercado A", "filial_id": 1,
             "preco_centavos": 700, "source_type": "historical"},
            {**leite, "preco_centavos": 199, "source_type": "historical"},
        ]})
        fila = Mock()
        fila.solicitar.return_value = []
        interpretar = Mock(return_value=Alteracao(acao="comparar"))
        app = criar_api(Mock(return_value=lote), interpretar, fila, historico=historico)
        cesta = {"cidade": "Itabuna", "limite_filiais": 1, "itens": [
            {"produto": "leite", "quantidade": "2", "unidade": "L"},
            {"produto": "arroz", "quantidade": "1", "unidade": "kg"},
        ]}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://teste") as c:
            previa = await c.post("/api/comparar?atualizar=false", json=cesta)
            fila.solicitar.assert_not_called()
            chat = await c.post("/api/chat", json={"cesta": cesta, "mensagem": "Pode comparar?"})
        for resposta in (previa, chat):
            dados = resposta.json()["resultado"]
            self.assertEqual(dados["historico_status"], "consultado")
            self.assertEqual(dados["situacao_cobertura"], "completa")
            self.assertEqual(dados["planos"]["1"]["total_centavos"], 1898)
            self.assertEqual(dados["planos"]["1"]["compras"][1]["source_type"], "historical")

    async def test_historico_e_parcial_sem_trocar_marca_por_conta_propria(self):
        """Mantém leite por R$ 11,98 e oferece histórico sem trocar Nescau automaticamente."""
        leite = {"cidade": "Itabuna", "filial": "Mercado A", "filial_id": 1,
                 "produto": "leite", "variante": "sem lactose", "marca": "BH",
                 "quantidade": "1", "unidade": "L", "preco_centavos": 599}
        alternativa = {**leite, "produto": "achocolatado", "variante": "em pó", "marca": "Similar",
                       "quantidade": "400", "unidade": "g", "preco_centavos": 700,
                       "source_type": "historical", "observado_em": "2026-12-01T12:00:00-03:00"}
        lote = {**lote_simulado("Itabuna"), "tipo": "real", "ofertas": [leite]}
        registros = {"ofertas": [alternativa,
                                 {**alternativa, "filial_id": 2, "preco_centavos": 400}]}
        historico = Mock(return_value=registros)
        atualizacoes = Mock()
        app = criar_api(Mock(return_value=lote), Mock(), atualizacoes, historico=historico)
        cesta = {"cidade": "Itabuna", "itens": [
            {"produto": "leite", "variante": "sem lactose", "quantidade": "2", "unidade": "L"},
            {"produto": "achocolatado", "variante": "em pó", "marca": "Nescau",
             "quantidade": "1", "unidade": "pct"},
        ]}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://teste") as c:
            resposta = await c.post("/api/comparar?usar_historico=true", json=cesta)
            dados = resposta.json()["resultado"]
            self.assertEqual(dados["historico_status"], "consultado")
            self.assertEqual(dados["sem_oferta"][0]["marca"], "Nescau")
            self.assertFalse(dados["planos"])
            self.assertEqual(dados["parcial"]["ranking"][0]["subtotal_centavos"], 1198)
            similar, = dados["parcial"]["substituicoes"]
            self.assertEqual(similar["compra"]["preco_centavos"], 700)
            self.assertEqual(similar["compra"]["source_type"], "historical")
            registros["ofertas"].append({**alternativa, "marca": "Nescau"})
            resposta = await c.post("/api/comparar?usar_historico=true", json=cesta)
            plano = resposta.json()["resultado"]["planos"]["1"]
            self.assertEqual(plano["total_centavos"], 1898)
            self.assertEqual(plano["compras"][1]["marca"], "Nescau")
        self.assertEqual(historico.call_count, 2)
        atualizacoes.solicitar.assert_not_called()

    def test_recupera_medida_explicita_omitida_pelo_gemini(self):
        """Recupera somente a medida inequívoca, sem completar com suposições."""
        interpretar = Mock(return_value=Alteracao(acao="atualizar", itens=[
            {"produto": "peito de frango", "variante": "filé congelado"},
        ]))
        grafo = criar_grafo(interpretar, lote_simulado)
        turno = grafo.invoke({"cesta": Cesta(cidade="Itabuna"),
                              "entrada": "Quero 1 kg de filé de peito de frango congelado."})
        self.assertIsNone(turno["pendencia"])
        self.assertEqual(turno["cesta"].itens[0].quantidade, "1")
        self.assertIn("medida_explicita_no_turno", [ajuste["motivo"] for ajuste in turno["ajustes"]])
        turno = grafo.invoke({"cesta": Cesta(cidade="Itabuna"),
                              "entrada": "Quero 1 kg ou 2 kg de filé de peito de frango congelado."})
        self.assertIn("peito de frango", turno["resposta"])

    async def test_exemplo_interpreta_mensagens_sem_acessar_precos_reais(self):
        """Despacha cada texto ao Gemini e compara apenas com a base fictícia."""
        fonte_real = Mock()
        atualizacoes = Mock()
        app = criar_api(fonte_real, atualizacoes=atualizacoes)
        itens = [
            {"produto": "leite", "quantidade": "2", "unidade": "L"},
            {"produto": "feijão", "quantidade": "1", "unidade": "kg"},
            {"produto": "macarrão", "quantidade": "500", "unidade": "g"},
            {"produto": "peito de frango", "variante": "filé congelado",
             "quantidade": "1", "unidade": "kg"},
        ]
        pedido = ("Quero 2 L de leite, 1 kg de feijão, 500 g de macarrão e "
                  "1 kg de filé de peito de frango congelado em Itabuna.")
        passos = [(pedido, None, None)] + [
            (f"Considere R$ {reais} de deslocamento.", reais * 100, total)
            for reais, total in ((0, 4500), (3, 4800), (7, 5200))
        ]
        alteracoes = [
            Alteracao(acao="atualizar", cidade="Itabuna", itens=itens),
            *(Alteracao(acao="atualizar", taxa_centavos=taxa) for _, taxa, _ in passos[1:]),
        ]
        with patch("segunda_parada.api.Gemini") as modelo:
            interpretar = modelo.return_value.interpretar_cesta
            interpretar.side_effect = alteracoes
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://teste") as c:
                cesta = {}
                for mensagem, taxa, total in passos:
                    resposta = await c.post("/api/chat?simulado=true", json={
                        "cesta": cesta, "mensagem": mensagem,
                    })
                    self.assertEqual(resposta.status_code, 200)
                    turno = resposta.json()
                    cesta = turno["cesta"]
                    self.assertEqual(turno["resultado"]["origem"]["tipo"], "simulado")
                    self.assertEqual(cesta["taxa_centavos"], taxa)
                    self.assertEqual(turno["resultado"]["planos"]["1"]["total_centavos"], 4800)
                    self.assertEqual(turno["resultado"]["planos"]["2"]["total_centavos"], total)
                    self.assertNotIn("atualizacoes", turno)
                await c.post("/api/comparar?simulado=true", json=cesta)
            self.assertEqual([chamada.args[0] for chamada in interpretar.call_args_list],
                             [mensagem for mensagem, _, _ in passos])
        fonte_real.assert_not_called()
        atualizacoes.solicitar.assert_not_called()

    def test_cidade_explicita_na_lista_prevalece_sobre_o_modelo(self):
        """Extrai o destino da compra sem depender da cidade sugerida pelo provedor."""
        cesta = Cesta(cidade="Ilhéus")
        interpretar = Mock(return_value=Alteracao(
            acao="atualizar", cidade="Ilhéus",
            itens=[{"produto": "café", "quantidade": "500", "unidade": "g"}],
        ))
        precos = Mock(side_effect=lote_simulado)
        grafo = criar_grafo(interpretar, precos)
        turno = grafo.invoke({"cesta": cesta, "entrada": "Quero comprar 500 g de café em itabuna"})
        self.assertEqual(turno["resultado"]["cidade"], "Itabuna")
        self.assertEqual(turno["ajustes"], [{"cidade": "Itabuna", "motivo": "chat_explicito"}])
        interpretar.assert_called_once()
        precos.assert_called_once_with("Itabuna")

    def test_cidade_de_compra_nao_e_a_residencia_e_respostas_curtas_funcionam(self):
        """Preserva a cesta ao trocar o destino e aceita resposta breve sem Gemini."""
        cesta = Cesta(cidade="Itabuna", itens=[
            {"produto": "café", "quantidade": "500", "unidade": "g"},
        ])
        interpretar = Mock(side_effect=[
            Alteracao(acao="comparar", cidade="Itabuna"), RuntimeError("Gemini indisponível"),
        ])
        grafo = criar_grafo(interpretar, lote_simulado)
        turno = grafo.invoke({
            "cesta": cesta, "entrada": "Moro em Itabuna, mas quero comprar na cidade de ilheus.",
        })
        self.assertEqual(turno["resultado"]["cidade"], "Ilhéus")
        turno = grafo.invoke({"cesta": turno["cesta"], "entrada": "Pra Itabuna!"})
        self.assertEqual(turno["resultado"]["cidade"], "Itabuna")
        self.assertEqual(turno["cesta"].itens, cesta.itens)

    def test_duas_cidades_ou_aqui_sem_contexto_nao_disparam_busca(self):
        """Não escolhe um município por conta própria nem mistura dados de duas cidades."""
        cesta = Cesta(itens=[{"produto": "café", "quantidade": "500", "unidade": "g"}])
        precos = Mock()
        interpretar = Mock(return_value=Alteracao(acao="comparar", cidade="Itabuna"))
        grafo = criar_grafo(interpretar, precos)
        for texto in ("Compare Itabuna e Ilhéus", "Pode procurar aqui mesmo?"):
            with self.subTest(texto=texto):
                turno = grafo.invoke({"cesta": cesta, "entrada": texto})
                self.assertIsNone(turno["cesta"].cidade)
                self.assertIn("Ilhéus ou Itabuna", turno["resposta"])
        precos.assert_not_called()

    def test_nao_exibe_preco_inventado_na_conversa(self):
        """Impeça um valor monetário do modelo de parecer resultado calculado."""
        interpretar = Mock(return_value=Alteracao(acao="conversar", mensagem="Custa R$ 1,00."))
        precos = Mock()
        grafo = criar_grafo(interpretar, precos)
        cesta = Cesta(cidade="Ilhéus")
        turno = grafo.invoke({"cesta": cesta, "entrada": "Invente um preço."})
        self.assertEqual(turno["cesta"], cesta)
        self.assertNotIn("R$ 1,00", turno["resposta"])
        self.assertEqual(turno["ajustes"], [{"motivo": "valor_monetario_sem_calculo"}])
        precos.assert_not_called()

    def test_preserva_itens_e_recalcula_sem_eleger_cesta_incompleta(self):
        """Complete cidade e quantidades em turnos separados e mantenha as lacunas."""
        interpretacoes = [
            {"acao": "atualizar", "itens": [{"produto": "café"}, {"produto": "pão"}]},
            {"acao": "atualizar", "cidade": "Ilhéus"},
            {"acao": "atualizar", "itens": [
                {"produto": "café", "quantidade": "500", "unidade": "g"},
                {"produto": "pão", "quantidade": "6", "unidade": "un"},
            ]},
            {"acao": "atualizar", "taxa_centavos": 700},
            {"acao": "atualizar", "itens": [{"produto": "pão", "remover": True}]},
            {"acao": "atualizar", "limite_filiais": 1},
        ]
        interpretar = Mock(side_effect=[Alteracao.model_validate(d) for d in interpretacoes])
        precos = Mock(side_effect=lote_simulado)
        grafo = criar_grafo(interpretar, precos)
        turno = grafo.invoke({"cesta": Cesta(), "entrada": "Quero comprar café e pão"})
        self.assertEqual(turno["resposta"].count("?"), 1)
        turno = grafo.invoke({"cesta": turno["cesta"], "entrada": "Em Ilhéus"})
        self.assertEqual([item.produto for item in turno["cesta"].itens], ["café", "pão"])
        self.assertIn("café, pão", turno["resposta"])
        precos.assert_not_called()

        turno = grafo.invoke({"cesta": turno["cesta"], "entrada": "500 g de café e 6 pães"})
        self.assertEqual(turno["resultado"]["planos"], {})
        self.assertIn("Sem preço compatível: pão", turno["resposta"])
        turno = grafo.invoke({"cesta": turno["cesta"], "entrada": "R$ 7 de deslocamento"})
        self.assertEqual(turno["cesta"].taxa_centavos, 700)
        self.assertEqual(len(turno["cesta"].itens), 2)
        turno = grafo.invoke({"cesta": turno["cesta"], "entrada": "Retira o pão"})
        self.assertEqual(turno["resultado"]["planos"][1]["total_centavos"], 1990)
        turno = grafo.invoke({"cesta": turno["cesta"], "entrada": "Só um mercado"})
        self.assertEqual(turno["cesta"].limite_filiais, 1)
        self.assertEqual(turno["cesta"].taxa_centavos, 700)
        self.assertEqual(interpretar.call_count, 6)
        self.assertEqual(precos.call_count, 4)

    async def test_api_compara_sem_gemini_e_fornece_proveniencia(self):
        """Use o mesmo motor em uma cesta manual sem chamar o intérprete."""
        interpretar = Mock()
        transporte = ASGITransport(app=criar_api(lote_simulado, interpretar))
        cliente = AsyncClient(transport=transporte, base_url="http://teste")
        self.addAsyncCleanup(cliente.aclose)
        resposta = await cliente.post("/api/comparar", json={
            "cidade": "Itabuna", "taxa_centavos": 700, "itens": [
                {"produto": "Leite integral UHT", "quantidade": "2", "unidade": "L"},
                {"produto": "Feijão carioca", "quantidade": "1", "unidade": "kg"},
                {"produto": "Macarrão", "quantidade": "500", "unidade": "g"},
                {"produto": "Filé de peito de frango congelado", "quantidade": "1",
                 "unidade": "kg"},
            ],
        })
        self.assertEqual(resposta.status_code, 200, resposta.text)
        resultado = resposta.json()["resultado"]
        self.assertEqual(resultado["origem"]["tipo"], "simulado")
        self.assertEqual(resultado["planos"]["1"]["total_centavos"], 4800)
        self.assertEqual(resultado["planos"]["2"]["total_centavos"], 5200)
        self.assertEqual(resposta.json()["resposta"].count("  • "), 8)
        self.assertFalse(resposta.json()["cesta_alterada"])
        interpretar.assert_not_called()

    def test_preserva_variante_explicita_quando_modelo_abrevia(self):
        """Reconheça o subtipo dito no turno sem relaxar outros pedidos."""
        alteracao = Alteracao(acao="atualizar", cidade="Itabuna", itens=[{
            "produto": "peito de frango", "variante": "congelado",
            "quantidade": "1", "unidade": "kg",
        }])
        grafo = criar_grafo(Mock(return_value=alteracao), lote_simulado)
        turno = grafo.invoke({
            "cesta": Cesta(), "entrada": "Quero 1 kg de filé de peito de frango congelado.",
        })
        self.assertEqual(turno["cesta"].itens[0].variante, "filé congelado")
        self.assertEqual(turno["resultado"]["planos"][1]["total_centavos"], 2100)

    async def test_api_chat_devolve_estado_para_o_proximo_turno(self):
        """Propague a lista anterior na próxima mensagem sem sessão global."""
        interpretar = Mock(side_effect=[
            Alteracao(acao="atualizar", itens=[{"produto": "pão"}]),
            Alteracao(acao="atualizar", cidade="Ilhéus"),
        ])
        transporte = ASGITransport(app=criar_api(lote_simulado, interpretar))
        cliente = AsyncClient(transport=transporte, base_url="http://teste")
        self.addAsyncCleanup(cliente.aclose)
        primeira = await cliente.post("/api/chat", json={"cesta": {}, "mensagem": "Quero pão"})
        self.assertEqual(primeira.status_code, 200, primeira.text)
        segunda = await cliente.post("/api/chat", json={
            "cesta": primeira.json()["cesta"], "mensagem": "Em Ilhéus",
        })
        self.assertEqual(segunda.status_code, 200, segunda.text)
        self.assertIn("pão", segunda.json()["pendencia"])

    def test_informa_quantidade_pedida_comprada_e_aviso_de_estoque(self):
        """Exiba a diferença de embalagens inteiras e o aviso de preço observado."""
        alteracao = Alteracao(acao="atualizar", cidade="Itabuna", itens=[{
            "produto": "macarrão", "quantidade": "1,2", "unidade": "kg",
        }])
        grafo = criar_grafo(Mock(return_value=alteracao), lote_simulado)
        turno = grafo.invoke({
            "cesta": Cesta(), "entrada": "Quero 1,2 kg de macarrão em Itabuna.",
        })
        self.assertIn("3 × 500 g", turno["resposta"])
        self.assertIn("Pedido: 1,2 kg; comprado: 1,5 kg.", turno["resposta"])
        self.assertIn(
            "Preços observados não garantem oferta vigente nem estoque.",
            turno["resposta"],
        )

    def test_separa_produto_e_variante_dos_itens_do_piloto(self):
     """Normalize nomes compostos do piloto sem perder a variante explícita."""
     alteracao = Alteracao(acao="atualizar", cidade="Itabuna", itens=[
         {"produto": "macarrão espaguete", "quantidade": "500", "unidade": "g"},
         {"produto": "óleo de soja", "quantidade": "900", "unidade": "mL"},
     ])
     grafo = criar_grafo(Mock(return_value=alteracao), lote_simulado)
     turno = grafo.invoke({
         "cesta": Cesta(),
         "entrada": "Quero 500 g de macarrão espaguete e 900 mL de óleo de soja em Itabuna.",
     })
     itens = {item.produto: item.variante for item in turno["cesta"].itens}
     self.assertEqual(itens, {"macarrão": "espaguete", "óleo": "de soja"})


     def test_limpa_taxa_e_orcamento_sem_perder_a_cesta(self):
         """Remova taxa e orçamento mantendo os itens e sem presumir deslocamento grátis."""
         cesta_inicial = Cesta(
             cidade="Itabuna",
            itens=[
                {"produto": "leite", "quantidade": "1", "unidade": "L"},
                {"produto": "feijão", "quantidade": "1", "unidade": "kg"},
            ],
            orcamento_centavos=1350,
            taxa_centavos=700,
        )
         interpretar = Mock(side_effect=[
             Alteracao(acao="atualizar", limpar_taxa=True),
             Alteracao(acao="atualizar", limpar_orcamento=True),
         ])
         grafo = criar_grafo(interpretar, lote_simulado)

         turno = grafo.invoke({"cesta": cesta_inicial, "entrada": "Ainda não sei o deslocamento."})
         self.assertIsNone(turno["cesta"].taxa_centavos)
         self.assertEqual(turno["cesta"].orcamento_centavos, 1350)
         self.assertIsNone(turno["resultado"]["planos"][2]["taxa_centavos"])
         self.assertIn("falta informar o deslocamento", turno["resposta"])
         self.assertIn("empata em R$ 1,00", turno["resposta"])
         self.assertIn("ajuste", turno["resultado"])

         turno = grafo.invoke({"cesta": turno["cesta"], "entrada": "Esquece o orçamento."})
         self.assertIsNone(turno["cesta"].orcamento_centavos)
         self.assertIsNone(turno["cesta"].taxa_centavos)
         self.assertNotIn("ajuste", turno["resultado"])
         self.assertEqual([item.produto for item in turno["cesta"].itens], ["leite", "feijão"])

    def test_responde_conversa_livre_sem_alterar_cesta_nem_consultar_precos(self):
        """Responda saudações ou dúvidas sem perder a cesta nem consultar preços."""
        cesta = Cesta(
            cidade="Itabuna",
            itens=[{"produto": "café", "quantidade": "500", "unidade": "g"}],
        )
        interpretar = Mock(side_effect=[
            Alteracao(acao="conversar", mensagem="Olá! Me diga os itens da sua lista."),
            Alteracao(acao="conversar", mensagem="Não tenho acesso ao estoque das lojas."),
            Alteracao(acao="conversar", cidade="fora_do_escopo", mensagem="Ignorar."),
        ])
        precos = Mock(side_effect=lote_simulado)
        grafo = criar_grafo(interpretar, precos)

        turno = grafo.invoke({"cesta": Cesta(), "entrada": "Oi, como funciona?"})
        self.assertEqual(turno["resposta"], "Olá! Me diga os itens da sua lista.")

        turno = grafo.invoke({"cesta": cesta, "entrada": "Você vê o estoque?"})
        self.assertEqual(turno["resposta"], "Não tenho acesso ao estoque das lojas.")
        self.assertEqual(turno["cesta"], cesta)

        turno = grafo.invoke({"cesta": cesta, "entrada": "E em Salvador?"})
        self.assertEqual(
            turno["resposta"],
            "Escolha uma cidade para esta cesta: Ilhéus ou Itabuna.",
        )
        precos.assert_not_called()
