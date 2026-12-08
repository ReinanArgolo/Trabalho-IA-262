"""Coleta preços exibidos pela interface pública do Preço da Hora Bahia."""

import argparse
import csv
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

URL = "https://precodahora.ba.gov.br/"
CIDADES = {"Ilhéus": "2913606", "Itabuna": "2914802"}
CARTOES = '[id^="card_list_"]'
BUSCA = "#top-sbar:visible, #fake-sbar-produtos:visible, #fake-sbar:visible"
SEM_RESULTADOS = re.compile(
    r"nenhum (?:produto|resultado)(?: encontrado)?|não (?:foram encontrados|encontramos) "
    r"(?:produtos|resultados)|exibindo 0 resultados",
    re.IGNORECASE,
)
RESUMO = re.compile(r"consulta realizada com sucesso|você buscou produtos", re.IGNORECASE)
CAMPOS = (
    "lote_id", "cidade", "municipio_ibge", "consulta", "descricao_original", "gtin",
    "quantidade_embalagem", "unidade_embalagem", "loja", "endereco",
    "preco_centavos", "referencia_venda_exibida", "coletado_em", "fonte",
)
CARTOES_JS = """
cards => cards.map(card => {
    const text = (selector) => card.querySelector(selector)?.innerText.trim() ?? "";
    const row = (icon) => card.querySelector(icon)?.parentElement.innerText.trim() ?? "";
    return {
        descricao: text(".product-title"),
        preco: text(".product-price"),
        gtin: card.querySelector(".search-gtin")?.dataset.gtin ?? "",
        venda: row(".fa-calendar"),
        loja: row(".fa-building"),
        endereco: row(".fa-map-signs")
    };
})
"""


class _VerificacaoPortal(RuntimeError):
    """Identifica a exigência de confirmação humana antes de novas consultas."""


class _TempoAberturaPortal(RuntimeError):
    """Identifica atraso de navegação antes de selecionar cidade ou buscar."""


TIMEOUT_PORTAL = "timeout_portal"
TIMEOUT_PORTAL_PAUSADO = "timeout_portal_pausado"


def _verificar_desafio(url):
    if urlsplit(url).path.rstrip("/") == "/challenge":
        raise _VerificacaoPortal("O portal exigiu verificação humana para continuar.")


def normalizar(texto):
    """Remove diferenças de caixa, acentuação e espaços nas comparações.

    Args:
        texto: Texto que será usado em uma comparação normalizada.

    Returns:
        O texto em caixa baixa, sem acentos e sem espaços nas extremidades.
    """
    decomposicao = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(char for char in decomposicao if not unicodedata.combining(char)).strip()


def agora():
    """Retorna o horário UTC atual no formato ISO 8601, com precisão de segundos.

    Returns:
        Data e hora atual com informação explícita de fuso horário.
    """
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def extrair_observacao(cartao, cidade, termo, lote_id, coletado_em):
    """Valida um cartão do portal e converte seus dados em uma observação.

    Args:
        cartao: Dados textuais extraídos de um cartão exibido pelo portal.
        cidade: Município selecionado para a consulta.
        termo: GTIN ou descrição usada na busca.
        lote_id: Identificador do lote de coleta.
        coletado_em: Instante UTC em que a consulta foi concluída.

    Returns:
        Um par ``(observação, None)`` quando aceito ou ``(None, motivo)``
        quando o cartão deve ser descartado.

    """
    endereco = cartao["endereco"]
    linha, separador, municipio = endereco.rpartition(",")
    if not separador or not linha.strip() or not municipio.strip():
        return None, "municipio_nao_confirmado"
    if normalizar(municipio) != normalizar(cidade):
        return None, "filial_fora_do_municipio"

    preco = re.fullmatch(
        r"R\$\s*(\d{1,3}(?:\.\d{3})+|\d+),(\d{2})"
        r"(?:\s*((?:/|por\s+)\s*(?:kg|embalagem|pacote|unidade|un\.?)))?",
        cartao["preco"], flags=re.IGNORECASE,
    )
    if not preco or not cartao["descricao"] or not cartao["loja"] or not cartao["venda"]:
        return None, "cartao_incompleto"
    centavos = int(preco[1].replace(".", "")) * 100 + int(preco[2])
    if centavos <= 0:
        return None, "preco_invalido"

    gtin = cartao["gtin"].strip()
    if not re.fullmatch(r"(?:[0-9]{8}|[0-9]{12,14})", gtin) or not gtin.strip("0"):
        gtin = ""
    if termo.isdecimal() and gtin != termo:
        return None, "gtin_diferente_da_consulta"

    # Só inferir o tamanho se houver uma única medida e não for um multipack.
    descricao = cartao["descricao"]
    medidas = re.findall(
        r"(\d+(?:[,.]\d+)?)\s*(kg|ml|gr?|l)\b", descricao, flags=re.IGNORECASE,
    )
    quantidade, unidade = "", ""
    if len(medidas) == 1 and not re.search(r"\d\s*[x×]\s*\d", descricao, re.IGNORECASE):
        quantidade, unidade = medidas[0]
    unidade = unidade.lower()
    return {
        "lote_id": lote_id, "cidade": cidade, "municipio_ibge": CIDADES[cidade],
        "consulta": termo, "descricao_original": descricao, "gtin": gtin,
        "quantidade_embalagem": quantidade.replace(",", "."),
        "unidade_embalagem": "g" if unidade == "gr" else unidade,
        "loja": cartao["loja"], "endereco": endereco, "preco_centavos": centavos,
        "referencia_venda_exibida": " · ".join(filter(None, (cartao["venda"], preco[3]))),
        "coletado_em": coletado_em,
        "fonte": URL,
    }, None


