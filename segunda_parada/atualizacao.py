"""Atualiza preços ausentes em segundo plano, com alternativas por item."""

import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

import psycopg

from segunda_parada.coletor import (
    CIDADES,
    TIMEOUT_PORTAL,
    TIMEOUT_PORTAL_PAUSADO,
    agora,
    coletar_lote,
    normalizar,
)
from segunda_parada.encontrados import tem_oferta, termos_busca
from segunda_parada.importador import importar_lote

_LOG = logging.getLogger(__name__)
_RECONSULTA = 6 * 60 * 60
_INTERVALO_FALHA = 120
_VERIFICACAO = "verificacao_portal"
_ATIVOS = {"pendente", "em_coleta"}
_LIMITE = 48
_SQL_VINCULAR = """
    UPDATE segunda_parada.observacao_preco o
    SET produto_embalagem_id = p.id
    FROM segunda_parada.produto_embalagem p
    WHERE o.lote_id = %s AND o.produto_embalagem_id IS NULL
      AND o.gtin_informado = p.gtin
      AND (o.quantidade_extraida, o.unidade_extraida) = (p.quantidade, p.unidade)
      AND ltrim(o.gtin_informado, '0') NOT LIKE '2%%'
      AND o.referencia_venda_exibida !~* '(/|por[[:space:]]+) *kg|porção|porcao'
      AND o.descricao_original !~* '\\mpor(ç|c)(ã|a)o\\M|\\mpr[[:space:]]*$'
"""
_SQL_RESUMO = """
    SELECT termo, count(*) FILTER (WHERE produto_embalagem_id IS NOT NULL), count(*)
    FROM segunda_parada.observacao_preco WHERE lote_id = %s GROUP BY termo
"""
_SQL_RECENTES = """
    SELECT DISTINCT ON (lower(q.termo)) lower(q.termo), l.id, q.status,
           count(o.produto_embalagem_id), count(o.registro_csv)
    FROM segunda_parada.consulta_coleta q
    JOIN segunda_parada.lote_coleta l ON l.id = q.lote_id
    LEFT JOIN segunda_parada.observacao_preco o
      ON (o.lote_id, o.municipio_ibge, o.termo) = (q.lote_id, q.municipio_ibge, q.termo)
    WHERE q.municipio_ibge = %s AND lower(q.termo) = ANY(%s) AND q.status <> 'erro'
      AND l.tipo_dado = 'real' AND l.configuracao->>'fluxo' = 'atualizacao_chat'
      AND l.importado_em >= CURRENT_TIMESTAMP - INTERVAL '6 hours'
    GROUP BY l.id, q.termo, q.status
    ORDER BY lower(q.termo), l.importado_em DESC, l.id DESC
"""


def _resultado(status, lote, catalogadas, total):
    if catalogadas:
        status = "coletado"
    elif total:
        status = "encontrado"
    return {"status": status, "lote": lote, "catalogadas": catalogadas,
            "observacoes": total}


def _recentes(cidade, termos):
    por_chave = {termo.lower(): termo for termo in termos}
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as conexao:
        conexao.read_only = True
        linhas = conexao.execute(_SQL_RECENTES, (CIDADES[cidade], list(por_chave)))
        return {
            por_chave[chave]: _resultado(status, lote, aptas, total)
            for chave, lote, status, aptas, total in linhas
        }


