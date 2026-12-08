"""Compara planos de compra em até duas filiais por busca de custo uniforme."""

import argparse
import heapq
import json
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations, count
from pathlib import Path
from unicodedata import normalize

from segunda_parada.identidade import (
    chave_identidade,
    embalagem_observada,
    produto_canonico,
    tipo_embalagem,
    tipos_compativeis,
    variante_compativel,
)

_UNIDADES = {"kg": ("g", 1000), "g": ("g", 1), "L": ("mL", 1000),
             "mL": ("mL", 1), "un": ("un", 1), "pct": ("pct", 1)}


def chave_texto(texto: str) -> str:
    """Padroniza grafia sem alterar o texto exibido ao usuário."""
    return " ".join(normalize("NFKC", texto).casefold().split())


def _identidade(oferta):
    if oferta.get("filial_id") is not None:
        return ("id", str(oferta["filial_id"]))
    return ("legado", oferta["filial"], oferta.get("endereco", ""))


def _compativel(item, oferta, campo):
    desejado = item.get(campo)
    observado = oferta.get(campo)
    if not desejado:
        return True
    if not observado:
        return False
    if campo == "gtin":
        return desejado == observado
    if campo == "variante":
        return variante_compativel(desejado, observado)
    return chave_identidade(desejado) == chave_identidade(observado)


def _medida(registro):
    unidade, fator = _UNIDADES[registro["unidade"]]
    valor = Decimal(str(registro["quantidade"]).replace(",", ".")) * fator
    if not valor.is_finite() or valor <= 0 or valor != valor.to_integral_value():
        raise ValueError("Informe uma quantidade positiva e inteira em g, mL, unidades ou pacotes.")
    return int(valor), unidade


def _cotar_sku_uma_vez(opcoes):
    # A promoção de linhas brutas não deve reintroduzir um preço antigo do
    # mesmo SKU já presente no catálogo; sem GTIN não presumimos identidade.
    identificadas = {}
    selecionadas = []
    for opcao in opcoes:
        gtin = opcao.get("gtin")
        if not gtin:
            selecionadas.append(opcao)
            continue
        chave = (_identidade(opcao), gtin, opcao.get("formato_venda", "embalagem"))
        atual = identificadas.get(chave)
        preferencia = (opcao.get("source_type") != "historical", opcao.get("observado_em") or "")
        if atual is None:
            identificadas[chave] = (preferencia, len(selecionadas))
            selecionadas.append(opcao)
        elif preferencia > atual[0]:
            selecionadas[atual[1]] = opcao
            identificadas[chave] = (preferencia, atual[1])
    return selecionadas


def _opcoes(item, ofertas, *, priorizar_principal=True):
    pedido, unidade = _medida(item)
    categoria, implicita = produto_canonico(item["produto"])
    variante = item.get("variante") or implicita
    desejado = {**item, "produto": categoria, "variante": variante}
    embalagem = item.get("tipo_embalagem")
    conteudo = item.get("conteudo_embalagem")
    medida_exigida = _medida(conteudo) if conteudo else None
    opcoes = []
    for oferta in ofertas:
        if item.get("aceita_troca") and not oferta.get("marca"):
            continue
        produto_oferta, variante_implicita = produto_canonico(oferta["produto"])
        variante_oferta = oferta.get("variante") or variante_implicita
        identidade = {**oferta, "produto": produto_oferta, "variante": variante_oferta}
        if any(not _compativel(desejado, identidade, campo)
               for campo in ("produto", "variante", "marca", "gtin")):
            continue
        if not tipos_compativeis(categoria, f"{variante or ''} {embalagem or ''}", variante_oferta or ""):
            continue
        tipo_declarado = oferta.get("tipo_embalagem")
        tipo = tipo_embalagem(tipo_declarado) if tipo_declarado else embalagem_observada(
            oferta.get("descricao") or "", embalagem,
        )
        if embalagem and tipo != tipo_embalagem(embalagem):
            continue
        preco = oferta["preco_centavos"]
        if oferta.get("formato_venda") == "kg":
            if unidade != "g" or embalagem or medida_exigida:
                continue
            if type(preco) is not int or preco <= 0:
                raise ValueError("Preço por kg deve ser um inteiro positivo em centavos.")
            subtotal = int((Decimal(preco) * pedido / 1000).quantize(Decimal(1), ROUND_HALF_UP))
            opcoes.append({**oferta, "embalagens": None, "solicitado": pedido, "comprado": pedido,
                           "unidade_base": "g", "unidade_solicitada": unidade,
                           "subtotal_centavos": subtotal})
            continue
        tamanho, base = _medida(oferta)
        if medida_exigida and medida_exigida != (tamanho, base):
            continue
        contar_embalagens = unidade == "pct" or (
            unidade == "un" and bool(embalagem or oferta.get("vendido_por_unidade"))
        )
        if not contar_embalagens and unidade != base:
            continue
        if type(preco) is not int or preco <= 0:
            raise ValueError("Preço de embalagem deve ser um inteiro positivo em centavos.")
        pacotes = pedido if contar_embalagens else (pedido + tamanho - 1) // tamanho
        opcoes.append({**oferta, "tipo_embalagem": tipo, "embalagens": pacotes, "solicitado": pedido,
                       "comprado": tamanho * pacotes, "unidade_base": base,
                       "unidade_solicitada": unidade,
                       "subtotal_centavos": pacotes * preco})
    opcoes = _cotar_sku_uma_vez(opcoes)
    if not priorizar_principal:
        return opcoes
    atuais = {_identidade(opcao) for opcao in opcoes if opcao.get("source_type") != "historical"}
    return [opcao for opcao in opcoes if opcao.get("source_type") != "historical"
            or _identidade(opcao) not in atuais]


