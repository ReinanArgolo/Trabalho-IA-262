"""Fornece ao motor preços simulados ou observações catalogadas do Neon."""

import json
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

_DEMO = Path(__file__).resolve().parents[1] / "exemplos" / "lote_demo.json"
_UNIDADES = {"l": "L", "ml": "mL"}
_SQL = """
    WITH lote_elegivel AS (
        SELECT l.id, l.fonte, max(o.coletado_em) AS data_lote
        FROM segunda_parada.lote_coleta l
        JOIN segunda_parada.observacao_preco o ON o.lote_id = l.id
        JOIN segunda_parada.municipio m ON m.codigo_ibge = o.municipio_ibge
        WHERE m.nome = %(cidade)s AND l.tipo_dado = 'real'
          AND (%(lote_id)s = '' OR l.id = %(lote_id)s)
        GROUP BY l.id
        ORDER BY data_lote DESC, l.id DESC
        LIMIT 1
    )
    SELECT l.id AS lote_id, l.fonte, l.data_lote, m.nome AS cidade,
           f.id AS filial_id, f.nome AS filial, f.endereco,
           p.categoria AS produto, p.marca, p.variante, p.gtin,
           p.quantidade, p.unidade, o.preco_centavos,
           o.coletado_em AS observado_em, o.registro_csv,
           p.id AS produto_embalagem_id
    FROM lote_elegivel l
    JOIN segunda_parada.observacao_preco o ON o.lote_id = l.id
    JOIN segunda_parada.municipio m ON m.codigo_ibge = o.municipio_ibge
    JOIN segunda_parada.filial f ON f.id = o.filial_id
    LEFT JOIN segunda_parada.produto_embalagem p ON p.id = o.produto_embalagem_id
    WHERE m.nome = %(cidade)s
    ORDER BY o.coletado_em DESC, o.registro_csv DESC
"""


def lote_simulado(cidade: str) -> dict:
    """Carrega o cenário fictício e devolve somente ofertas da cidade informada.

    Propaga erros de leitura ou JSON quando o cenário não está disponível.
    """
    lote = json.loads(_DEMO.read_text(encoding="utf-8"))
    lote["ofertas"] = [oferta for oferta in lote["ofertas"] if oferta["cidade"] == cidade]
    return lote


def lote_neon(cidade: str) -> dict:
    """Consulta um único lote real da cidade e devolve ofertas de produtos catalogados.

    DATABASE_URL configura a conexão e LOTE_PRECOS limita a seleção, se
    informado. Sem lote explícito, usa o mais recente pela data de coleta.
    Mantém a observação mais recente por filial e embalagem dentro do lote.
    Levanta RuntimeError se a conexão estiver ausente ou não puder ser usada.
    """
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("Configure DATABASE_URL para consultar o Neon.")
    lote_id = os.environ.get("LOTE_PRECOS", "").strip()
    try:
        with psycopg.connect(url, connect_timeout=10, row_factory=dict_row) as conexao:
            conexao.read_only = True
            with conexao.cursor() as cursor:
                cursor.execute(_SQL, {"cidade": cidade, "lote_id": lote_id})
                linhas = cursor.fetchall()
    except psycopg.Error as erro:
        codigo = erro.sqlstate or type(erro).__name__
        raise RuntimeError(f"Falha ao consultar preços do Neon em {cidade} ({codigo}).") from None

    lote = {"lote_id": None, "tipo": "real", "fonte": None, "data": None, "ofertas": [],
            "lote_solicitado": lote_id or None, "observacoes_sem_catalogo": 0}
    if not linhas:
        return lote
    primeira = linhas[0]
    lote.update(lote_id=primeira["lote_id"], fonte=primeira["fonte"],
                data=primeira["data_lote"].isoformat())
    vistas = set()
    for linha in linhas:
        produto_id = linha["produto_embalagem_id"]
        if produto_id is None:
            lote["observacoes_sem_catalogo"] += 1
            continue
        chave = linha["filial_id"], produto_id
        if chave in vistas:
            continue
        vistas.add(chave)
        linha = {k: v for k, v in linha.items() if k != "data_lote"}
        linha["unidade"] = _UNIDADES.get(linha["unidade"], linha["unidade"])
        linha["quantidade"] = str(linha["quantidade"])
        linha["observado_em"] = linha["observado_em"].isoformat()
        lote["ofertas"].append(linha)
    return lote


def fonte_configurada():
    """Devolve o leitor escolhido em FONTE_PRECOS, simulado por padrão."""
    modo = os.environ.get("FONTE_PRECOS", "simulado")
    if modo == "simulado":
        return lote_simulado
    if modo == "neon":
        return lote_neon
    raise ValueError("FONTE_PRECOS deve ser simulado ou neon.")
