"""Mantém a cesta entre turnos e orquestra interpretação, validação e cálculo."""

import logging
import re
from decimal import Decimal
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field

from segunda_parada.cesta import ajustar_orcamento, comparar_cesta, comparar_parcial
from segunda_parada.coletor import normalizar
from segunda_parada.encontrados import encontrar_precos, ofertas_por_embalagem, termo_busca
from segunda_parada.identidade import ALIASES, chave_identidade, produto_canonico, tipo_embalagem
from segunda_parada.kmeans import agrupar_perfis_filiais, extrair_perfis_filiais

_LOG = logging.getLogger(__name__)
_PRECO_EM_CONVERSA = re.compile(
    r"R\s*\$|\d+[,.]\d{2}|\b\d+\s*(?:reais|centavos)\b", re.IGNORECASE,
)
_DESLOCAMENTO_EXPLICITO = re.compile(
    r"considere r\$\s*(\d{1,4}(?:[,.]\d{1,2})?) de deslocamento",
)

Cidade = Literal["Ilhéus", "Itabuna"]
Unidade = Literal["g", "kg", "mL", "L", "un", "pct"]
Centavos = Annotated[int, Field(ge=0, le=100_000_000, strict=True)]
Texto = Annotated[str, Field(min_length=1, max_length=150)]
Quantidade = Annotated[str, Field(pattern=r"^[0-9]{1,6}([.,][0-9]{1,3})?$")]
_FATORES = {"g": 1, "kg": 1000, "mL": 1, "L": 1000, "un": 1, "pct": 1}
_CIDADES_CHAT: dict[str, Cidade] = {"itabuna": "Itabuna", "ilheus": "Ilhéus"}
_NOME_CIDADE = r"\b(itabuna|ilheus)\b"
_RESPOSTA_CIDADE = re.compile(
    r"(?:e\s+)?(?:(?:em|pra|para)\s+|na cidade de\s+)?"
    r"(itabuna|ilheus)[\s.!?]*",
)
_DESTINO = re.compile(r"\b(?:em|pra|para|na cidade de|(?:super)?mercados? de|lojas? de)\s*$")
_PAR_CIDADES = re.compile(rf"{_NOME_CIDADE}\s+(?:ou|e|com|versus|vs\.?)\s+{_NOME_CIDADE}")
_NAO_DESTINO = re.compile(
    r"\b(?:nao(?:\s+(?:quero|vou))?(?:\s+comprar)?|moro|resido|nasci|fabricado|feito)"
    r"\s+(?:em|pra|para|na cidade de)\s*$",
)
_PEDIDO_COMPRA = re.compile(
    r"\b(?:compr\w*|compar\w*|procur\w*|pesquis\w*|mercad\w*|cesta|precos?)\b",
)



class ConteudoEmbalagem(BaseModel):
    """Representa a medida exigida por embalagem, não a quantidade a comprar."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    quantidade: Quantidade
    unidade: Literal["g", "kg", "mL", "L", "un"]


class Item(BaseModel):
    """Representa um produto e suas restrições, mesmo durante esclarecimentos."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    produto: Texto
    quantidade: Quantidade | None = None
    unidade: Unidade | None = None
    variante: Texto | None = None
    tipo_embalagem: Texto | None = None
    conteudo_embalagem: ConteudoEmbalagem | None = None
    marca: Texto | None = None
    gtin: Annotated[str, Field(pattern=r"^(\d{8}|\d{12,14})$")] | None = None
    regra_marca: Literal["livre", "preferida", "obrigatoria"] | None = None
    termos_busca: list[Texto] = Field(default_factory=list, max_length=2)


class Cesta(BaseModel):
    """Guarda a lista e as condições efetivas de uma sessão de compras."""

    model_config = ConfigDict(extra="forbid")
    cidade: Cidade | None = None
    itens: list[Item] = Field(default_factory=list, max_length=20)
    orcamento_centavos: Centavos | None = None
    taxa_centavos: Centavos | None = None
    limite_filiais: Literal[1, 2] = 2


