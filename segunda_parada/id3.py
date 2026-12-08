"""Classifica correspondências entre observações e catálogo via árvore ID3."""

import math
from collections import Counter
from dataclasses import dataclass, field

from segunda_parada.coletor import normalizar


@dataclass(frozen=True)
class ExemploID3:
    """Representa um registro rotulado com atributos discretos para treino ou teste."""

    atributos: dict[str, str]
    classe: str
    grupo: str = ""


@dataclass
class NoID3:
    """Nó interno ou folha da árvore de decisão induzida pelo algoritmo ID3."""

    classe_majoritaria: str
    atributo: str | None = None
    filhos: dict[str, "NoID3"] = field(default_factory=dict)

    def eh_folha(self) -> bool:
        """Indica se o nó toma a decisão final sem subdividir atributos."""
        return self.atributo is None


def entropia(classes: list[str]) -> float:
    """Calcula a entropia de Shannon (base 2) de uma coleção de rótulos."""
    total = len(classes)
    if total == 0:
        return 0.0
    contagens = Counter(classes)
    return -sum(
        (qtd / total) * math.log2(qtd / total)
        for qtd in contagens.values()
        if qtd > 0
    )


def ganho_informacao(exemplos: list[ExemploID3], atributo: str) -> float:
    """Calcula o ganho de informação ao particionar os exemplos por um atributo."""
    total = len(exemplos)
    if total == 0:
        return 0.0
    entropia_base = entropia([ex.classe for ex in exemplos])
    particoes: dict[str, list[str]] = {}
    for exemplo in exemplos:
        valor = exemplo.atributos[atributo]
        particoes.setdefault(valor, []).append(exemplo.classe)
    entropia_condicional = sum(
        (len(rotulos) / total) * entropia(rotulos)
        for rotulos in particoes.values()
    )
    return entropia_base - entropia_condicional


def treinar_id3(
    exemplos: list[ExemploID3],
    atributos: list[str] | None = None,
    profundidade_maxima: int | None = None,
) -> NoID3:
    """Induz uma árvore de decisão ID3 a partir de exemplos com atributos discretos.

    Levanta ValueError se a lista de exemplos estiver vazia.
    """
    if not exemplos:
        raise ValueError("Informe pelo menos um exemplo rotulado para treinar o ID3.")
    if atributos is None:
        atributos = list(exemplos[0].atributos.keys())

    classes = [ex.classe for ex in exemplos]
    majoritaria = Counter(classes).most_common(1)[0][0]

    if len(set(classes)) == 1 or not atributos or profundidade_maxima == 0:
        return NoID3(classe_majoritaria=majoritaria)

    melhor_atributo = max(atributos, key=lambda attr: ganho_informacao(exemplos, attr))
    if ganho_informacao(exemplos, melhor_atributo) <= 1e-12:
        return NoID3(classe_majoritaria=majoritaria)

    restantes = [attr for attr in atributos if attr != melhor_atributo]
    proxima_profundidade = None if profundidade_maxima is None else profundidade_maxima - 1
    particoes: dict[str, list[ExemploID3]] = {}
    for exemplo in exemplos:
        valor = exemplo.atributos[melhor_atributo]
        particoes.setdefault(valor, []).append(exemplo)

    filhos = {
        valor: treinar_id3(subconjunto, restantes, proxima_profundidade)
        for valor, subconjunto in particoes.items()
    }
    return NoID3(
        classe_majoritaria=majoritaria,
        atributo=melhor_atributo,
        filhos=filhos,
    )


def classificar_id3(arvore: NoID3, atributos: dict[str, str]) -> str:
    """Percorre a árvore ID3 para prever a classe de um novo registro.

    Se encontrar um valor de atributo não visto no treino, retorna a classe
    majoritária do nó atual como fallback determinístico.
    """
    no = arvore
    while not no.eh_folha():
        valor = atributos.get(no.atributo)
        if valor not in no.filhos:
            return no.classe_majoritaria
        no = no.filhos[valor]
    return no.classe_majoritaria