def comparar_cesta(itens, lote, cidade, taxa_centavos=None, limite_filiais=2):
    """Calcula o menor custo para cada número permitido de filiais.

    Recebe itens com produto, quantidade, unidade e restrições opcionais de
    variante, marca, tipo/conteúdo de embalagem ou GTIN. O lote contém metadados
    e ofertas de suas filiais. Cotações históricas cobrem lacunas por filial.
    Cada item é atendido por uma única oferta, em embalagens inteiras ou pelo
    peso pedido para ofertas explicitamente cotadas por kg. A unidade pct
    pede essa quantidade de embalagens; não representa peso nem unidades
    avulsas dentro do pacote. A taxa adicional,
    em centavos, pode ficar desconhecida. O limite de filiais é um ou dois.

    Retorna planos completos indexados pelo número de filiais, lacunas e dados
    de origem. Quando não há plano completo, inclui uma oferta por item coberto,
    sem recomendar um total da cesta. Um plano dividido sem taxa conhecida tem
    apenas subtotal.
    Levanta ValueError para limites, quantidades ou preços inválidos e KeyError
    para campos obrigatórios ausentes ou unidades desconhecidas.
    """
    if not itens or any(not item.get("produto") for item in itens):
        raise ValueError("Informe pelo menos um item e identifique cada produto.")
    if type(limite_filiais) is not int or limite_filiais not in (1, 2):
        raise ValueError("Escolha uma ou duas filiais.")
    if taxa_centavos is not None and (type(taxa_centavos) is not int or taxa_centavos < 0):
        raise ValueError("A taxa deve ser um inteiro não negativo em centavos.")

    ofertas = [oferta for oferta in lote["ofertas"] if oferta["cidade"] == cidade]
    filiais = {_identidade(oferta): oferta for oferta in ofertas}
    escolhas = [_opcoes(item, ofertas) for item in itens]
    cobertura = [
        {
            "filial_id": oferta.get("filial_id"),
            "filial": oferta["filial"],
            "endereco": oferta.get("endereco", ""),
            "faltantes": [item for item, opcoes in zip(itens, escolhas)
                          if all(_identidade(opcao) != filial for opcao in opcoes)],
        }
        for filial, oferta in sorted(filiais.items())
    ]
    faltantes = {
        " — ".join(filter(None, (linha["filial"], linha["endereco"]))): linha["faltantes"]
        for linha in cobertura
    }

    # Para o mesmo índice e conjunto de filiais, as escolhas futuras são idênticas.
    inicial = (0, frozenset())
    # Dá preferência a preços atuais; entre planos com o mesmo número de
    # cotações históricas, usa o menor custo.
    custos = {inicial: (0, 0)}
    anteriores = {}
    ordem = count()
    fila = [(custos[inicial], next(ordem), inicial)]
    planos = {}
    while fila and len(planos) < limite_filiais:
        prioridade, _, estado = heapq.heappop(fila)
        if prioridade != custos[estado]:
            continue
        historicas, custo = prioridade
        indice, usadas = estado
        if indice == len(itens):
            if len(usadas) not in planos:
                compras = []
                cursor = estado
                while cursor != inicial:
                    cursor, compra = anteriores[cursor]
                    compras.append(compra)
                taxa = taxa_centavos if len(usadas) == 2 else 0
                planos[len(usadas)] = {
                    "compras": compras[::-1], "subtotal_centavos": custo - (taxa or 0),
                    "taxa_centavos": taxa, "total_centavos": custo if taxa is not None else None,
                }
            continue
        for opcao in escolhas[indice]:
            novas = usadas | {_identidade(opcao)}
            if len(novas) > limite_filiais:
                continue
            adicional = (taxa_centavos or 0) if len(usadas) == 1 and len(novas) == 2 else 0
            proximo = (indice + 1, novas)
            nova_prioridade = (historicas + (opcao.get("source_type") == "historical"),
                               custo + opcao["subtotal_centavos"] + adicional)
            if proximo not in custos or nova_prioridade < custos[proximo]:
                custos[proximo] = nova_prioridade
                anteriores[proximo] = estado, opcao
                heapq.heappush(fila, (nova_prioridade, next(ordem), proximo))

    empate = None
    if 1 in planos and 2 in planos:
        diferenca = planos[1]["subtotal_centavos"] - planos[2]["subtotal_centavos"]
        if diferenca >= 0:
            empate = diferenca
    parciais = [
        {"indice": indice, "compra": min(opcoes, key=lambda opcao: opcao["subtotal_centavos"])}
        for indice, opcoes in enumerate(escolhas) if opcoes
    ] if not planos else []
    outras_marcas = []
    for item, opcoes in zip(itens, escolhas):
        if opcoes or not item.get("marca") or item.get("gtin"):
            continue
        livres = _opcoes({**item, "marca": None}, ofertas)
        marcas = sorted({oferta["marca"] for oferta in livres if oferta.get("marca")})
        if marcas:
            outras_marcas.append({"produto": item["produto"], "marca_pedida": item["marca"],
                                  "marcas_disponiveis": marcas})
    return {"origem": {k: lote[k] for k in ("lote_id", "tipo", "fonte", "data")},
            "cidade": cidade, "itens": itens, "taxa_centavos": taxa_centavos,
            "limite_filiais": limite_filiais, "planos": planos, "faltantes_por_filial": faltantes,
            "cobertura": cobertura,
            "ofertas_parciais": parciais,
            "outras_marcas": outras_marcas,
            "sem_oferta": [item for item, opcoes in zip(itens, escolhas) if not opcoes],
            "situacao_cobertura": ("completa" if planos else
                                  "itens_sem_preco" if not all(escolhas) else "limite_filiais"),
            "taxa_de_empate_centavos": empate}


