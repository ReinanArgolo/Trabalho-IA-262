"""Seleciona preços brutos relevantes sem confundi-los com ofertas catalogadas."""

import re
from decimal import Decimal, InvalidOperation

from segunda_parada.cesta import comparar_cesta
from segunda_parada.coletor import normalizar
from segunda_parada.identidade import (
    chave_identidade,
    embalagem_observada,
    produto_canonico,
    tipo_embalagem,
    tipos_compativeis,
    variante_compativel,
)

_IGNORADAS = {"de", "da", "do", "das", "dos", "a", "em", "e"}
_EQUIVALENTES = {
    "maizena": "maisena", "cond": "condensado", "achoc": "achocolatado",
    "cong": "congelado", "congelada": "congelado", "suina": "suino",
}
_PREFIXOS_DE_SECAO = {"flv", "hortifruti"}
_CREAM_CRACKER = re.compile(r"\bcream[ -]*crack?er\b", re.IGNORECASE)
_FATORES_EMBALAGEM = {"g": 1, "kg": 1000, "mL": 1, "L": 1000, "un": 1}
_VENDA_UNIDADE = re.compile(r"(?:/\s*|\bpor\s+)un(?:idade)?\b")
_VENDA_EMBALAGEM = re.compile(r"(?:/\s*|\bpor\s+)(?:embalagem|pacote)\b")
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
    if _VENDA_UNIDADE.search(referencia) or _VENDA_EMBALAGEM.search(referencia):
        return "embalagem"
    if observacao.get("quantidade") and gtin and not gtin.startswith("2"):
        return "embalagem"
    return "unidade_nao_confirmada"


def termo_busca(item: dict) -> str:
    """Monta a busca principal por GTIN ou por descrição curta, sem gramatura."""
    if item.get("gtin"):
        return item["gtin"]
    partes = (item["produto"], item.get("marca") or item.get("variante"))
    termo = " ".join(" ".join(p for p in partes if p).split())
    return _CREAM_CRACKER.sub("cream cracker", termo)[:150].rstrip()


def _tokens(texto):
    texto = _CREAM_CRACKER.sub("cream cracker", texto)
    return [_EQUIVALENTES.get(p, p) for p in chave_identidade(texto).split() if p not in _IGNORADAS]


def termos_busca(item: dict) -> list[str]:
    """Gera candidatos de busca; a confirmação é feita no rótulo, não no termo.

    Mantém GTIN explícito sem ampliar. Sugestões textuais só usam termos
    presentes na identidade do pedido. Sem resultado, tenta também o núcleo
    da categoria ou a marca, sempre revalidando as restrições originais.
    """
    principal = termo_busca(item)
    if item.get("gtin"):
        return [principal]
    marca = item.get("marca")
    variante = item.get("variante")
    especifico = " ".join(parte for parte in (item["produto"], variante, marca) if parte)
    permitidas = set(_tokens(especifico))
    obrigatorias = set(_tokens(variante or item["produto"]))
    obrigatorias.update(_tokens(marca or ""))
    termos = [principal]
    if marca:
        termos.append(especifico)
    else:
        termos.extend(_BUSCAS_ACOUGUE.get(_chave_acougue(item), ()))
    termos.extend(
        termo for termo in item.get("termos_busca", [])
        if obrigatorias <= set(_tokens(termo)) <= permitidas
    )
    if marca:
        termos.append(marca)
    termos.append(item["produto"])
    unicos = {}
    for termo in termos:
        termo = " ".join(termo.split())[:150].rstrip()
        if termo:
            unicos.setdefault(chave_identidade(termo), termo)
    return list(unicos.values())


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


def _contem_sequencia(texto, trecho):
    return not trecho or f" {' '.join(trecho)} " in f" {' '.join(texto)} "


def _parece_corresponder(item, observacao):
    gtin = item.get("gtin")
    if gtin and gtin != observacao.get("gtin"):
        return False
    categoria, variante_implicita = produto_canonico(item["produto"])
    variante = item.get("variante") or variante_implicita or ""
    produto = _tokens(categoria)
    descricao = _tokens(observacao["descricao"])
    if descricao and descricao[0] in _PREFIXOS_DE_SECAO and descricao[0] not in produto:
        descricao = descricao[1:]
    if not produto or not descricao:
        return False

    embalagem = item.get("tipo_embalagem")
    if embalagem and embalagem_observada(
        observacao["descricao"], embalagem,
    ) != tipo_embalagem(embalagem):
        return False
    if not _contem_sequencia(descricao, _tokens(item.get("marca") or "")):
        return False

    chave = _chave_acougue(item)
    if chave in _BUSCAS_ACOUGUE:
        return _descricao_acougue(chave, descricao)
    if not gtin and descricao[:len(produto)] != produto:
        return False
    texto = " ".join(descricao)
    atributos = " ".join(_tokens(variante))
    return variante_compativel(atributos, texto) and tipos_compativeis(
        categoria, f"{atributos} {embalagem or ''}", texto,
    )


def encontrar_precos(itens: list[dict], observacoes: list[dict]) -> list[dict]:
    """Mostra até cinco preços observados por item sem vínculo no catálogo.

    A seleção exige identidade por GTIN exato ou descrição compatível. O
    termo da coleta fica como proveniência, nunca como filtro de identidade.
    Retorna observações sem inferir estoque ou preço total.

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
    com identidade comprovada pelo GTIN ou pela descrição. Para marcas
    exigidas, a marca deve aparecer no rótulo. Não grava vínculos no
    catálogo e preserva descrição, lote e critério.
    """
    vistos = set()
    ofertas = []
    for item in itens:
        por_gtin = bool(item.get("gtin"))
        for observacao in observacoes:
            formato = _formato_venda(observacao)
            if formato not in {"kg", "embalagem"} or not _parece_corresponder(item, observacao):
                continue
            quantidade = observacao.get("quantidade")
            unidade = observacao.get("unidade")
            referencia = normalizar(observacao.get("referencia_venda") or "")
            por_unidade = bool(_VENDA_UNIDADE.search(referencia))
            if formato == "embalagem" and not quantidade:
                # Há preço de uma unidade comercial, mas não há prova do seu peso.
                quantidade, unidade = "1", "un"
            fator = _FATORES_EMBALAGEM.get(unidade)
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
                          item.get("tipo_embalagem"), observacao["filial_id"],
                          observacao.get("gtin") or normalizar(observacao["descricao"]), formato)
            if identidade in vistos:
                continue
            vistos.add(identidade)
            ofertas.append({
                **observacao,
                "produto": item["produto"], "variante": item.get("variante"),
                "marca": item.get("marca"),
                "quantidade": quantidade, "unidade": unidade, "vendido_por_unidade": por_unidade,
                "tipo_embalagem": embalagem_observada(
                    observacao["descricao"], item.get("tipo_embalagem"),
                ),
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