def _executar_coleta(cidade, termos):
    retorno = _recentes(cidade, termos)
    novos = [termo for termo in termos if termo not in retorno]
    if not novos:
        return retorno
    diretorio, _codigo = coletar_lote([cidade], novos, Path("output/playwright"))
    relatorio = json.loads((diretorio / "relatorio.json").read_text(encoding="utf-8"))
    lote = relatorio["lote_id"]
    retorno.update({termo: {"status": "falhou", "lote": lote} for termo in novos})
    consultas = relatorio["consultas"]
    for consulta in consultas:
        if consulta.get("motivo"):
            retorno[consulta["consulta"]]["motivo"] = consulta["motivo"]
        if consulta.get("etapa"):
            retorno[consulta["consulta"]]["etapa"] = consulta["etapa"]
    if (any(consulta.get("motivo") == _VERIFICACAO for consulta in consultas)
            and all(consulta["status"] == "erro" for consulta in consultas)):
        _LOG.warning("atualizacao_interrompida cidade=%s lote=%s motivo=%s",
                     cidade, lote, _VERIFICACAO)
        return retorno
    resumo = importar_lote(
        diretorio, tipo_dado="real", configuracao={"fluxo": "atualizacao_chat"},
    )
    (diretorio / "importacao.json").write_text(
        json.dumps(resumo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    if resumo["status"] not in {"importado", "ja_importado"}:
        _LOG.warning("atualizacao_importacao lote=%s etapa=%s", lote, resumo["etapa"])
        return retorno

    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as conexao:
        conexao.execute(_SQL_VINCULAR, (lote,))
        contagens = {
            termo: (aptas, total)
            for termo, aptas, total in conexao.execute(_SQL_RESUMO, (lote,))
        }

    for consulta in consultas:
        termo = consulta["consulta"]
        aptas, total = contagens.get(termo, (0, 0))
        retorno[termo] = _resultado(consulta["status"], lote, aptas, total)
        if consulta.get("motivo"):
            retorno[termo]["motivo"] = consulta["motivo"]
        if consulta.get("etapa"):
            retorno[termo]["etapa"] = consulta["etapa"]
    return retorno


class Atualizacoes:
    """Deduplica buscas e pausa coletas por verificação ou timeouts repetidos."""

    def __init__(self, executar=_executar_coleta, consultar=None, *, cooldown_verificacao=None):
        """Inicializa a fila, com coletor e leitura do lote injetáveis.

        Consultar recebe a cidade e devolve o lote que o motor usa para
        decidir se um termo já teve uma oferta compatível.
        cooldown_verificacao é a pausa em segundos, após verificação ou
        timeouts consecutivos, para toda a instância,
        ou usa PORTAL_COOLDOWN_SEGUNDOS (60 por padrão). Valores inferiores
        a um segundo levantam ValueError.
        """
        self._executar = executar
        self._consultar = consultar
        self._fila = ThreadPoolExecutor(max_workers=1, thread_name_prefix="coleta-precos")
        self._trava = Lock()
        self._buscas = {}
        self._verificacao_ate = 0.0
        self._motivo_pausa = _VERIFICACAO
        self._timeouts_seguidos = 0
        self._cooldown_verificacao = int(
            os.environ.get("PORTAL_COOLDOWN_SEGUNDOS", "60")
            if cooldown_verificacao is None else cooldown_verificacao
        )
        if self._cooldown_verificacao < 1:
            raise ValueError("PORTAL_COOLDOWN_SEGUNDOS precisa ser de pelo menos um segundo.")

    def solicitar(self, cidade: str, itens: list[dict]) -> list[dict]:
        """Agenda buscas faltantes e retorna seus estados, inclusive a pausa do portal."""
        novas = {}
        resposta = []
        with self._trava:
            agora_mono = monotonic()
            ativos = {
                chave: busca for chave, busca in self._buscas.items() if busca["status"] in _ATIVOS
            }
            recentes = [
                (chave, busca) for chave, busca in self._buscas.items()
                if busca["status"] not in _ATIVOS and busca["_expira"] > agora_mono
            ]
            self._buscas = {**dict(recentes[-256:]), **ativos}
            for item in sorted(itens, key=lambda item: termos_busca(item)[0]):
                termos = termos_busca(item)
                termo = termos[0]
                conteudo = item.get("conteudo_embalagem") or {}
                chave = (cidade, tuple(map(normalizar, termos)), item.get("unidade"),
                         item["produto"], item.get("variante"), item.get("marca"),
                         item.get("tipo_embalagem"), conteudo.get("quantidade"), conteudo.get("unidade"))
                busca = self._buscas.get(chave)
                if busca is None:
                    if agora_mono < self._verificacao_ate:
                        resposta.append({"termo": termo, "status": "erro", "id": None,
                                         "motivo": self._motivo_pausa})
                        continue
                    if len(ativos) + len(novas) >= _LIMITE:
                        resposta.append({"termo": termo, "status": "fila_cheia", "id": None})
                        continue
                    busca = {
                        "id": uuid4().hex, "cidade": cidade, "termo": termo,
                        "status": "pendente", "solicitado_em": agora(), "_expira": 0,
                        "_item": item, "_termos": termos,
                    }
                    self._buscas[chave] = busca
                    novas[busca["id"]] = busca
                if not any(estado["id"] == busca["id"] for estado in resposta):
                    resposta.append(self._publico(busca))
        if novas:
            self._fila.submit(self._processar, cidade, novas)
        return resposta

    def status(self, identificador: str) -> dict | None:
        """Retorna o estado da busca ou None se o ID não existir neste processo."""
        with self._trava:
            return next(
                (self._publico(b) for b in self._buscas.values() if b["id"] == identificador), None,
            )

    def _processar(self, cidade, buscas):
        with self._trava:
            if monotonic() < self._verificacao_ate:
                for busca in buscas.values():
                    busca.update(status="erro", motivo=self._motivo_pausa, finalizado_em=agora(),
                                 _expira=self._verificacao_ate)
                return
            for busca in buscas.values():
                busca.update(status="em_coleta", iniciado_em=agora())
        try:
            resultados = self._tentar_termos(cidade, buscas)
        except (OSError, RuntimeError, ValueError, KeyError, psycopg.Error) as erro:
            _LOG.warning("atualizacao_falhou cidade=%s buscas=%s erro=%s",
                         cidade, list(buscas), type(erro).__name__)
            resultados = {}
        with self._trava:
            for identificador, busca in buscas.items():
                busca.update(resultados.get(identificador, {"status": "falhou"}))
                espera = (_INTERVALO_FALHA if busca["status"] in {"erro", "falhou"} else _RECONSULTA)
                motivo = busca.get("motivo")
                if motivo in {_VERIFICACAO, TIMEOUT_PORTAL_PAUSADO}:
                    expira = self._verificacao_ate
                elif motivo == TIMEOUT_PORTAL:
                    expira = max(monotonic(), self._verificacao_ate)
                else:
                    expira = monotonic() + espera
                busca.update(finalizado_em=agora(), _expira=expira)
                _LOG.info("atualizacao_finalizada %s", self._publico(busca))

    def _atualizar_circuito(self, cidade, consultados):
        with self._trava:
            motivos = [passo.get("motivo") for passo in consultados.values()]
            if _VERIFICACAO in motivos:
                motivo = _VERIFICACAO
            else:
                for passo in consultados.values():
                    if passo.get("motivo") == TIMEOUT_PORTAL:
                        self._timeouts_seguidos += 1
                    elif passo.get("etapa") and passo["status"] not in {"erro", "falhou"}:
                        self._timeouts_seguidos = 0
                if self._timeouts_seguidos < 2 and TIMEOUT_PORTAL_PAUSADO not in motivos:
                    return False
                motivo = TIMEOUT_PORTAL_PAUSADO
            self._verificacao_ate = monotonic() + self._cooldown_verificacao
            self._motivo_pausa = motivo
            self._timeouts_seguidos = 0
        _LOG.info("portal_circuito_aberto cidade=%s motivo=%s pausa_segundos=%s",
                  cidade, motivo, self._cooldown_verificacao)
        return True

    def _tentar_termos(self, cidade, buscas):
        pendentes = dict(buscas)
        tentativas = {identificador: [] for identificador in buscas}
        resultados = {}
        for ordem in range(max(len(busca["_termos"]) for busca in buscas.values())):
            rodada = {identificador: busca["_termos"][ordem]
                      for identificador, busca in pendentes.items()}
            if not rodada:
                break
            consultados = self._executar(cidade, sorted(set(rodada.values())))
            bloqueado = self._atualizar_circuito(cidade, consultados)
            acesso_expirou = any(
                passo.get("motivo") == TIMEOUT_PORTAL and passo.get("etapa") == "abrir_portal"
                for passo in consultados.values()
            )
            lote = self._consultar(cidade) if self._consultar and any(
                resultado["status"] in {"coletado", "encontrado"}
                for resultado in consultados.values()
            ) else None
            for identificador, termo in rodada.items():
                busca = pendentes[identificador]
                atual = consultados.get(termo, {"status": "falhou"})
                compativel = bool(lote and tem_oferta(cidade, busca["_item"], lote))
                historico = tentativas[identificador]
                historico.append({"termo": termo, **atual, "compativel": compativel})
                if (not compativel and not bloqueado and not acesso_expirou
                        and ordem + 1 < len(busca["_termos"])):
                    continue
                if compativel:
                    final = {**atual, "status": "coletado"}
                else:
                    # A última alternativa pode vir vazia; ainda assim é preciso
                    # recarregar os preços encontrados nas rodadas anteriores.
                    falha = next((passo for passo in reversed(historico)
                                  if passo.get("motivo") == _VERIFICACAO), None)
                    if not falha:
                        falha = next((passo for passo in reversed(historico)
                                      if passo["status"] in {"erro", "falhou"}), None)
                    coletado = next((passo for passo in reversed(historico)
                                     if passo["status"] in {"coletado", "encontrado"}), None)
                    final = falha or coletado or atual
                    if coletado:
                        final = {**final, "houve_observacoes": True}
                resultados[identificador] = {
                    **{campo: valor for campo, valor in final.items() if campo != "termo"},
                    "tentativas": historico,
                }
                del pendentes[identificador]
        return resultados

    @staticmethod
    def _publico(busca):
        return {campo: valor for campo, valor in busca.items() if not campo.startswith("_")}