def comparar_parcial(itens: list[dict], ofertas: list[dict], cidade: str) -> dict | None:
    """Ordena filiais por cobertura e custo confirmado, sem somar itens pendentes.

    Usa as mesmas conversões do plano completo. Na primeira filial, sugere
    um substituto por item pendente, da mesma categoria e com medida compatível.
    Devolve None quando nenhuma filial tem um preço utilizável.
    """
    locais = [oferta for oferta in ofertas if oferta["cidade"] == cidade]
    por_filial = {}
    for indice, item in enumerate(itens):
        for compra in _opcoes(item, locais):
            filial = por_filial.setdefault(_identidade(compra), {})
            anterior = filial.get(indice)
            if anterior is None or compra["subtotal_centavos"] < anterior["subtotal_centavos"]:
                filial[indice] = compra
    if not por_filial:
        return None
    ranking = []
    for identidade, compras in por_filial.items():
        primeira = next(iter(compras.values()))
        ranking.append({
            "identidade": identidade, "filial": primeira["filial"],
            "endereco": primeira.get("endereco"), "cobertos": len(compras),
            "subtotal_centavos": sum(compra["subtotal_centavos"] for compra in compras.values()),
        })
    ranking.sort(key=lambda filial: (-filial["cobertos"], filial["subtotal_centavos"],
                                   filial["filial"], filial["identidade"]))
    identidade = ranking[0]["identidade"]
    compras = por_filial[identidade]
    mercado = [oferta for oferta in locais if _identidade(oferta) == identidade]
    substituicoes = []
    for indice, item in enumerate(itens):
        if indice in compras or not (item.get("marca") or item.get("gtin")):
            continue
        livre = {**item, "marca": None, "gtin": None, "aceita_troca": False}
        alternativas = _opcoes(livre, mercado, priorizar_principal=False)
        mais_barata = min(
            (opcao for opcao in alternativas if opcao.get("marca")),
            key=lambda opcao: opcao["subtotal_centavos"], default=None,
        )
        if mais_barata:
            substituicoes.append({"indice": indice, "compra": mais_barata})
    return {
        "ranking": [{k: v for k, v in filial.items() if k != "identidade"}
                    for filial in ranking[:5]],
        "compras": [{"indice": indice, "compra": compra} for indice, compra in compras.items()],
        "substituicoes": substituicoes,
    }


