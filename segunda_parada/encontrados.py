"""Seleciona preços brutos relevantes sem confundi-los com ofertas catalogadas."""

import re
from decimal import Decimal, InvalidOperation
from itertools import pairwise

from segunda_parada.cesta import comparar_cesta
from segunda_parada.coletor import normalizar

_IGNORADAS = {"de", "da", "do", "das", "dos", "a", "em", "e"}
_EQUIVALENTES = {
    "maizena": "maisena", "zero": "sem", "zoro": "sem", "cond": "condensado",
    "cong": "congelado", "congelada": "congelado", "suina": "suino",
}
_DERIVADOS_DO_LEITE = {"condensado", "creme", "po", "fermentado", "composto", "coco"}
_TIPOS_DISTINTOS = {
    "cafe": {"capsula", "capsulas", "cappuccino", "capuccino", "filtro", "coador",
             "bebida", "sabor", "composto"},
    "camarao": {"defumado", "seco", "po"},
    "leite": _DERIVADOS_DO_LEITE,
}
_PREFIXOS_DE_SECAO = {"flv", "hortifruti"}
_CREAM_CRACKER = re.compile(r"\bcream[ -]*crack?er\b", re.IGNORECASE)
_FATORES_EMBALAGEM = {"g": 1, "kg": 1000, "mL": 1, "L": 1000}
_BUSCAS_ACOUGUE = {
    ("peito de frango", "file congelado"): ("filé peito frango", "peito de frango"),
    ("presunto", ""): ("presunto fatiado", "presunto cozido"),
    ("carne de porco", ""): ("carne suína", "pernil suíno", "lombo suíno", "bisteca suína"),
}
_CORTES_SUINOS = {"bisteca", "costela", "lombo", "paleta", "pernil", "picanha"}
_NAO_E_CORTE = {
    "racao", "sache", "pedigree", "sabor", "salg", "salgadinho", "petisco",
    "temperado", "temp", "defumado", "empanado", "cozido", "assado", "salgado", "salgada",
}


def _chave_acougue(item):
    return normalizar(item["produto"]), normalizar(item.get("variante") or "")


def _cafe_melitta(item):
    return (normalizar(item["produto"]) == "cafe"
            and normalizar(item.get("marca") or "") == "melitta")


def _achocolatado_nescau(item):
    return (normalizar(item["produto"]) == "achocolatado"
            and normalizar(item.get("marca") or "") == "nescau")


def _formato_venda(observacao):
    referencia = normalizar(observacao.get("referencia_venda") or "")
    descricao = normalizar(observacao["descricao"])
    if re.search(r"\bporcao\b|\bpr\s*$", descricao) or "porcao" in referencia:
        return "possivel_porcao"
    if re.search(r"(?:/\s*|\bpor\s+)kg\b", referencia):
        return "kg"
    if re.search(r"\bkg\b", descricao) and not observacao.get("quantidade"):
        return "kg_nao_confirmado"
    gtin = (observacao.get("gtin") or "").lstrip("0")
    embalagem_explicita = re.search(r"(?:/\s*|\bpor\s+)(?:embalagem|pacote)\b", referencia)
    if observacao.get("quantidade") and (embalagem_explicita or (gtin and not gtin.startswith("2"))):
        return "embalagem"
    return "unidade_nao_confirmada"


def termo_busca(item: dict) -> str:
    """Obtém o texto a consultar no portal a partir de um item da cesta.

    Usa o GTIN quando preenchido, a marca curta para Nescau ou reúne
    produto, variante e marca em um termo limitado a 150 caracteres.
    """
    if item.get("gtin"):
        return item["gtin"]
    if _achocolatado_nescau(item):
        return "nescau"
    partes = (item["produto"], item.get("variante"), item.get("marca"))
    termo = " ".join(" ".join(p for p in partes if p).split())
    return _CREAM_CRACKER.sub("cream cracker", termo)[:150].rstrip()


def _tokens(texto):
    palavras = re.findall(r"[a-z0-9]+", _CREAM_CRACKER.sub("cream cracker", normalizar(texto)))
    return [_EQUIVALENTES.get(p, p) for p in palavras if p not in _IGNORADAS]


