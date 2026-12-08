"""Abre uma sessão local para demonstrar o chat com preços simulados."""

import argparse
import json
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from segunda_parada.api import criar_api
from segunda_parada.coletor import normalizar
from segunda_parada.precos import lote_simulado
from segunda_parada.sessao import Alteracao, Cesta, interpretar_deslocamento_explicito

_RAIZ = Path(__file__).resolve().parents[1]
_INDEX = _RAIZ / "frontend" / "dist" / "index.html"
_CENARIO = Path(__file__).with_name("cesta_itabuna.json")
_PEDIDO = (
    "Quero 2 L de leite, 1 kg de feijão, 500 g de macarrão e "
    "1 kg de filé de peito de frango congelado em Itabuna."
)


def _interpretar_roteiro(entrada: str, _cesta: Cesta) -> Alteracao:
    texto = normalizar(" ".join(entrada.split())).rstrip(".!?")
    if texto == normalizar(_PEDIDO).rstrip("."):
        dados = json.loads(_CENARIO.read_text(encoding="utf-8"))
        itens = [{**item, "quantidade": str(item["quantidade"])} for item in dados["itens"]]
        return Alteracao(
            acao="atualizar", cidade=dados["cidade"], itens=itens, limite_filiais=2,
            limpar=True, limpar_taxa=True, limpar_orcamento=True,
        )
    if (centavos := interpretar_deslocamento_explicito(entrada)) is not None:
        return Alteracao(acao="atualizar", taxa_centavos=centavos)
    return Alteracao(
        acao="conversar",
        mensagem="O modo offline segue um roteiro local. Cole a lista inicial ou escreva "
                 "«Considere [valor da moeda] de deslocamento».",
    )


def _criar_demo(offline: bool) -> FastAPI:
    modo = "Roteiro local, sem Gemini" if offline else "Interpretação pelo Gemini"
    aviso = (
        '<aside aria-label="Modo de demonstração" style="padding:8px 16px;'
        'background:#142547;color:white;text-align:center;font:600 14px system-ui">'
        f"Demonstração: preços fictícios. {modo}.</aside>"
    )
    demo = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @demo.get("/", response_class=HTMLResponse)
    def abrir_demo() -> str:
        """Devolve a interface do projeto com o modo de demonstração visível."""
        pagina = _INDEX.read_text(encoding="utf-8")
        return pagina.replace('<div id="root">', f'{aviso}<div id="root">', 1)

    app = criar_api(
        consultar=lote_simulado, interpretar=_interpretar_roteiro if offline else None,
    )
    demo.mount("/", app)
    return demo


def main() -> None:
    """Inicia a demonstração em localhost ou encerra se o front-end não foi compilado.

    A opção --offline ativa o intérprete restrito ao roteiro. --port troca a
    porta padrão 8001. Nos dois modos os preços vêm somente da base simulada.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Usa o roteiro sem chamar Gemini.")
    parser.add_argument("--port", type=int, default=8001, help="Porta local (padrão: 8001).")
    args = parser.parse_args()
    if not _INDEX.is_file():
        parser.error("Compile o front-end antes: npm run --prefix frontend build")
    uvicorn.run(_criar_demo(args.offline), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