class EdicaoItem(Item):
    """Descreve mudanças explícitas em um item ou a sua remoção."""

    remover: bool = False
    limpar_embalagem: bool = False


class Alteracao(BaseModel):
    """Limita a saída do Gemini a alterações declarativas, sem comandos ou preços."""

    model_config = ConfigDict(extra="forbid")
    acao: Literal["atualizar", "comparar", "conversar"]
    cidade: Cidade | Literal["fora_do_escopo", "duas_cidades"] | None = None
    itens: list[EdicaoItem] = Field(default_factory=list, max_length=20)
    orcamento_centavos: Centavos | None = None
    taxa_centavos: Centavos | None = None
    limite_filiais: Literal[1, 2] | None = None
    limpar: bool = False
    limpar_orcamento: bool = False
    limpar_taxa: bool = False
    mensagem: Annotated[str, Field(max_length=300)] | None = None


class EstadoTurno(TypedDict, total=False):
    """Define dados consumidos e produzidos pelos nós de um turno."""

    cesta: Cesta
    entrada: str | None
    alteracao: Alteracao
    pendencia: str | None
    resposta: str
    resultado: dict | None
    ajustes: list[dict]
    origem_cidade: str
    usar_historico: bool


def interpretar_deslocamento_explicito(entrada: str) -> int | None:
    """Devolve centavos quando a mensagem contém apenas uma taxa no roteiro.

    Aceita vírgula ou ponto decimal e preserva zero. Retorna None quando
    há outra instrução na mensagem ou a taxa não segue o formato esperado.
    """
    texto = normalizar(" ".join(entrada.split())).rstrip(".!?")
    valor = _DESLOCAMENTO_EXPLICITO.fullmatch(texto)
    return int(Decimal(valor[1].replace(",", ".")) * 100) if valor else None


def _destino_no_texto(entrada, alteracao):
    texto = normalizar(entrada)
    resposta = _RESPOSTA_CIDADE.fullmatch(texto)
    if resposta:
        return _CIDADES_CHAT[resposta[1]]
    pedido = bool(alteracao.itens or _PEDIDO_COMPRA.search(texto))
    par = _PAR_CIDADES.search(texto)
    if (par and par[1] != par[2] and not _NAO_DESTINO.search(texto[:par.start()])
            and (pedido or _PAR_CIDADES.fullmatch(texto))):
        return "duas_cidades"
    if not pedido:
        return None
    destinos = set()
    for mencao in re.finditer(_NOME_CIDADE, texto):
        antes = texto[:mencao.start()]
        if _NAO_DESTINO.search(antes):
            continue
        if _DESTINO.search(antes):
            destinos.add(_CIDADES_CHAT[mencao[1]])
    if len(destinos) == 1:
        return destinos.pop()
    return "duas_cidades" if destinos else None


def _variante_explicita(produto, variante, entrada):
    # Só completa o subtipo se a descrição específica estiver escrita pelo usuário.
    nome = chave_identidade(produto)
    mensagem = chave_identidade(entrada)
    for alias, (categoria, especifica) in ALIASES.items():
        if (chave_identidade(categoria) == nome
                and re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", mensagem)
                and especifica
                and (not variante or chave_identidade(variante) in chave_identidade(especifica))):
            return especifica
    return variante