def termos_busca(item: dict) -> list[str]:
    """Retorna o termo completo e alternativas com validação na descrição.

    Para o item informado, valida os termos sugeridos pelo Gemini contra as
    palavras da identidade. Só permite omitir a categoria quando há variante,
    e nunca omite uma marca exigida nem amplia uma consulta por GTIN. Para
    carnes sem marca, acrescenta buscas dirigidas: o termo não garante que o
    resultado seja o produto, corte ou variante pedidos. Para café Melitta,
    busca também pela marca isolada e confirma o produto na descrição.
    """
    principal = termo_busca(item)
    if item.get("gtin"):
        return [principal]
    permitidas = set(_tokens(principal))
    obrigatorias = set(_tokens(item.get("variante") or item["produto"]))
    obrigatorias.update(_tokens(item.get("marca") or ""))
    termos = [principal]
    vistos = {normalizar(principal)}
    if _cafe_melitta(item):
        termos.append(item["marca"])
        vistos.add(normalizar(item["marca"]))
    if _achocolatado_nescau(item):
        return [principal, "achocolatado nescau"]
    if not item.get("marca"):
        for termo in _BUSCAS_ACOUGUE.get(_chave_acougue(item), ()):
            termos.append(termo)
            vistos.add(normalizar(termo))
    for sugestao in item.get("termos_busca", []):
        termo = " ".join(sugestao.split())
        if normalizar(termo) not in vistos and obrigatorias <= set(_tokens(termo)) <= permitidas:
            termos.append(termo)
            vistos.add(normalizar(termo))
    return termos


def _descricao_acougue(chave, palavras):
    descricao = set(palavras)
    if chave[0] == "presunto":
        return palavras[0] == "presunto" and not descricao & {
            "sabor", "salg", "salgadinho", "chips", "pizza", "peru", "fiambre", "apresuntado",
        }
    if descricao & _NAO_E_CORTE:
        return False
    if chave[0] == "peito de frango":
        return (palavras[0] in {"file", "peito", "frango"}
                and {"peito", "frango", "file", "congelado"} <= descricao
                and not descricao & {"sassami", "resfriado", "descongelado"})
    inicio = palavras[0] in _CORTES_SUINOS or palavras[:2] in (
        ["carne", "suino"], ["carne", "porco"],
    )
    return (inicio and bool(descricao & {"suino", "porco"})
            and not descricao & {"bacon", "linguica", "torresmo", "pururuca", "salame"})


def _parece_corresponder(item, observacao):
    cafe_melitta = _cafe_melitta(item)
    if _achocolatado_nescau(item):
        descricao = set(_tokens(observacao["descricao"]))
        if item.get("gtin") and item["gtin"] != observacao.get("gtin"):
            return False
        variante = set(_tokens(item.get("variante") or ""))
        return ("nescau" in descricao and bool({"achoc", "achocolatado"} & descricao)
                and variante <= descricao and not {"bebida", "cereal", "biscoito"} & descricao)
    if item.get("gtin") and not cafe_melitta:
        return item["gtin"] == observacao.get("gtin")
    if item.get("gtin") and item["gtin"] != observacao.get("gtin"):
        return False
    # Para Melitta, a descrição exige categoria e marca juntas na mesma
    # observação, mesmo quando ela tiver vindo de outro termo de café.
    if not cafe_melitta and not any(
        _tokens(observacao["termo"]) == _tokens(termo) for termo in termos_busca(item)
    ):
        return False
    produto = _tokens(item["produto"])
    descricao = _tokens(observacao["descricao"])
    if descricao and descricao[0] in _PREFIXOS_DE_SECAO and descricao[0] not in produto:
        descricao = descricao[1:]
    chave = _chave_acougue(item)
    if descricao and chave in _BUSCAS_ACOUGUE:
        return (_descricao_acougue(chave, descricao)
                and set(_tokens(item.get("marca") or "")) <= set(descricao))
    identidade = (item["produto"], item.get("variante"), item.get("marca"))
    palavras_pedidas = _tokens(" ".join(filter(None, identidade)))
    pedido = set(palavras_pedidas)
    if not produto or not descricao or produto[0] != descricao[0]:
        return False
    for primeiro, segundo in pairwise(palavras_pedidas):
        if primeiro != "sem":
            continue
        if not any(par in {("sem", segundo), ("0", segundo)} for par in pairwise(descricao)):
            return False
        pedido.discard("sem")
    if not pedido.issubset(descricao):
        return False
    return not ((_TIPOS_DISTINTOS.get(produto[0], set()) & set(descricao)) - pedido)


