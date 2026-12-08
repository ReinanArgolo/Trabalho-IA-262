"""Normaliza identidade comercial sem transformar semelhança em equivalência."""

import re
import unicodedata
from itertools import pairwise


def chave_identidade(texto: str) -> str:
    """Converta grafias equivalentes em chave, sem alterar o rótulo exibido."""
    decomposicao = unicodedata.normalize("NFKD", texto.casefold())
    texto = "".join(letra for letra in decomposicao if not unicodedata.combining(letra))
    texto = re.sub(r"\b(?:0%?|zero|zoro)\s+lactose\b", "sem lactose", texto)
    return " ".join(re.findall(r"[a-z0-9]+", texto))


_ROTULOS = {
    "cafe": ("café", None),
    "achocolatado em po": ("achocolatado", "em pó"),
    "achocolatado em pó": ("achocolatado", "em pó"),
    "leite integral uht": ("leite", "integral UHT"),
    "leite sem lactose": ("leite", "sem lactose"),
    "leite zero lactose": ("leite", "sem lactose"),
    "biscoito maizena": ("biscoito", "maisena"),
    "biscoito de maizena": ("biscoito", "maisena"),
    "biscoito maisena": ("biscoito", "maisena"),
    "biscoito de maisena": ("biscoito", "maisena"),
    "biscoito creamcraker": ("biscoito", "cream cracker"),
    "biscoito creamcracker": ("biscoito", "cream cracker"),
    "biscoito cream craker": ("biscoito", "cream cracker"),
    "biscoito cream cracker": ("biscoito", "cream cracker"),
    "feijão carioca": ("feijão", "carioca"),
    "filé de peito de frango congelado": ("peito de frango", "filé congelado"),
    "file de peito de frango congelado": ("peito de frango", "filé congelado"),
    "peito de frango filé congelado": ("peito de frango", "filé congelado"),
    "carne suína": ("carne de porco", None),
    "carne suina": ("carne de porco", None),
    "arroz branco": ("arroz", "branco tipo 1"),
    "café tradicional": ("café", "tradicional"),
    "açúcar cristal": ("açúcar", "cristal"),
    "óleo de soja": ("óleo", "de soja"),
    "macarrão espaguete": ("macarrão", "espaguete"),
    "farinha de trigo sem fermento": ("farinha de trigo", "sem fermento"),
    "sal refinado iodado": ("sal", "refinado iodado"),
    "aveia flocos finos": ("aveia", "flocos finos"),
    "aveia em flocos finos": ("aveia", "flocos finos"),
    "molho de tomate tradicional": ("molho de tomate", "tradicional"),
}


ALIASES = {chave_identidade(rotulo): destino for rotulo, destino in _ROTULOS.items()}
_TIPOS_DISTINTOS = {
    "cafe": {"capsula", "capsulas", "cappuccino", "capuccino", "filtro", "coador",
             "bebida", "sabor", "composto"},
    "camarao": {"defumado", "seco", "po"},
    "leite": {"condensado", "creme", "po", "fermentado", "composto", "coco"},
    "achocolatado": {"bebida", "cereal", "biscoito", "pronto", "pronta"},
}
_EMBALAGENS = {
    "lata": "lata", "latas": "lata", "sache": "sache", "saches": "sache",
    "garrafa": "garrafa", "garrafas": "garrafa", "frasco": "frasco", "frascos": "frasco",
    "caixa": "caixa", "caixas": "caixa", "pote": "pote", "potes": "pote",
    "bisnaga": "bisnaga", "bisnagas": "bisnaga", "bandeja": "bandeja", "bandejas": "bandeja",
    "vidro": "vidro", "envelope": "envelope", "pacote": "pacote", "pacotes": "pacote",
    "refil": "refil", "refis": "refil", "cartucho": "cartucho", "cartuchos": "cartucho",
}


def produto_canonico(produto: str) -> tuple[str, str | None]:
    """Devolve categoria e variante de um rótulo conhecido ou mantém o original."""
    return ALIASES.get(chave_identidade(produto), (produto, None))


def tipo_embalagem(texto: str) -> str:
    """Normaliza o tipo declarado, inclusive tipos não presentes no vocabulário."""
    chave = chave_identidade(texto)
    return _EMBALAGENS.get(chave, chave)


def tipos_compativeis(produto: str, variante: str, observado: str) -> bool:
    """Rejeita subtipos distintos não solicitados dentro de famílias conhecidas."""
    chave = chave_identidade(produto)
    esperados = set(chave_identidade(f"{produto} {variante}").split())
    descritos = set(chave_identidade(observado).split())
    tipos = _TIPOS_DISTINTOS.get(chave, set()) | {"refil", "acessorio"}
    return not ((tipos & descritos) - esperados)


def variante_compativel(variante: str, observado: str) -> bool:
    """Verifique atributos pedidos, mantendo qualificadores ligados ao seu valor."""
    conectivos = {"de", "da", "do", "das", "dos", "em"}
    pedidos = [p for p in chave_identidade(variante).split() if p not in conectivos]
    rotulo = [p for p in chave_identidade(observado).split() if p not in conectivos]
    if not set(pedidos).issubset(rotulo):
        return False
    qualificados = {"sem", "com", "tipo", "nao"}
    pares_pedidos = {(a, b) for a, b in pairwise(pedidos) if a in qualificados}
    pares_rotulo = set(pairwise(rotulo))
    negados = {b for a, b in pares_rotulo if a in {"nao", "sem"}}
    aceitaveis = {b for a, b in pares_pedidos if a in {"nao", "sem"}}
    return pares_pedidos <= pares_rotulo and not ((set(pedidos) & negados) - aceitaveis)


def embalagem_observada(descricao: str, solicitada: str | None = None) -> str | None:
    """Extrai um tipo inequívoco do rótulo, sem resolver descrições conflitantes."""
    chave = chave_identidade(descricao)
    tipos = {_EMBALAGENS[palavra] for palavra in chave.split() if palavra in _EMBALAGENS}
    if len(tipos) == 1:
        return tipos.pop()
    if not tipos and solicitada:
        tipo = tipo_embalagem(solicitada)
        if tipo and f" {tipo} " in f" {chave} ":
            return tipo
    return None