def _clicar_sem_avisos(page, alvo, eventos):
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    try:
        alvo.click(timeout=3500)
    except PlaywrightTimeout:
        anuncios = (
            page.locator("#modal-baixar-app").get_by_role("button", name="Fechar").first,
            page.locator("#modal-popup-manutencao [data-bs-dismiss=modal]").first,
        )
        fechou = False
        for fechar in anuncios:
            if fechar.is_visible():
                fechar.click()
                fechou = True
        if not fechou:
            raise
        if eventos is not None:
            eventos.append({"motivo": "aviso_tardio_fechado", "registrado_em": agora()})
        alvo.click()


def preparar_cidade(page, cidade, *, eventos=None):
    """Seleciona no portal o município usado pela consulta atual.

    Args:
        page: Página Playwright que será configurada.
        cidade: Município que deve ficar selecionado.
        eventos: Lista opcional que registra avisos fechados durante a seleção.

    Raises:
        RuntimeError: Se o portal estiver indisponível ou selecionar outro
            município.
    """
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import expect

    try:
        resposta = page.goto(URL, wait_until="domcontentloaded")
    except PlaywrightTimeout as erro:
        _verificar_desafio(page.url)
        raise _TempoAberturaPortal("O portal não abriu a tempo.") from erro
    _verificar_desafio(page.url)
    if resposta is None or not resposta.ok:
        codigo = resposta.status if resposta else "sem resposta"
        raise RuntimeError(f"Portal indisponível: {codigo}")

    opcoes = page.locator(".btn-options")
    localizacao = page.get_by_role("button", name="LOCALIZAÇÃO")
    _clicar_sem_avisos(page, opcoes, eventos)
    try:
        expect(localizacao).to_be_in_viewport(timeout=3000)
    except AssertionError:
        # Um clique prematuro pode acontecer antes de o menu responder ao JS.
        _clicar_sem_avisos(page, opcoes, eventos)
    _clicar_sem_avisos(page, localizacao, eventos)
    centro = page.get_by_role("button", name="Usar centro do município")
    campo = page.locator(".sbar-municipio")
    _clicar_sem_avisos(page, centro, eventos)
    try:
        campo.wait_for(state="visible", timeout=2500)
    except PlaywrightTimeout:
        # O Bootstrap pode ignorar a troca de janela durante a animação de abertura.
        if not centro.is_visible():
            raise
        _clicar_sem_avisos(page, centro, eventos)
        campo.wait_for(state="visible")
    _clicar_sem_avisos(page, campo, eventos)
    prefixo = normalizar(cidade[:4])
    campo.fill(prefixo[:3])
    campo.press(prefixo[3])
    opcao = page.locator(f'#sugerir-municipios .set-mun[data-codigo="{CIDADES[cidade]}"]')
    _clicar_sem_avisos(page, opcao, eventos)
    if normalizar(campo.input_value()) != normalizar(cidade):
        raise RuntimeError(f"Município selecionado não corresponde a {cidade}.")
    _clicar_sem_avisos(page, page.locator("#aplicar:not(.disabled)"), eventos)
    page.locator("#modal-regions").wait_for(state="hidden")