def dividir_por_produto(
    exemplos: list[ExemploID3],
    grupos_teste: set[str],
) -> tuple[list[ExemploID3], list[ExemploID3]]:
    """Separa conjuntos de treino e teste mantendo produtos inteiros isolados."""
    if not grupos_teste or any(not exemplo.grupo for exemplo in exemplos):
        raise ValueError("Informe pelo menos um produto/grupo para o conjunto de teste.")
    treino = [ex for ex in exemplos if ex.grupo not in grupos_teste]
    teste = [ex for ex in exemplos if ex.grupo in grupos_teste]
    if not treino or not teste:
        raise ValueError("A divisão deve deixar exemplos tanto no treino quanto no teste.")
    return treino, teste


def avaliar_id3(arvore: NoID3, teste: list[ExemploID3]) -> dict:
    """Calcula acurácia, precisão, revocação e F1 para a classe positiva 'sim'."""
    if not teste:
        raise ValueError("Informe exemplos de teste para avaliar o modelo.")
    vp = fp = fn = vn = 0
    for exemplo in teste:
        previsto = classificar_id3(arvore, exemplo.atributos)
        real = exemplo.classe
        if previsto == "sim" and real == "sim":
            vp += 1
        elif previsto == "sim" and real != "sim":
            fp += 1
        elif previsto != "sim" and real == "sim":
            fn += 1
        else:
            vn += 1

    total = len(teste)
    acuracia = (vp + vn) / total
    precisao = vp / (vp + fp) if (vp + fp) else 0.0
    revocacao = vp / (vp + fn) if (vp + fn) else 0.0
    f1 = (2 * precisao * revocacao / (precisao + revocacao)) if (precisao + revocacao) else 0.0
    return {
        "total": total,
        "acuracia": round(acuracia, 4),
        "precisao": round(precisao, 4),
        "revocacao": round(revocacao, 4),
        "f1": round(f1, 4),
        "matriz": {"vp": vp, "fp": fp, "fn": fn, "vn": vn},
    }


def extrair_atributos_par(observacao: dict, item_catalogo: dict) -> dict[str, str]:
    """Extrai atributos discretos de uma observação sem GTIN e do item candidato."""
    desc = normalizar(observacao.get("descricao_original", ""))
    cat = normalizar(item_catalogo.get("categoria", ""))
    marca_cat = normalizar(item_catalogo.get("marca") or "")
    variante_cat = normalizar(item_catalogo.get("variante") or "")

    unidade_obs = normalizar(
        observacao.get("unidade_extraida") or observacao.get("unidade_embalagem") or ""
    )
    unidade_cat = normalizar(item_catalogo.get("unidade") or "")

    qtd_obs = observacao.get("quantidade_extraida") or observacao.get("quantidade_embalagem")
    qtd_cat = item_catalogo.get("quantidade")
    if qtd_obs and qtd_cat and float(qtd_obs) > 0 and float(qtd_cat) > 0:
        razao = float(qtd_obs) / float(qtd_cat)
        if abs(razao - 1.0) <= 0.05:
            medida = "exata"
        elif 0.8 <= razao <= 1.25:
            medida = "proxima"
        else:
            medida = "divergente"
    else:
        medida = "ausente"

    return {
        "categoria_na_descricao": "sim" if cat and cat in desc else "nao",
        "marca_na_descricao": "sim" if marca_cat and marca_cat in desc else ("sem_marca" if not marca_cat else "nao"),
        "variante_na_descricao": "sim" if variante_cat and variante_cat in desc else ("sem_variante" if not variante_cat else "nao"),
        "unidade_igual": "sim" if unidade_obs and unidade_obs == unidade_cat else ("ausente" if not unidade_obs else "nao"),
        "medida_embalagem": medida,
    }