def ajustar_orcamento(itens, lote, cidade, orcamento_centavos, taxa_centavos=None,
                     limite_filiais=2):
    """Busca por camadas a cesta viável com menos trocas e desempata pelo total.

    Recebe a mesma entrada de comparar_cesta e um orçamento inteiro em centavos.
    Uma marca informada só pode mudar quando o item tem aceita_troca=True.
    Retorna o plano confirmado, suas trocas e, quando aplicável, uma alternativa
    condicionada à taxa de deslocamento. Sem solução, informa cobertura ou excesso.
    Levanta ValueError para orçamento ou preferência inválidos e propaga os erros
    de validação de comparar_cesta.
    """
    if type(orcamento_centavos) is not int or orcamento_centavos < 0:
        raise ValueError("Informe um orçamento inteiro não negativo em centavos.")
    flexiveis = []
    for indice, item in enumerate(itens):
        permite = item.get("aceita_troca", False)
        if type(permite) is not bool or (permite and not item.get("marca")):
            raise ValueError("Use aceita_troca como booleano e indique a marca a substituir.")
        if permite:
            flexiveis.append(indice)

    melhor = None
    condicional = None
    menor_subtotal = None
    for camada in range(len(flexiveis) + 1):
        # Cada combinação é um estado distinto da camada, independente da ordem das trocas.
        for liberadas in combinations(flexiveis, camada):
            pedido = [dict(item, marca=None) if i in liberadas else item
                      for i, item in enumerate(itens)]
            comparacao = comparar_cesta(pedido, lote, cidade, taxa_centavos, limite_filiais)
            for plano in comparacao["planos"].values():
                trocas = [
                    {"indice": i, "produto": itens[i]["produto"], "de": itens[i]["marca"],
                     "para": plano["compras"][i].get("marca")}
                    for i in liberadas if not _compativel(itens[i], plano["compras"][i], "marca")
                ]
                candidato = {**plano, "trocas": trocas}
                total = plano["total_centavos"]
                if total is None:
                    subtotal = plano["subtotal_centavos"]
                    if menor_subtotal is None or subtotal < menor_subtotal:
                        menor_subtotal = subtotal
                    margem = orcamento_centavos - subtotal
                    chave = (len(trocas), subtotal)
                    if margem >= 0 and (condicional is None or chave < condicional[0]):
                        condicional = chave, {**candidato, "taxa_maxima_centavos": margem}
                    continue
                if melhor is None or total < melhor["total_centavos"]:
                    melhor = candidato
        if melhor is not None and melhor["total_centavos"] <= orcamento_centavos:
            break

    resultado = {"origem": comparacao["origem"], "cidade": cidade, "itens": itens,
                 "orcamento_centavos": orcamento_centavos, "taxa_centavos": taxa_centavos,
                 "limite_filiais": limite_filiais, "plano": melhor,
                 "alternativa_condicional": condicional[1] if condicional else None}
    if melhor is not None and melhor["total_centavos"] <= orcamento_centavos:
        resultado["status"] = "dentro_do_orcamento"
    elif condicional:
        resultado["status"] = "depende_do_deslocamento"
    elif melhor or menor_subtotal is not None:
        resultado["status"] = "acima_do_orcamento"
        valores = [v for v in (melhor and melhor["total_centavos"], menor_subtotal)
                   if v is not None]
        resultado["excesso_minimo_centavos"] = min(valores) - orcamento_centavos
    else:
        resultado.update(status="sem_cobertura", sem_oferta=comparacao["sem_oferta"],
                         faltantes_por_filial=comparacao["faltantes_por_filial"])
    return resultado


def main():
    """Lê o cenário e imprime a comparação ou as trocas para o orçamento informado."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cenario", type=Path)
    parser.add_argument("--taxa-centavos", type=int)
    parser.add_argument("--orcamento-centavos", type=int)
    parser.add_argument("--limite-filiais", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    try:
        dados = json.loads(args.cenario.read_text(encoding="utf-8"))
        entrada = {campo: dados[campo] for campo in ("itens", "lote", "cidade")}
        entrada.update(taxa_centavos=args.taxa_centavos, limite_filiais=args.limite_filiais)
        if args.orcamento_centavos is None:
            resultado = comparar_cesta(**entrada)
        else:
            resultado = ajustar_orcamento(**entrada, orcamento_centavos=args.orcamento_centavos)
    except (OSError, ValueError, KeyError, ArithmeticError) as erro:
        parser.error(str(erro))
    print(json.dumps(resultado, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