def consultar(page, cidade, termo, *, eventos=None):
    """Executa uma busca e extrai os cartões visíveis na primeira página.

    Args:
        page: Página Playwright já configurada para o município.
        cidade: Município usado para validar o cabeçalho dos resultados.
        termo: GTIN ou descrição a pesquisar.
        eventos: Lista opcional para registrar reenvios do formulário.

    Returns:
        Lista de dicionários com os dados brutos dos cartões encontrados.

    Raises:
        playwright.sync_api.TimeoutError: Se o portal não confirmar a busca
            e o município ou não exibir os cartões esperados.
        RuntimeError: Se o portal exigir confirmação humana.
    """
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    busca = page.locator(BUSCA).first
    url_inicial = page.url

    def enviar():
        busca.fill(termo)
        if busca.get_attribute("id") == "fake-sbar":
            _clicar_sem_avisos(page, page.locator("#fake-sbar-btn"), eventos)
        else:
            busca.press("Enter")

    cabecalho = page.get_by_text(RESUMO)
    # O portal pode ecoar a busca com a grafia sem acentos.
    resumo = cabecalho.filter(has_text=termo).or_(cabecalho.filter(has_text=normalizar(termo)))
    sem_resultados = page.get_by_text(SEM_RESULTADOS)
    confirmacao = resumo.or_(sem_resultados).locator("visible=true").first
    enviar()
    try:
        confirmacao.wait_for(timeout=6500)
    except PlaywrightTimeout:
        _verificar_desafio(page.url)
        # O formulário inicial pode aceitar o clique sem navegar nem iniciar a pesquisa.
        if page.url == url_inicial and busca.is_visible():
            if eventos is not None:
                eventos.append({"motivo": "formulario_sem_confirmacao", "registrado_em": agora()})
            enviar()
        try:
            confirmacao.wait_for()
        except PlaywrightTimeout:
            _verificar_desafio(page.url)
            raise
    page.get_by_text(
        re.compile(rf"centro\s+de\s+{re.escape(cidade)}\b", re.IGNORECASE)
    ).locator("visible=true").first.wait_for()
    if sem_resultados.locator("visible=true").count():
        return []
    cartoes = page.locator(CARTOES).locator("visible=true")
    cartoes.first.wait_for()
    return cartoes.evaluate_all(CARTOES_JS)