def _recuperar_medida(produto, patch, entrada):
    # Só usa medidas escritas junto ao produto reconhecido pelo Gemini.
    nome = normalizar(produto)
    nomes = {nome, *(alias for alias, (categoria, _) in ALIASES.items()
                     if normalizar(categoria) == nome)}
    nomes_re = "|".join(map(re.escape, sorted(nomes, key=len, reverse=True)))
    unidades = {"l": "L", "litro": "L", "litros": "L", "ml": "mL",
                "kg": "kg", "g": "g", "pct": "pct", "un": "un"}
    medidas = set(re.findall(
        rf"(?<![\d,.])(\d{{1,6}}(?:[.,]\d{{1,3}})?)\s*({'|'.join(unidades)})"
        rf"\s+(?:de\s+)?(?:{nomes_re})\b",
        normalizar(entrada),
    ))
    if len(medidas) != 1:
        return {}
    quantidade, unidade = medidas.pop()
    campos = {"quantidade": quantidade, "unidade": unidades[unidade]}
    if any(campo in patch and patch[campo] != valor for campo, valor in campos.items()):
        return {}
    return {campo: valor for campo, valor in campos.items() if campo not in patch}


def _atualizar(cesta, alteracao, entrada):
    if alteracao.acao == "conversar":
        return cesta, []
    dados = cesta.model_dump()
    itens = [] if alteracao.limpar else dados["itens"]
    ajustes = []
    for campo in ("cidade", "taxa_centavos", "orcamento_centavos", "limite_filiais"):
        valor = getattr(alteracao, campo)
        if valor is not None:
            dados[campo] = None if valor in ("fora_do_escopo", "duas_cidades") else valor
    if alteracao.limpar_orcamento and alteracao.orcamento_centavos is None:
        dados["orcamento_centavos"] = None
    if alteracao.limpar_taxa and alteracao.taxa_centavos is None:
        dados["taxa_centavos"] = None
    for edicao in alteracao.itens:
        produto, variante = produto_canonico(edicao.produto)
        chave = chave_identidade(produto)
        variante_pedida = edicao.variante or variante
        correspondencias = [
            i for i, atual in enumerate(itens)
            if chave_identidade(produto_canonico(atual["produto"])[0]) == chave
        ]
        if variante_pedida:
            exatas = [
                i for i in correspondencias
                if chave_identidade(itens[i].get("variante") or "") == chave_identidade(variante_pedida)
            ]
            correspondencias = exatas or [
                i for i in correspondencias if not itens[i].get("variante")
            ]
        if edicao.tipo_embalagem and not edicao.limpar_embalagem:
            tipo_pedido = tipo_embalagem(edicao.tipo_embalagem)
            exatas = [i for i in correspondencias
                      if tipo_embalagem(itens[i].get("tipo_embalagem") or "") == tipo_pedido]
            correspondencias = exatas or [
                i for i in correspondencias if not itens[i].get("tipo_embalagem")
            ]
        if len(correspondencias) > 1:
            raise ValueError(f"Há mais de um item para {produto}. Edite esse item na cesta.")
        indice = correspondencias[0] if correspondencias else None
        if edicao.remover:
            if indice is not None:
                itens.pop(indice)
            continue
        patch = edicao.model_dump(
            exclude_none=True, exclude_unset=True, exclude={"produto", "remover", "limpar_embalagem"},
        )
        if ("quantidade" not in patch or "unidade" not in patch) and not patch.get("conteudo_embalagem"):
            recuperado = _recuperar_medida(produto, patch, entrada)
            if recuperado:
                patch.update(recuperado)
                ajustes.append({"produto": produto, "motivo": "medida_explicita_no_turno",
                                "campos": recuperado})
        explicita = _variante_explicita(produto, patch.get("variante") or variante, entrada)
        if explicita:
            patch["variante"] = explicita
        if "gtin" in patch and not re.search(rf"(?<!\w){patch['gtin']}(?!\w)", entrada):
            patch.pop("gtin")
            ajustes.append({"produto": produto, "motivo": "gtin_nao_informado_no_turno"})
        atual = itens[indice] if indice is not None else {"produto": produto, "variante": variante}
        atual = {**atual, **patch}
        if edicao.limpar_embalagem:
            for campo in ("tipo_embalagem", "conteudo_embalagem"):
                if campo not in patch:
                    atual.pop(campo, None)
        if patch.get("regra_marca") == "livre":
            atual["marca"] = None
        elif "marca" in patch and atual.get("regra_marca") in (None, "livre"):
            atual["regra_marca"] = "obrigatoria"
        if "termos_busca" not in patch and (
            "variante" in patch or "marca" in patch or "gtin" in patch
            or patch.get("regra_marca") == "livre"
        ):
            atual["termos_busca"] = []
        if indice is None:
            itens.append(atual)
        else:
            itens[indice] = atual
    dados["itens"] = itens
    return Cesta.model_validate(dados), ajustes