def encontrar_precos(itens: list[dict], observacoes: list[dict]) -> list[dict]:
    """Mostra até cinco preços observados por item sem vínculo no catálogo.

    A seleção exige identidade por GTIN exato ou descrição compatível e uma
    busca pertinente, salvo produtos com identificação explícita, como café
    Melitta. Retorna observações sem inferir estoque ou preço total.

    Args:
        itens: Itens ainda sem oferta utilizável pelo motor.
        observacoes: Registros brutos da cidade, ordenados do mais recente
            para o mais antigo.
    """
    encontrados = []
    for item in itens:
        vistos = set()
        ofertas = []
        for observacao in observacoes:
            if not _parece_corresponder(item, observacao):
                continue
            identidade = (observacao["filial_id"], observacao.get("gtin")
                          or normalizar(observacao["descricao"]))
            if identidade in vistos:
                continue
            vistos.add(identidade)
            ofertas.append({**observacao, "formato_venda": _formato_venda(observacao)})
        if ofertas:
            ofertas.sort(key=lambda linha: (
                linha["formato_venda"] != "kg_nao_confirmado", linha["preco_centavos"],
            ))
            encontrados.append({
                "produto": item["produto"], "variante": item.get("variante"),
                "marca": item.get("marca"), "termo": termo_busca(item), "ofertas": ofertas[:5],
            })
    return encontrados


def ofertas_por_embalagem(itens: list[dict], observacoes: list[dict]) -> list[dict]:
    """Adapta observações inequívocas em ofertas somente para esta comparação.

    Recebe itens sem oferta e observações da mesma cidade, das mais recentes
    para as mais antigas. Exige medida de embalagem ou preço explícito por kg,
    com identidade comprovada pelo GTIN ou pela descrição. Café Melitta exige
    marca no rótulo e GTIN comercial antes de aceitar embalagem. Não grava
    vínculos no catálogo e preserva descrição, lote e critério.
    """
    vistos = set()
    ofertas = []
    for item in itens:
        cafe_melitta = _cafe_melitta(item)
        marca_comprovavel = cafe_melitta or _achocolatado_nescau(item)
        if not marca_comprovavel and (item.get("marca") or item.get("aceita_troca")):
            continue
        tipo = _tokens(" ".join(filter(None, (item["produto"], item.get("variante")))))
        por_gtin = bool(item.get("gtin"))
        if not (por_gtin or marca_comprovavel or len(set(tipo)) >= 2
                or _chave_acougue(item) in _BUSCAS_ACOUGUE):
            continue
        for observacao in observacoes:
            formato = _formato_venda(observacao)
            if formato not in {"kg", "embalagem"} or not _parece_corresponder(item, observacao):
                continue
            if marca_comprovavel and (formato != "embalagem" or not observacao.get("gtin")
                                     or observacao["gtin"].lstrip("0").startswith("2")):
                continue
            quantidade = observacao.get("quantidade")
            fator = _FATORES_EMBALAGEM.get(observacao.get("unidade"))
            if formato == "embalagem" and not fator:
                continue
            if formato == "embalagem":
                try:
                    medida = Decimal(str(quantidade)) * fator
                except InvalidOperation:
                    continue
                if not medida.is_finite() or medida <= 0 or medida != medida.to_integral_value():
                    continue
            identidade = (item["produto"], item.get("variante"), item.get("marca"),
                          observacao["filial_id"],
                          observacao.get("gtin") or normalizar(observacao["descricao"]), formato)
            if identidade in vistos:
                continue
            vistos.add(identidade)
            ofertas.append({
                **observacao,
                "produto": item["produto"], "variante": item.get("variante"),
                "marca": item.get("marca") if marca_comprovavel else None,
                "formato_venda": formato,
                "criterio_identificacao": "gtin_exato" if por_gtin else "descricao_e_unidade_de_venda",
            })
    return ofertas


def tem_oferta(cidade: str, item: dict, lote: dict) -> bool:
    """Verifica se o lote tem uma opção calculável para o item e a cidade.

    Considera o catálogo e a identificação de embalagens na coleta. Propaga
    os erros de validação do motor se o pedido não possuir uma medida válida.
    """
    observacoes = [linha for linha in lote.get("observacoes_brutas", []) if linha["cidade"] == cidade]
    ofertas = ofertas_por_embalagem([item], observacoes)
    resultado = comparar_cesta([item], {**lote, "ofertas": lote["ofertas"] + ofertas}, cidade)
    return not resultado["sem_oferta"]
