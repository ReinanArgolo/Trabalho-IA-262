"""Confere a coleta em segundo plano sem depender do portal ou do Neon."""

import unittest
from threading import Event
from unittest.mock import Mock

from httpx import ASGITransport, AsyncClient

from segunda_parada.api import criar_api
from segunda_parada.atualizacao import Atualizacoes
from segunda_parada.encontrados import encontrar_precos, ofertas_por_embalagem, termos_busca
from segunda_parada.precos import lote_simulado
from segunda_parada.sessao import Alteracao


class AtualizacaoTest(unittest.IsolatedAsyncioTestCase):
    """Valida o disparo, a deduplicação e o acompanhamento da busca."""

    async def test_melitta_sem_cadastro_fecha_a_cesta_sem_trocar_marca_ou_cidade(self):
        """Exercita chat e editor, marca exigida e pacote de tamanho observado."""
        base = {"cidade": "Itabuna", "filial_id": 1, "filial": "Mercado de teste",
                "fonte": "Portal de teste", "lote_id": "coleta-teste",
                "observado_em": "2026-12-07T23:00:00+00:00", "registro_csv": 1}
        cafe = {**base, "termo": "Melitta", "descricao": "CAFE MELITTA TRADICIONAL 500G",
                "gtin": "7891021006125", "quantidade": "500", "unidade": "g",
                "preco_centavos": 2549}
        acucar = {**base, "produto": "açúcar", "marca": "Baiano", "variante": "cristal",
                  "quantidade": "1", "unidade": "kg", "preco_centavos": 289}
        incompativeis = [
            {**cafe, "cidade": "Ilhéus"},
            {**cafe, "descricao": "FILTRO PARA CAFE MELITTA 500G"},
            {**cafe, "descricao": "CAFE MELITTA CAPSULAS 500G"},
            {**cafe, "descricao": "CAFE MELITTA TRADICIONAL", "quantidade": None},
            {**cafe, "descricao": "CAFE MELITA 500G"},
            {**cafe, "descricao": "CAFE BAHIA 500G"},
        ]
        lote = {**lote_simulado("Itabuna"), "ofertas": [acucar],
                "observacoes_brutas": [{**linha, "preco_centavos": 1}
                                       for linha in incompativeis] + [cafe]}
        alteracao = Alteracao(acao="atualizar", cidade="Itabuna", itens=[
            {"produto": "cafe", "marca": "Melita", "quantidade": "1", "unidade": "un",
             "termos_busca": ["café", "Melitta"]},
            {"produto": "açúcar", "quantidade": "2", "unidade": "kg"},
        ])
        app = criar_api(Mock(return_value=lote), Mock(return_value=alteracao))
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://teste") as c:
            turno = (await c.post("/api/chat", json={
                "cesta": {}, "mensagem": "Quero 1 Café Melita e dois quilos de açucar em itabuna",
            })).json()
            self.assertEqual(turno["cesta"]["itens"][0]["unidade"], "pct")
            self.assertEqual(turno["cesta"]["itens"][0]["marca"], "Melitta")
            turno["cesta"]["itens"][0]["unidade"] = "un"
            edicao = (await c.post("/api/comparar", json=turno["cesta"])).json()
            self.assertTrue(edicao["cesta_alterada"])
        for resposta in (turno, edicao):
            self.assertEqual(resposta["resultado"]["sem_oferta"], [])
            plano = resposta["resultado"]["planos"]["1"]
            self.assertEqual(plano["total_centavos"], 3127)
            self.assertEqual(plano["compras"][0]["embalagens"], 1)
            self.assertEqual(plano["compras"][0]["comprado"], 500)

    def test_gera_busca_curta_sem_liberar_marca_nem_gtin(self):
        """Permite um termo amplo, mas restringe uma busca que tem GTIN."""
        item = {"produto": "café", "marca": "Melitta", "termos_busca": ["café", "Melitta"]}
        self.assertEqual(termos_busca(item), ["café Melitta", "Melitta", "café"])
        self.assertEqual(termos_busca({**item, "gtin": "7891021006125"}), ["7891021006125"])

    async def test_cesta_de_itabuna_com_file_presunto_e_carne_suina(self):
        """Fecha as quantidades sem confundir filé, salgadinho e ração."""
        ofertas = [
            ("filé peito frango", "FILE DE PEITO DE FRANGO CONG 1KG", "1", "kg", 1800, "há 2h"),
            ("presunto fatiado", "PRESUNTO FATIADO 150GR", "150", "g", 700, "há 2h"),
            ("pernil suíno", "PERNIL SUINO KG", None, None, 1700, "há 2h · /kg"),
        ]
        observacoes = [
            {"termo": termo, "descricao": descricao, "quantidade": quantidade, "unidade": unidade,
             "preco_centavos": preco, "referencia_venda": referencia, "cidade": "Itabuna",
             "filial_id": 1, "filial": "Mercado de teste", "endereco": "Rua A",
             "gtin": f"789000000000{indice}", "fonte": "Portal de teste",
             "observado_em": "2026-12-07T23:00:00+00:00", "lote_id": "coleta-teste",
             "registro_csv": indice}
            for indice, (termo, descricao, quantidade, unidade, preco, referencia)
            in enumerate(ofertas, start=1)
        ]
        incompativeis = [
            {**observacoes[0], "descricao": "FILE DE PEITO DE FRANGO RESFRIADO 1KG"},
            {**observacoes[0], "descricao": "PEITO DE FRANGO CONGELADO COM OSSO 1KG"},
            {**observacoes[1], "descricao": "SALG PRESUNTO FATIADO 150G"},
            {**observacoes[1], "descricao": "APRESUNTADO FATIADO 150G"},
            {**observacoes[2], "termo": "carne de porco", "descricao": "RACAO PEDIGREE PORCO"},
            {**observacoes[2], "descricao": "PERNIL BOVINO KG"},
        ]
        lote = {**lote_simulado("Itabuna"), "tipo": "real", "ofertas": [],
                "observacoes_brutas": [{**linha, "preco_centavos": 1} for linha in incompativeis]
                + observacoes}
        itens = [
            {"produto": "peito de frango", "variante": "filé congelado", "quantidade": "1",
             "unidade": "kg", "termos_busca": ["peito de frango congelado"]},
            {"produto": "presunto", "quantidade": "250", "unidade": "g"},
            {"produto": "carne de porco", "quantidade": "1", "unidade": "kg"},
        ]
        app = criar_api(Mock(return_value=lote), Mock())
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://teste") as c:
            resposta = await c.post("/api/comparar", json={"cidade": "Itabuna", "itens": itens})
        self.assertEqual(resposta.status_code, 200)
        resultado = resposta.json()["resultado"]
        self.assertEqual(resultado["sem_oferta"], [])
        plano = resultado["planos"]["1"]
        self.assertEqual(plano["total_centavos"], 4900)
        self.assertEqual([linha["comprado"] for linha in plano["compras"]], [1000, 300, 1000])
        self.assertEqual([linha["registro_csv"] for linha in plano["compras"]], [1, 2, 3])

    def test_nao_confunde_codigo_de_peso_com_embalagem_ou_kg(self):
        """Mantém como evidência um presunto compatível cuja medida é incerta."""
        item = {"produto": "presunto", "quantidade": "250", "unidade": "g"}
        linha = {"termo": "presunto cozido", "descricao": "PRESUNTO COZIDO KG",
                 "filial_id": 1, "preco_centavos": 1799, "gtin": "2001111000007"}
        self.assertEqual(termos_busca(item), ["presunto", "presunto fatiado", "presunto cozido"])
        self.assertEqual(ofertas_por_embalagem([item], [linha]), [])
        observado = encontrar_precos([item], [linha])[0]["ofertas"][0]
        self.assertEqual(observado["formato_venda"], "kg_nao_confirmado")
        linha.update(descricao="PRESUNTO COZIDO", unidade="g", quantidade="250")
        self.assertEqual(ofertas_por_embalagem([item], [linha]), [])

    def test_coleta_posterior_vazia_preserva_observacoes_anteriores(self):
        """Mantém a reconsulta e cada tentativa quando não houve oferta calculável."""
        item = {"produto": "presunto", "unidade": "g", "quantidade": "250"}
        lote = {**lote_simulado("Itabuna"), "ofertas": []}
        coletor = Mock(side_effect=[
            {"presunto": {"status": "encontrado", "lote": "primeiro"}},
            {"presunto fatiado": {"status": "falhou"}},
            {"presunto cozido": {"status": "sem_resultados"}},
        ])
        fila = Atualizacoes(coletor, consultar=Mock(return_value=lote))
        busca, = fila.solicitar("Itabuna", [item])
        fila._fila.shutdown(wait=True)
        final = fila.status(busca["id"])
        self.assertTrue(final["houve_observacoes"])
        self.assertEqual(final["status"], "falhou")
        self.assertEqual([passo["status"] for passo in final["tentativas"]],
                         ["encontrado", "falhou", "sem_resultados"])

    def test_verificacao_do_portal_interrompe_as_alternativas(self):
        """Mantém a causa da falha e não tenta contornar a verificação."""
        item = {"produto": "achocolatado", "variante": "em pó", "marca": "Nescau",
                "unidade": "un", "quantidade": "1"}
        erro = {"status": "erro", "motivo": "verificacao_portal"}
        principal = termos_busca(item)[0]
        coletor = Mock(return_value={principal: erro})
        fila = Atualizacoes(coletor, cooldown_verificacao=60)
        busca, = fila.solicitar("Itabuna", [item])
        fila._fila.shutdown(wait=True)
        self.assertEqual(fila.status(busca["id"])["motivo"], "verificacao_portal")
        peso, = fila.solicitar("Itabuna", [{**item, "unidade": "g", "quantidade": "500"}])
        self.assertIsNone(peso["id"])
        self.assertEqual(peso["motivo"], "verificacao_portal")
        pausa, = fila.solicitar("Ilhéus", [{"produto": "café", "unidade": "pct",
                                           "quantidade": "1", "marca": "Melitta"}])
        self.assertIsNone(pausa["id"])
        self.assertEqual(pausa["motivo"], "verificacao_portal")
        coletor.assert_called_once_with("Itabuna", [principal])

    async def test_carne_por_peso_exige_unidade_de_venda_explicita(self):
        """Não contabiliza porção nem supõe que a descrição KG indique preço por kg."""
        observacao = {
            "cidade": "Itabuna", "termo": "carne do sol", "descricao": "CARNE DO SOL PICADA KG",
            "filial_id": 1, "filial": "Açougue", "endereco": "Rua A", "preco_centavos": 2283,
            "fonte": "Portal de teste", "observado_em": "2026-12-07T20:00:00+00:00",
            "lote_id": "novo", "registro_csv": 1, "referencia_venda": "há 9 horas",
        }
        lote = {**lote_simulado("Itabuna"), "tipo": "real", "observacoes_brutas": [
            observacao, {**observacao, "descricao": "CARNE DO SOL 150G PR", "filial_id": 2,
                         "quantidade": "150", "unidade": "g", "preco_centavos": 2690},
        ]}
        app = criar_api(Mock(return_value=lote), Mock())
        cesta = {"cidade": "Itabuna", "itens": [
            {"produto": "carne do sol", "quantidade": "2", "unidade": "kg"},
        ]}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://teste") as c:
            turno = (await c.post("/api/comparar?atualizar=false", json=cesta)).json()
            resultado = turno["resultado"]
            self.assertFalse(resultado["planos"])
            self.assertEqual(
                [o["formato_venda"] for o in resultado["precos_encontrados"][0]["ofertas"]],
                ["kg_nao_confirmado", "possivel_porcao"],
            )
            observacao["referencia_venda"] = "há 9 horas · /kg"
            turno = (await c.post("/api/comparar?atualizar=false", json=cesta)).json()
        plano = turno["resultado"]["planos"]["1"]
        self.assertEqual(plano["total_centavos"], 4566)
        self.assertEqual(plano["compras"][0]["comprado"], 2000)
        self.assertIsNone(plano["compras"][0]["embalagens"])
        self.assertIn("por kg", turno["resposta"])

    def test_tenta_alternativa_quando_a_primeira_so_traz_produto_incompativel(self):
        """Valida identidade e embalagem antes de dispensar o próximo termo."""
        principal, alternativa = "azeite extravirgem", "extravirgem"
        item = {"produto": "azeite", "variante": "extravirgem", "quantidade": "2",
                "unidade": "pct", "termos_busca": [principal, alternativa]}
        lote = {**lote_simulado("Itabuna"), "observacoes_brutas": []}

        def coletar(_cidade, termos):
            termo, = termos
            descricao = "OLEO MISTO EXTRAVIRGEM 500ML" if termo == principal else (
                "AZEITE EXTRAVIRGEM 500ML"
            )
            lote["observacoes_brutas"].append({
                "cidade": "Itabuna", "filial_id": 1, "filial": "A", "descricao": descricao,
                "termo": termo, "quantidade": "500", "unidade": "mL", "preco_centavos": 2699,
                "gtin": "7891000000000",
            })
            return {termo: {"status": "encontrado"}}

        coletor = Mock(side_effect=coletar)
        fila = Atualizacoes(coletor, consultar=Mock(return_value=lote))
        busca, = fila.solicitar("Itabuna", [item])
        fila._fila.shutdown(wait=True)
        final = fila.status(busca["id"])
        self.assertEqual([chamada.args[1] for chamada in coletor.call_args_list],
                         [[principal], [alternativa]])
        self.assertEqual(final["termo"], principal)
        self.assertEqual(final["status"], "coletado")
        self.assertEqual([t["compativel"] for t in final["tentativas"]], [False, True])

    def test_alternativas_ampliam_termo_sem_ampliar_identidade(self):
        """Gera termos flexíveis e só confirma marca e variante informadas."""
        item = {
            "produto": "leite", "variante": "sem lactose", "marca": "Betânia",
            "termos_busca": ["leite Betânia", "sem lactose Betânia"],
        }
        self.assertEqual(termos_busca(item), ["leite Betânia", "leite sem lactose Betânia",
                                            "sem lactose Betânia", "Betânia", "leite"])
        self.assertEqual(termos_busca({**item, "gtin": "7891000000000"}), ["7891000000000"])
        base = {"termo": "leite", "filial_id": 1, "unidade": "L", "quantidade": "1",
                "gtin": "7891000000000", "preco_centavos": 499}
        linhas = [{**base, "descricao": descricao} for descricao in (
            "LEITE CONDENSADO ZERO LACTOSE BETANIA 1L", "LEITE ZERO LACTOSE MARCA X 1L",
            "LEITE COM LACTOSE BETANIA 1L", "LEITE ZERO LACTOSE BETANIA 1L",
        )]
        ofertas = ofertas_por_embalagem([item], linhas)
        self.assertEqual([oferta["descricao"] for oferta in ofertas], [linhas[-1]["descricao"]])

    def test_timeout_na_abertura_nao_repete_variante_e_abre_circuito(self):
        """Identifica uma falha de acesso e pausa o portal após dois timeouts."""
        erro = {"status": "erro", "motivo": "timeout_portal", "etapa": "abrir_portal"}
        coletor = Mock(side_effect=lambda _cidade, termos: dict.fromkeys(termos, erro))
        fila = Atualizacoes(coletor, cooldown_verificacao=60)
        item = {"produto": "sabão", "variante": "neutro", "unidade": "pct", "quantidade": "1"}
        buscas = fila.solicitar("Itabuna", [item, {**item, "produto": "desinfetante"}])
        fila._fila.shutdown(wait=True)
        self.assertEqual([fila.status(busca["id"])["motivo"] for busca in buscas],
                         ["timeout_portal", "timeout_portal"])
        pausa, = fila.solicitar("Ilhéus", [{**item, "produto": "detergente"}])
        self.assertEqual(pausa["motivo"], "timeout_portal_pausado")
        self.assertIsNone(pausa["id"])
        coletor.assert_called_once_with("Itabuna", ["desinfetante neutro", "sabão neutro"])

    async def test_corrige_creamcraker_e_calcula_seis_pacotes_sem_cadastro(self):
        """Usa a embalagem real, sem promover uma descrição vaga ou de outro produto."""
        observacao = {
            "cidade": "Itabuna", "termo": "biscoito cream cracker",
            "descricao": "BISCOITO MARILAN CREAM CRACKER 350G",
            "filial_id": 1, "filial": "Loja A", "endereco": "Rua A",
            "preco_centavos": 399, "quantidade": "350", "unidade": "g",
            "gtin": "7896003738629",
            "fonte": "Portal de teste", "observado_em": "2026-12-07T20:00:00+00:00",
            "lote_id": "novo", "registro_csv": 1,
        }
        consultar = Mock(return_value={
            **lote_simulado("Itabuna"), "tipo": "real",
            "observacoes_brutas": [
                {**observacao, "cidade": "Ilhéus", "preco_centavos": 99},
                {**observacao, "quantidade": None, "preco_centavos": 99},
                {**observacao, "descricao": "FARINHA DE BISCOITO CREAM CRACKER 350G",
                 "preco_centavos": 99},
                observacao,
            ],
        })
        app = criar_api(consultar, Mock())
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://teste") as c:
            turno = (await c.post("/api/comparar?atualizar=false", json={
                "cidade": "Itabuna",
                "itens": [{"produto": "biscoito creamcraker", "quantidade": "6", "unidade": "pct"}],
            })).json()
        resultado = turno["resultado"]
        plano = resultado["planos"]["1"]
        self.assertEqual(plano["total_centavos"], 2394)
        self.assertEqual(plano["compras"][0]["descricao"], observacao["descricao"])
        self.assertEqual(plano["compras"][0]["registro_csv"], 1)
        self.assertFalse(resultado["sem_oferta"])
        self.assertEqual(resultado["origem"]["ofertas_identificadas_na_consulta"], 1)

    def test_preco_encontrado_respeita_variante_sem_lactose(self):
        """Aceita os rótulos equivalentes sem confundir derivados e leite comum."""
        descricoes = (
            "LEITE INTEGRAL ZERO LACTOSE 1L",
            "LEITE 0% LACTOSE 1L",
            "LEITE COND SEM LACTOSE 395G",
            "CREME DE LEITE SEM LACTOSE 200G",
            "LEITE SEM GORDURA COM LACTOSE 1L",
            "LEITE INTEGRAL 1L",
        )
        observacoes = [
            {"descricao": descricao, "termo": "leite sem lactose",
             "filial_id": indice, "preco_centavos": 499}
            for indice, descricao in enumerate(descricoes)
        ]
        encontrados = encontrar_precos(
            [{"produto": "leite", "variante": "sem lactose"}], observacoes,
        )
        self.assertEqual(
            [oferta["descricao"] for oferta in encontrados[0]["ofertas"]], list(descricoes[:2]),
        )

    async def test_cesta_incompleta_dispara_busca_somente_na_comparacao_explicita(self):
        """Não colete durante a prévia; reúna buscas reais num lote do trabalhador."""
        iniciou = Event()
        liberar = Event()

        def coletar(_cidade, termos):
            iniciou.set()
            liberar.wait(timeout=5)
            return {termo: {"status": "encontrado", "lote": "novo"} for termo in termos}

        coletor = Mock(side_effect=coletar)
        fila = Atualizacoes(coletor)
        interpretar = Mock(return_value=Alteracao(acao="atualizar", taxa_centavos=700))
        app = criar_api(lote_simulado, interpretar, atualizacoes=fila)
        itens = [{"produto": "pão de forma", "quantidade": "1", "unidade": "un"},
                 {"produto": "cenoura", "quantidade": "500", "unidade": "g"}]
        dados = {"cidade": "Ilhéus", "itens": itens}
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://teste") as c:
                previa = await c.post("/api/comparar?atualizar=false", json=dados)
                self.assertNotIn("atualizacoes", previa.json())
                coletor.assert_not_called()
                primeira = (await c.post("/api/comparar", json=dados)).json()
                self.assertFalse(primeira["resultado"]["planos"])
                self.assertTrue(iniciou.wait(timeout=2))
                segunda = (await c.post("/api/chat", json={
                    "cesta": dados, "mensagem": "Considere R$ 7 de deslocamento.",
                })).json()
                ids = [busca["id"] for busca in primeira["atualizacoes"]]
                self.assertEqual(ids, [busca["id"] for busca in segunda["atualizacoes"]])
                andamento = await c.get("/api/atualizacoes", params={"ids": ",".join(ids)})
                self.assertEqual([b["status"] for b in andamento.json()], ["em_coleta"] * 2)
                coletor.assert_called_once_with("Ilhéus", ["cenoura", "pão de forma"])
                liberar.set()
                fila._fila.shutdown(wait=True)
                fim = await c.get("/api/atualizacoes", params={"ids": ",".join(ids)})
                self.assertEqual([b["status"] for b in fim.json()], ["encontrado"] * 2)
        finally:
            liberar.set()
            fila._fila.shutdown(wait=True)

    async def test_preco_sem_catalogo_aparece_sem_virar_total(self):
        """Mostra preço e proveniência de produto novo, mantendo a cidade e o tipo."""
        observacao = {
            "cidade": "Ilhéus", "termo": "sabonete neutro",
            "descricao": "SABONETE NEUTRO EXEMPLO 90G", "filial_id": 1, "filial": "Loja A",
            "endereco": "Rua A", "preco_centavos": 399, "referencia_venda": "UN",
            "fonte": "Portal de teste", "observado_em": "2026-12-07T20:00:00+00:00",
            "lote_id": "novo", "registro_csv": 1,
        }
        consultar = Mock(return_value={
            **lote_simulado("Ilhéus"), "tipo": "real",
            "observacoes_brutas": [
                observacao,
                {**observacao, "cidade": "Itabuna", "preco_centavos": 99},
                {**observacao, "descricao": "SABÃO NEUTRO", "preco_centavos": 199},
            ],
        })
        app = criar_api(consultar, Mock())
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://teste") as c:
            turno = (await c.post("/api/comparar?atualizar=false", json={
                "cidade": "Ilhéus",
                "itens": [{"produto": "sabonete neutro", "quantidade": "2", "unidade": "un"}],
            })).json()
        resultado = turno["resultado"]
        self.assertFalse(resultado["planos"])
        self.assertEqual(resultado["precos_encontrados"][0]["ofertas"],
                         [{**observacao, "formato_venda": "unidade_nao_confirmada"}])
        self.assertIn("R$ 3,99", turno["resposta"])