def _pendencia(cesta, alteracao):
    if alteracao and alteracao.cidade in ("fora_do_escopo", "duas_cidades"):
        return "Escolha uma cidade para esta cesta: Ilhéus ou Itabuna."
    if not cesta.itens:
        return "Quais produtos você quer comprar?"
    if not cesta.cidade:
        return "Em qual cidade você vai comprar: Ilhéus ou Itabuna?"
    quantidades = []
    marcas = []
    embalagens = []
    for item in cesta.itens:
        if item.quantidade is None or item.unidade is None:
            quantidades.append(item.produto)
        else:
            base = Decimal(item.quantidade.replace(",", ".")) * _FATORES[item.unidade]
            if base <= 0 or base != base.to_integral_value():
                quantidades.append(item.produto)
        if item.regra_marca in ("preferida", "obrigatoria") and item.marca is None:
            marcas.append(item.produto)
        if conteudo := item.conteudo_embalagem:
            base = Decimal(conteudo.quantidade.replace(",", ".")) * _FATORES[conteudo.unidade]
            if base <= 0 or base != base.to_integral_value():
                embalagens.append(item.produto)
    perguntas = []
    if quantidades:
        perguntas.append(f"Informe a quantidade e a unidade de: {', '.join(quantidades)}.")
    if marcas:
        perguntas.append(f"Qual marca devo considerar para: {', '.join(marcas)}?")
    if embalagens:
        perguntas.append(f"Informe uma medida válida por embalagem para: {', '.join(embalagens)}.")
    return " ".join(perguntas) or None


def _normalizar_cafe(cesta, ajustes):
    itens = []
    for item in cesta.itens:
        produto, variante = produto_canonico(item.produto)
        if normalizar(produto) != "cafe":
            itens.append(item)
            continue
        mudancas = {}
        if item.produto != "café" and not variante:
            mudancas["produto"] = "café"
        if normalizar(item.marca or "") == "melita":
            mudancas["marca"] = "Melitta"
        if item.unidade == "un" and not (item.variante or variante):
            mudancas["unidade"] = "pct"
        if mudancas:
            ajustes.append({"produto": item.produto, "motivo": "normalizacao_cafe",
                            "antes": {campo: getattr(item, campo) for campo in mudancas},
                            "depois": mudancas})
        itens.append(item.model_copy(update=mudancas))
    return cesta.model_copy(update={"itens": itens})


def _itens_motor(cesta):
    itens = []
    for item in cesta.itens:
        dados = item.model_dump(exclude_none=True, exclude={"regra_marca"})
        produto, variante = produto_canonico(item.produto)
        dados.update(produto=produto, quantidade=item.quantidade.replace(",", "."))
        if variante and not item.variante:
            dados["variante"] = variante
        if item.regra_marca == "livre":
            dados.pop("marca", None)
        elif item.regra_marca == "preferida":
            dados["aceita_troca"] = True
        itens.append(dados)
    return itens


def _reais(centavos):
    return f"R$ {centavos // 100},{centavos % 100:02d}"

# O motor devolve solicitado e comprado sempre na unidade-base inteira,

