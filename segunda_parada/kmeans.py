"""Agrupa perfis de filiais por nível de preço e cobertura via K-Means."""

import math
import random
from dataclasses import dataclass
from decimal import Decimal

from segunda_parada.cesta import chave_texto


@dataclass(frozen=True)
class PerfilFilial:
    """Representa os indicadores numéricos agregados de uma filial em um lote."""

    filial_id: str
    filial: str
    endereco: str
    indice_preco_medio: float
    cobertura_itens: float
    ofertas_analisadas: int


def _embalagem(oferta):
    if oferta.get("gtin"):
        return ("gtin", oferta["gtin"])
    if oferta.get("produto_embalagem_id") is not None:
        return ("id", oferta["produto_embalagem_id"])
    return (
        "descricao", chave_texto(oferta["produto"]), chave_texto(oferta.get("marca") or ""),
        chave_texto(oferta.get("variante") or ""), oferta.get("unidade"),
        Decimal(str(oferta["quantidade"])) if "quantidade" in oferta else None,
    )


def extrair_perfis_filiais(lote: dict, cidade: str | None = None) -> list[PerfilFilial]:
    """Calcula índice de preço relativo e cobertura de produtos por filial.

    O índice de preço relativo mede a razão média entre o preço da filial e o
    menor preço da mesma embalagem na cidade (1.0 indica o menor preço).
    Levanta ValueError se o lote contiver várias cidades sem um filtro explícito.
    """
    ofertas = [
        o for o in lote.get("ofertas", [])
        if cidade is None or o.get("cidade") == cidade
    ]
    if not ofertas:
        return []
    if len({oferta.get("cidade") for oferta in ofertas}) > 1:
        raise ValueError("Escolha uma cidade para calcular os perfis de preço.")

    menores_por_produto = {}
    for oferta in ofertas:
        produto = _embalagem(oferta)
        preco = oferta["preco_centavos"]
        if type(preco) is not int or preco <= 0:
            raise ValueError("Preço de embalagem deve ser um inteiro positivo em centavos.")
        if produto not in menores_por_produto or preco < menores_por_produto[produto]:
            menores_por_produto[produto] = preco

    total_produtos = len(menores_por_produto)
    agrupado: dict[str, dict] = {}
    for oferta in ofertas:
        chave = str(oferta.get("filial_id") or f"{oferta['filial']}|{oferta.get('endereco', '')}")
        registro = agrupado.setdefault(
            chave,
            {
                "filial_id": chave,
                "filial": oferta["filial"],
                "endereco": oferta.get("endereco", ""),
                "razoes": [],
                "produtos": set(),
            },
        )
        produto = _embalagem(oferta)
        registro["razoes"].append(int(oferta["preco_centavos"]) / menores_por_produto[produto])
        registro["produtos"].add(produto)

    perfis = []
    for registro in agrupado.values():
        razoes = registro["razoes"]
        perfis.append(
            PerfilFilial(
                filial_id=registro["filial_id"],
                filial=registro["filial"],
                endereco=registro["endereco"],
                indice_preco_medio=round(sum(razoes) / len(razoes), 4),
                cobertura_itens=round(len(registro["produtos"]) / total_produtos, 4),
                ofertas_analisadas=len(razoes),
            )
        )
    return sorted(perfis, key=lambda p: p.filial_id)


def _normalizar_pontos(pontos: list[tuple[float, ...]]) -> list[tuple[float, ...]]:
    dimensoes = len(pontos[0])
    minimos = [min(p[d] for p in pontos) for d in range(dimensoes)]
    maximos = [max(p[d] for p in pontos) for d in range(dimensoes)]
    normalizados = []
    for ponto in pontos:
        coords = []
        for d in range(dimensoes):
            amplitude = maximos[d] - minimos[d]
            coords.append((ponto[d] - minimos[d]) / amplitude if amplitude > 0 else 0.0)
        normalizados.append(tuple(coords))
    return normalizados


def _distancia_quadratica(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b))


def executar_kmeans(
    pontos: list[tuple[float, ...]],
    k: int,
    *,
    semente: int = 42,
    max_iteracoes: int = 100,
    normalizar: bool = True,
) -> dict:
    """Agrupa vetores numéricos em k clusters usando distância euclidiana.

    Retorna dicionário com atribuicoes (índice do cluster por ponto), centroides
    na escala original, inercia (soma das distâncias quadráticas) e iteracoes.
    """
    if not pontos:
        raise ValueError("Informe pelo menos um ponto para agrupar.")
    if type(k) is not int or k <= 0 or k > len(pontos):
        raise ValueError("Informe um número de clusters k entre 1 e o total de pontos.")

    dimensoes = len(pontos[0])
    if (not dimensoes or any(len(p) != dimensoes for p in pontos)
            or any(not math.isfinite(valor) for ponto in pontos for valor in ponto)):
        raise ValueError("Todos os pontos devem ter a mesma dimensão e coordenadas finitas.")
    if type(max_iteracoes) is not int or max_iteracoes < 1:
        raise ValueError("Informe um limite positivo de iterações.")

    escala = _normalizar_pontos(pontos) if normalizar else list(pontos)
    gerador = random.Random(semente)
    indices_iniciais = gerador.sample(range(len(escala)), k)
    centroides = [escala[i] for i in indices_iniciais]

    atribuicoes = [-1] * len(escala)
    iteracoes = 0
    for iteracao in range(1, max_iteracoes + 1):
        iteracoes = iteracao
        novas = [
            min(range(k), key=lambda c: _distancia_quadratica(ponto, centroides[c]))
            for ponto in escala
        ]
        if novas == atribuicoes:
            break
        atribuicoes = novas

        for c in range(k):
            membros = [escala[i] for i, grupo in enumerate(atribuicoes) if grupo == c]
            if membros:
                centroides[c] = tuple(
                    sum(m[d] for m in membros) / len(membros) for d in range(dimensoes)
                )

    centroides_originais = []
    for c in range(k):
        membros_orig = [pontos[i] for i, grupo in enumerate(atribuicoes) if grupo == c]
        if membros_orig:
            centroides_originais.append(
                tuple(round(sum(m[d] for m in membros_orig) / len(membros_orig), 4)
                      for d in range(dimensoes))
            )
        else:
            centroides_originais.append(tuple(0.0 for _ in range(dimensoes)))

    inercia = sum(
        _distancia_quadratica(escala[i], centroides[atribuicoes[i]])
        for i in range(len(escala))
    )
    return {
        "atribuicoes": atribuicoes,
        "centroides": centroides_originais,
        "inercia": round(inercia, 6),
        "iteracoes": iteracoes,
    }


def agrupar_perfis_filiais(
    perfis: list[PerfilFilial],
    k: int = 2,
    *,
    semente: int = 42,
) -> list[dict]:
    """Agrupa filiais pelo par (índice de preço médio, cobertura de itens)."""
    if not perfis:
        raise ValueError("Informe pelo menos um perfil de filial.")
    pontos = [(p.indice_preco_medio, p.cobertura_itens) for p in perfis]
    resultado = executar_kmeans(pontos, k, semente=semente, normalizar=True)
    return [
        {
            "cluster": grupo,
            "filial_id": perfil.filial_id,
            "filial": perfil.filial,
            "endereco": perfil.endereco,
            "indice_preco_medio": perfil.indice_preco_medio,
            "cobertura_itens": perfil.cobertura_itens,
            "ofertas_analisadas": perfil.ofertas_analisadas,
        }
        for perfil, grupo in zip(perfis, resultado["atribuicoes"])
    ]
