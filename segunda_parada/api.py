"""Expõe o fluxo de cesta do Python à interface web, sem credenciais no cliente."""

import asyncio
import json
import logging
import os
from functools import partial
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from segunda_parada.atualizacao import Atualizacoes
from segunda_parada.coletor import agora
from segunda_parada.llm import MODELO_PADRAO, Gemini
from segunda_parada.precos import fonte_configurada, lote_neon, lote_simulado
from segunda_parada.sessao import Cesta, criar_grafo

_LOG = logging.getLogger("uvicorn.error")
_FRONTEND = Path(__file__).resolve().parents[1] / "frontend" / "dist"


class Turno(BaseModel):
    """Recebe o estado local do navegador e uma mensagem de texto."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    cesta: Cesta
    mensagem: Annotated[str, Field(min_length=1, max_length=2000)]


def criar_api(consultar=None, interpretar=None, atualizacoes=None, *, historico=None) -> FastAPI:
    """Cria as rotas de chat e comparação com as dependências do servidor.

    Os argumentos opcionais injetam fonte, intérprete, fila e leitura histórica.
    Sem argumentos, carrega a configuração local sem sobrescrever o ambiente
    e habilita coleta somente em modo Neon com ATUALIZAR_PRECOS=1. Os turnos
    que pedem simulação usam o mesmo intérprete, mas não disparam coleta.
    """
    load_dotenv(Path.cwd() / ".env", interpolate=False)
    fonte = consultar if consultar is not None else fonte_configurada()
    if fonte is lote_neon and historico is None:
        dias = int(os.environ.get("PRECO_HISTORICO_DIAS", "30"))
        if dias < 1:
            raise ValueError("PRECO_HISTORICO_DIAS precisa ser positivo.")
        historico = partial(lote_neon, dias_historico=dias)
    if fonte is lote_neon and os.environ.get("ATUALIZAR_PRECOS") == "1":
        fonte = partial(lote_neon, incluir_atualizacoes=True)
        atualizacoes = atualizacoes or Atualizacoes(consultar=fonte)
    modelo = os.environ.get("GEMINI_MODEL", "").strip() or MODELO_PADRAO

    def interpretar_turno(entrada, cesta):
        if interpretar is not None:
            return interpretar(entrada, cesta)
        llm = Gemini(os.environ.get("GEMINI_API_KEY", ""), modelo)
        return llm.interpretar_cesta(entrada, cesta)

    grafo = criar_grafo(interpretar_turno, fonte, historico)
    grafo_demo = criar_grafo(interpretar_turno, lote_simulado)
    api = FastAPI(title="A Segunda Parada")

    @api.exception_handler(ValueError)
    async def erro_validacao(_requisicao, erro):
        _LOG.warning("cesta_validacao_rejeitada tipo=%s", type(erro).__name__)
        return JSONResponse(status_code=422, content={"detail": "Alteração de cesta inválida."})

    def executar(cesta, mensagem, atualizar=True, simulado=False, usar_historico=False):
        identificador = uuid4().hex
        fonte_turno = lote_simulado if simulado else fonte
        historico_permitido = not simulado and (usar_historico or not atualizar or atualizacoes is None)
        evento = {"id": identificador, "horario": agora(), "entrada": mensagem,
                  "antes": cesta.model_dump(), "usar_historico": historico_permitido,
                  "modelo": modelo if mensagem and interpretar is None else None,
                  "fonte": getattr(fonte_turno, "__name__", type(fonte_turno).__name__)}
        try:
            fluxo = grafo_demo if simulado else grafo
            turno = fluxo.invoke({
                "cesta": cesta, "entrada": mensagem, "usar_historico": historico_permitido,
            })
        except (RuntimeError, ValueError, OSError) as erro:
            evento.update(erro=type(erro).__name__)
            _LOG.warning("cesta_turno %s", json.dumps(evento, ensure_ascii=False))
            if isinstance(erro, ValueError):
                raise
            raise HTTPException(503, "Não foi possível consultar o serviço agora.") from None

        resposta = {"id": identificador, "cesta": turno["cesta"].model_dump(),
                    "cesta_alterada": turno["cesta"] != cesta,
                    "pendencia": turno["pendencia"], "resposta": turno["resposta"],
                    "resultado": turno.get("resultado")}
        interpretacao = turno.get("alteracao")
        resultado = resposta["resultado"]
        if resultado is not None and atualizacoes is not None and atualizar and not simulado:
            resposta["atualizacoes"] = atualizacoes.solicitar(
                turno["cesta"].cidade, resultado["sem_oferta"],
            )
        evento.update(resposta, alteracao=interpretacao.model_dump() if interpretacao else None,
                      ajustes=turno.get("ajustes", []))
        _LOG.info("cesta_turno %s", json.dumps(evento, ensure_ascii=False))
        return resposta

    @api.post("/api/chat")
    async def chat(turno: Turno, simulado: bool = False) -> dict:
        """Interpreta a mensagem e compara com a fonte configurada ou com a simulação."""
        return await asyncio.to_thread(executar, turno.cesta, turno.mensagem, simulado=simulado)

    @api.post("/api/comparar")
    async def comparar(cesta: Cesta, atualizar: bool = True, simulado: bool = False,
                       usar_historico: bool = False) -> dict:
        """Compara sem Gemini; a etapa histórica não agenda outra coleta."""
        return await asyncio.to_thread(
            executar, cesta, None, atualizar and not usar_historico, simulado, usar_historico,
        )

    @api.get("/api/atualizacoes")
    async def andamento(ids: Annotated[str, Query(max_length=700)]) -> list[dict]:
        """Lê os estados que serão usados pelo navegador para acompanhar as buscas."""
        if atualizacoes is None:
            return []
        return [busca for i in ids.split(",") if (busca := atualizacoes.status(i))]

    if (_FRONTEND / "index.html").is_file():
        api.mount("/", StaticFiles(directory=_FRONTEND, html=True), name="frontend")
    return api


app = criar_api()