def _medida_base(valor, unidade_base):
    if unidade_base == "pct":
        return f"{valor} pacote" if valor == 1 else f"{valor} pacotes"
    if unidade_base in ("g", "mL") and valor >= 1000:
        maior = "kg" if unidade_base == "g" else "L"
        numero = f"{Decimal(valor) / Decimal(1000):.3f}".rstrip("0").rstrip(".")
        return f"{numero.replace('.', ',')} {maior}"
    return f"{valor} {unidade_base}"

def _nome_filial(compra):
    return " — ".join(filter(None, (compra["filial"], compra.get("endereco"))))


def _linha_compra(compra):
    base = compra["unidade_base"]
    pedido = _medida_base(compra["solicitado"], compra["unidade_solicitada"])
    comprado = _medida_base(compra["comprado"], base)
    observacao = compra.get("observado_em")
    rotulo = "Histórico" if compra.get("source_type") == "historical" else "Observação"
    registro = compra.get("registro_csv")
    referencia = f" {rotulo}: {observacao}" if observacao else ""
    if registro is not None and observacao:
        referencia += f" (registro {registro})"
    if referencia:
        referencia += "."
    nome = compra.get("descricao") or f'{compra["produto"]} ({compra.get("marca") or "sem marca"})'
    quantidade = (comprado if compra.get("formato_venda") == "kg"
                  else f'{compra["embalagens"]} × {compra["quantidade"]} {compra["unidade"]}')
    unidade_preco = "kg" if compra.get("formato_venda") == "kg" else "embalagem"
    return (
        f'  • {nome}: '
        f'{quantidade} a {_reais(compra["preco_centavos"])} por {unidade_preco} '
        f'em {_nome_filial(compra)} '
        f'= {_reais(compra["subtotal_centavos"])}. Pedido: {pedido}; comprado: {comprado}.'
        f'{referencia}'
    )