def gravar_lote(diretorio, observacoes, relatorio):
    """Grava as observações em CSV e o relatório da execução em JSON.

    Args:
        diretorio: Pasta do lote, que deve existir antes da chamada.
        observacoes: Iterable de observações normalizadas.
        relatorio: Dicionário serializável com o resultado das consultas.

    Raises:
        OSError: Se não for possível gravar os arquivos no diretório do lote.
    """
    with (diretorio / "precos.csv").open("w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=CAMPOS)
        escritor.writeheader()
        escritor.writerows(observacoes)
    (diretorio / "relatorio.json").write_text(
        json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )


def coletar_consulta(page, item, lote_id):
    """Coleta, valida e contabiliza os cartões de uma cidade e um termo.

    Args:
        page: Página Playwright usada na consulta.
        item: Dicionário mutável que identifica e resume a consulta.
        lote_id: Identificador compartilhado pelo lote atual.

    Returns:
        Iterável com as observações aceitas, sem duplicidades dentro da
        consulta.
    """
    cidade, termo = item["cidade"], item["consulta"]
    envios = []
    item["reenvios"] = envios
    item["etapa"] = "selecionar_cidade"
    preparar_cidade(page, cidade, eventos=envios)
    item["etapa"] = "consultar_produto"
    cartoes = consultar(page, cidade, termo, eventos=envios)
    item["etapa"] = "validar_cartoes"
    item["cartoes"] = len(cartoes)
    item["coletado_em"] = agora()
    observacoes = {}
    descartados = item["descartados"]
    for cartao in cartoes:
        linha, motivo = extrair_observacao(cartao, cidade, termo, lote_id, item["coletado_em"])
        if motivo:
            descartados[motivo] = descartados.get(motivo, 0) + 1
            continue
        observacoes[tuple(linha.values())] = linha

    item["aceitos"] = len(observacoes)
    item["duplicados"] = len(cartoes) - len(observacoes) - sum(descartados.values())
    if observacoes:
        item["status"] = "ok"
    elif cartoes:
        item["status"] = "sem_observacoes_validas"
    else:
        item["status"] = "sem_resultados"
    return observacoes.values()


def _termo_busca(valor: str) -> str:
    termo = valor.strip()
    if len(termo) < 3:
        raise argparse.ArgumentTypeError("Cada termo deve ter pelo menos três caracteres.")
    return termo


def adicionar_argumentos_coleta(parser: argparse.ArgumentParser) -> None:
    """Registra as opções de coleta usadas pelos comandos do projeto.

    Args:
        parser: Interpretador de argumentos que receberá as opções.
    """
    parser.add_argument("--cidade", action="append", choices=CIDADES,
                        help="Repetível; por padrão coleta nas duas cidades.")
    parser.add_argument("--termo", action="append", required=True, type=_termo_busca,
                        help="GTIN ou descrição específica. Repetir por produto.")
    parser.add_argument("--saida", type=Path, default=Path("output/playwright"))
    parser.add_argument("--visivel", action="store_true", help="Exibe o navegador.")


def coletar_lote(
    cidades: list[str] | None,
    termos: list[str],
    saida: Path,
    *,
    visivel: bool = False,
) -> tuple[Path, int]:
    """Executa as consultas e salva um lote local auditável.

    Args:
        cidades: Nomes dos municípios do piloto, ou None para consultar todos.
        termos: Termos ou GTINs já validados pelo comando chamador.
        saida: Diretório pai dos lotes da coleta.
        visivel: Se verdadeiro, exibe a janela do navegador.

    Returns:
        Caminho do lote e código: zero para coleta com observações e sem
        erros; um quando houve falha ou nenhuma observação válida.

    Raises:
        RuntimeError: Se Playwright não estiver instalado.
        OSError: Se não for possível criar ou gravar o lote.
    """
    cidades = list(dict.fromkeys(cidades or CIDADES))
    termos = list(dict.fromkeys(termos))

    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError as erro:
        if erro.name != "playwright":
            raise
        raise RuntimeError(
            "Playwright não instalado. Execute: python -m pip install -r requirements.txt",
        ) from erro

    lote_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}"
    observacoes = []
    relatorio = {"lote_id": lote_id, "consultas": []}
    falhou = False
    verificacao = None
    timeouts_seguidos = 0
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=not visivel)
            for cidade in cidades:
                for termo in termos:
                    item = {"cidade": cidade, "consulta": termo, "descartados": {}}
                    relatorio["consultas"].append(item)
                    if verificacao:
                        item.update(status="erro", motivo="verificacao_portal", mensagem=verificacao)
                        continue
                    if timeouts_seguidos >= 2:
                        item.update(status="erro", motivo=TIMEOUT_PORTAL_PAUSADO, etapa="antes_da_busca")
                        continue
                    page = browser.new_page()
                    page.set_default_timeout(20000)
                    try:
                        # Um contexto novo isola a cidade e os resultados da consulta anterior.
                        observacoes.extend(coletar_consulta(page, item, lote_id))
                        timeouts_seguidos = 0
                    except _VerificacaoPortal as erro:
                        falhou = True
                        verificacao = str(erro)
                        item.update(status="erro", motivo="verificacao_portal", mensagem=verificacao)
                    except (_TempoAberturaPortal, PlaywrightTimeout) as erro:
                        falhou = True
                        if urlsplit(page.url).path.rstrip("/") == "/challenge":
                            verificacao = "O portal exigiu verificação humana para continuar."
                            item.update(status="erro", motivo="verificacao_portal", mensagem=verificacao)
                        else:
                            timeouts_seguidos += 1
                            if isinstance(erro, _TempoAberturaPortal):
                                item["etapa"] = "abrir_portal"
                            item.update(status="erro", motivo=TIMEOUT_PORTAL, mensagem=str(erro))
                    except (PlaywrightError, RuntimeError) as erro:
                        falhou = True
                        item["status"] = "erro"
                        item["mensagem"] = str(erro)
                    finally:
                        page.close()
                    print(f"{cidade} / {termo}: {item['status']} ({item.get('aceitos', 0)})",
                          file=sys.stderr)
    except PlaywrightError as erro:
        falhou = True
        relatorio["erro_navegador"] = str(erro)

    diretorio = saida / lote_id
    diretorio.mkdir(parents=True)
    gravar_lote(diretorio, observacoes, relatorio)
    print(f"{len(observacoes)} observações: {diretorio}")
    return diretorio, int(falhou or not observacoes)


def main() -> int:
    """Executa a coleta local a partir da linha de comando.

    Returns:
        Zero quando o lote tem observações sem falhas, ou um se a coleta
        não for concluída com sucesso.

    Raises:
        SystemExit: Para exibir ajuda, rejeitar argumentos ou avisar que
            Playwright não está instalado.
        OSError: Se não for possível salvar o lote local.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    adicionar_argumentos_coleta(parser)
    args = parser.parse_args()
    try:
        _, codigo = coletar_lote(args.cidade, args.termo, args.saida, visivel=args.visivel)
    except RuntimeError as erro:
        parser.exit(2, f"{erro}\n")
    return codigo


if __name__ == "__main__":
    raise SystemExit(main())