def _texto(resultado):
    linhas = []
    origem = resultado["origem"]
    if origem["lote_id"]:
        tipo = "simulados" if origem["tipo"] == "simulado" else "reais"
        linhas.append(f'{resultado["cidade"]} · dados {tipo} · '
                      f'lote {origem["lote_id"]} · {origem["data"]} · {origem["fonte"]}.')
    else:
        linhas.append(f'Não há lote elegível para {resultado["cidade"]}.')
    precos_encontrados = resultado.get("precos_encontrados", [])
    planos = resultado["planos"]
    ajuste = resultado.get("ajuste")
    for numero, plano in sorted(planos.items()):
        produtos = _reais(plano["subtotal_centavos"])
        taxa = plano["taxa_centavos"]
        total = plano["total_centavos"]
        custo = f"{produtos} em produtos"
        if numero == 2:
            custo += "; falta informar o deslocamento" if taxa is None else f" + {_reais(taxa)}"
        if total is not None:
            custo += f" = {_reais(total)}" if numero == 2 else ""
        destino = ", ".join(dict.fromkeys(_nome_filial(compra) for compra in plano["compras"]))
        linhas.append(f"{numero} {'filial' if numero == 1 else 'filiais'} ({destino}): {custo}.")
        linhas.extend(_linha_compra(compra) for compra in plano["compras"])
    if not planos:
        if ajuste and ajuste["status"] in ("dentro_do_orcamento", "depende_do_deslocamento"):
            linhas.append("Não há plano completo mantendo as marcas originais.")
        elif not resultado["sem_oferta"]:
            linhas.append("Há preços por item, mas não há plano completo no limite de filiais.")
        else:
            linhas.append("Não há plano completo com as condições informadas.")
        if parcial := resultado.get("parcial"):
            lider = parcial["ranking"][0]
            subtotal = _reais(lider["subtotal_centavos"])
            linhas.append(f'Subtotal parcial em {lider["filial"]}: {subtotal} '
                          f'({lider["cobertos"]} de {len(resultado["itens"])} itens).')
        if resultado["sem_oferta"]:
            termos_encontrados = {item["termo"] for item in precos_encontrados}
            faltantes = [termo_busca(item) for item in resultado["sem_oferta"]
                         if termo_busca(item) not in termos_encontrados]
            if faltantes:
                linhas.append(f"Sem preço compatível: {', '.join(faltantes)}.")
        if resultado["ofertas_parciais"]:
            linhas.append("Preços por item encontrado (não formam um plano de compra):")
            linhas.extend(_linha_compra(linha["compra"]) for linha in resultado["ofertas_parciais"])
        for alternativa in resultado["outras_marcas"]:
            marcas = ", ".join(alternativa["marcas_disponiveis"])
            linhas.append(f'{alternativa["produto"]}: há preços de {marcas}. '
                          f'A marca {alternativa["marca_pedida"]} foi mantida; '
                          'diga se quiser comparar outra marca.')
    if precos_encontrados:
        linhas.append("Preços encontrados no portal (não somados ao total da cesta):")
        for item in precos_encontrados:
            for preco in item["ofertas"]:
                linhas.append(f'- {preco["descricao"]}: {_reais(preco["preco_centavos"])} '
                              f'em {preco["filial"]} · {preco["observado_em"]} · {preco["fonte"]} '
                              f'· lote {preco["lote_id"]}, registro {preco["registro_csv"]}.')
    for filial in resultado["cobertura"]:
        faltantes = ", ".join(item["produto"] for item in filial["faltantes"])
        if faltantes:
            linhas.append(f"Em {_nome_filial(filial)} falta: {faltantes}.")
    if 1 in planos and 2 in planos:
        uma, duas = planos[1]["total_centavos"], planos[2]["total_centavos"]
        if duas is None and resultado["taxa_de_empate_centavos"] is not None:
            empate = _reais(resultado["taxa_de_empate_centavos"])
            linhas.append(f"A segunda parada empata em {empate} de deslocamento.")
        elif duas is not None:
            if uma == duas:
                linhas.append("Os dois planos empatam; uma filial exige menos paradas.")
            else:
                vencedor = "uma filial" if uma < duas else "duas filiais"
                linhas.append(f"Menor custo: {vencedor}, com economia de {_reais(abs(uma-duas))}.")
    if ajuste:
        linhas.extend(_texto_ajuste(ajuste))
    if planos or (ajuste and ajuste["status"] in ("dentro_do_orcamento", "depende_do_deslocamento")):
        linhas.append("Preços observados não garantem oferta vigente nem estoque.")
    return "\n".join(linhas)


def _texto_ajuste(ajuste):
    status = ajuste["status"]
    if status == "dentro_do_orcamento":
        plano = ajuste["plano"]
        total = _reais(plano["total_centavos"])
        trocas = [f'{t["produto"]}: {t["de"]} → {t["para"]}' for t in plano["trocas"]]
        if not trocas:
            return [f"Total dentro do orçamento sem trocas: {total}."]
        texto = f"Menor número de trocas para caber: {len(trocas)} ({'; '.join(trocas)})."
        return [f"{texto} Total com as trocas: {total}.",
                *(_linha_compra(compra) for compra in plano["compras"])]
    if status == "depende_do_deslocamento":
        plano = ajuste["alternativa_condicional"]
        taxa = _reais(plano["taxa_maxima_centavos"])
        subtotal = _reais(plano["subtotal_centavos"])
        trocas = [f'{t["produto"]}: {t["de"]} → {t["para"]}' for t in plano["trocas"]]
        linhas = [f"Produtos: {subtotal}. Cabe no orçamento se o deslocamento custar até {taxa}."]
        if trocas:
            linhas.append(f"Trocas: {'; '.join(trocas)}.")
        linhas.extend(_linha_compra(compra) for compra in plano["compras"])
        return linhas
    if status == "acima_do_orcamento":
        excesso = _reais(ajuste["excesso_minimo_centavos"])
        return [f"O menor excesso sobre o orçamento é de pelo menos {excesso}."]
    return ["Sem cobertura suficiente para verificar o orçamento."]


def criar_grafo(interpretar, consultar, historico=None):
    """Compila o LangGraph com funções injetadas de interpretação e de preços.

    O chamador passa a cesta atual a cada invocação e guarda a cesta devolvida.
    Entrada textual chama interpretar uma vez. O destino explícito no chat
    prevalece sobre a inferência do modelo; uma resposta apenas com a cidade
    também funciona em caso de indisponibilidade do provedor.
    Entrada ausente compara a cesta preenchida diretamente.
    Quando usar_historico é verdadeiro e faltam itens, historico recebe a
    cidade e devolve preços de lotes anteriores. Falhas nesse complemento
    preservam a comparação com a fonte principal.
    """
    def interpretar_turno(estado):
        entrada = estado.get("entrada")
        if entrada is None:
            return {}
        try:
            alteracao = interpretar(entrada, estado["cesta"])
        except RuntimeError:
            resposta = _RESPOSTA_CIDADE.fullmatch(normalizar(entrada))
            if not resposta:
                raise
            return {"alteracao": Alteracao(acao="atualizar", cidade=_CIDADES_CHAT[resposta[1]]),
                    "origem_cidade": "chat_direto_gemini_indisponivel"}
        destino = _destino_no_texto(entrada, alteracao)
        if destino:
            campos = {"cidade": destino}
            if alteracao.acao == "conversar":
                campos["acao"] = "atualizar"
            alteracao = alteracao.model_copy(update=campos)
            return {"alteracao": alteracao, "origem_cidade": "chat_explicito"}
        texto = normalizar(entrada)
        if (alteracao.cidade in _CIDADES_CHAT.values() and re.search(r"\baqui\b", texto)
                and not re.search(_NOME_CIDADE, texto)):
            alteracao = alteracao.model_copy(update={"cidade": None})
            return {"alteracao": alteracao, "origem_cidade": "aqui_sem_cidade_explicita"}
        return {"alteracao": alteracao}

    def aplicar(estado):
        cesta = estado["cesta"]
        ajustes = []
        alteracao = estado.get("alteracao")
        if alteracao is not None:
            cesta, ajustes = _atualizar(cesta, alteracao, estado["entrada"])
        if estado.get("origem_cidade"):
            ajustes.append({"cidade": alteracao.cidade, "motivo": estado["origem_cidade"]})
        return {"cesta": _normalizar_cafe(cesta, ajustes), "ajustes": ajustes}

    def verificar(estado):
        return {"pendencia": _pendencia(estado["cesta"], estado.get("alteracao"))}

    def rotear(estado):
        alteracao = estado.get("alteracao")
        conversa = alteracao and alteracao.acao == "conversar"
        return "responder" if estado["pendencia"] or conversa else "calcular"

    def calcular(estado):
        cesta = estado["cesta"]
        lote = consultar(cesta.cidade)
        entrada = {
            "itens": _itens_motor(cesta), "lote": lote, "cidade": cesta.cidade,
            "taxa_centavos": cesta.taxa_centavos, "limite_filiais": cesta.limite_filiais,
        }
        resultado = comparar_cesta(**entrada)
        observacoes = [
            observacao for observacao in lote.get("observacoes_brutas", [])
            if observacao["cidade"] == cesta.cidade
        ]
        # Um item pode ter preço catalogado, mas só em uma filial isolada.
        # Sem plano completo, tente as observações verificáveis de todos os itens.
        itens_para_identificar = entrada["itens"] if not resultado["planos"] else (
            resultado["sem_oferta"]
        )
        ofertas = ofertas_por_embalagem(itens_para_identificar, observacoes)
        if ofertas:
            entrada["lote"] = {**lote, "ofertas": lote["ofertas"] + ofertas}
            resultado = comparar_cesta(**entrada)
        faltantes = resultado["sem_oferta"]
        consultar_historico = historico and 1 not in resultado["planos"] and (
            estado.get("usar_historico") or not faltantes
        )
        if consultar_historico:
            try:
                anterior = historico(cesta.cidade)
            except (RuntimeError, OSError) as erro:
                _LOG.warning("historico_indisponivel cidade=%s erro=%s",
                             cesta.cidade, type(erro).__name__)
                resultado["historico_status"] = "indisponivel"
            else:
                brutas = anterior.get("observacoes_brutas", [])
                observacoes.extend(brutas)
                itens_historicos = entrada["itens"]
                recuperadas = ofertas_por_embalagem(itens_historicos, brutas)
                categorias = {chave_identidade(item["produto"]) for item in itens_historicos}
                catalogadas = [
                    oferta for oferta in anterior["ofertas"]
                    if chave_identidade(produto_canonico(oferta["produto"])[0]) in categorias
                ]
                entrada["lote"] = {
                    **entrada["lote"],
                    "ofertas": entrada["lote"]["ofertas"] + catalogadas + recuperadas,
                }
                resultado = comparar_cesta(**entrada)
                resultado["historico_status"] = "consultado"
        resultado["precos_encontrados"] = encontrar_precos(resultado["sem_oferta"], observacoes)
        resultado["sem_oferta"] = [
            {**item, "termo_busca": termo_busca(item)} for item in resultado["sem_oferta"]
        ]
        if not resultado["planos"]:
            resultado["parcial"] = comparar_parcial(
                entrada["itens"], entrada["lote"]["ofertas"], cesta.cidade,
            )
        resultado["origem"].update(
            observacoes_sem_catalogo=lote.get("observacoes_sem_catalogo", 0),
            lote_solicitado=lote.get("lote_solicitado"),
            ofertas_elegiveis=len(lote["ofertas"]),
            ofertas_identificadas_na_consulta=len(ofertas),
            lotes_atualizados=lote.get("lotes_atualizados", []),
        )
        perfis = extrair_perfis_filiais(lote, cesta.cidade)
        pontos = {(perfil.indice_preco_medio, perfil.cobertura_itens) for perfil in perfis}
        if len(perfis) >= 3 and len(pontos) >= 2:
            resultado["perfis_filiais"] = agrupar_perfis_filiais(perfis)
        if cesta.orcamento_centavos is not None:
            resultado["ajuste"] = ajustar_orcamento(**entrada,
                                                     orcamento_centavos=cesta.orcamento_centavos)
        return {"resultado": resultado}

    def responder(estado):
        resultado = estado.get("resultado")
        if resultado:
            return {"resposta": _texto(resultado)}
        alteracao = estado.get("alteracao")
        mensagem = (alteracao.mensagem or "").strip() if alteracao else ""
        fora_escopo = alteracao and alteracao.cidade in ("fora_do_escopo", "duas_cidades")
        if alteracao and alteracao.acao == "conversar" and mensagem and not fora_escopo:
            if _PRECO_EM_CONVERSA.search(mensagem):
                return {"resposta": "Só informo preços e totais após comparar a cesta. "
                                    "Diga quais itens você quer comprar.",
                        "ajustes": [{"motivo": "valor_monetario_sem_calculo"}]}
            return {"resposta": mensagem}
        return {"resposta": estado["pendencia"] or "O que você quer mudar na sua cesta?"}

    grafo = StateGraph(EstadoTurno)
    for nome, no in (("interpretar", interpretar_turno), ("aplicar", aplicar),
                     ("verificar", verificar), ("calcular", calcular), ("responder", responder)):
        grafo.add_node(nome, no)
    grafo.add_edge(START, "interpretar")
    grafo.add_edge("interpretar", "aplicar")
    grafo.add_edge("aplicar", "verificar")
    grafo.add_conditional_edges("verificar", rotear, ["responder", "calcular"])
    grafo.add_edge("calcular", "responder")
    grafo.add_edge("responder", END)
    return grafo.compile()
