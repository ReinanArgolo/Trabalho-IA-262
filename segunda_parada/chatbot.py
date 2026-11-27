"""Conduz a conversa em linguagem natural e encaminha ações às regras do projeto."""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from uuid import uuid4

from segunda_parada.coletor import agora
from segunda_parada.llm import Ollama
from segunda_parada.pedidos import Pedido, PedidosColeta

_MENSAGENS = {
    "coleta": "Pedido de busca registrado para {produto} em {cidade}. A coleta não foi disparada.",
    "novo_produto": "Novo produto para revisão: {produto}. Não há preço confirmado.",
    "implementacao": "Sugestão de implementação: {recurso}. Não há busca automática.",
}


def _descrever_pedido(decisao):
    if decisao["acao"] == "esclarecer":
        return decisao["motivo"].capitalize() + "."
    if decisao["acao"] == "reutilizar":
        return f'Já há um pedido em andamento para {decisao["produto"]}: {decisao["id"]}.'
    return _MENSAGENS[decisao["tipo"]].format(
        produto=decisao["produto"], cidade=decisao["cidade"], recurso=decisao["motivo"],
    ) + f' ID: {decisao["id"]}.'


def _decidir_item(cidade, item, mensagens_usuario, pedidos):
    gtin = item["gtin"].strip()
    if not gtin or re.search(rf"(?<!\w){re.escape(gtin)}(?!\w)", mensagens_usuario):
        return pedidos.decidir(Pedido(cidade=cidade, **item))

    # Identificadores exatos só podem vir do usuário, nunca ser inventados pelo LLM.
    decisao = pedidos.decidir(Pedido(cidade=cidade, **{**item, "gtin": ""}))
    return {**decisao, "ajustes": ["gtin_nao_informado_pelo_usuario"]}


def _responder(interpretacao, pedidos, mensagens_usuario=""):
    acao = interpretacao["acao"]
    if acao == "pedir":
        decisoes = [
            _decidir_item(interpretacao["cidade"], item, mensagens_usuario, pedidos)
            for item in interpretacao["itens"]
        ]
        return "\n".join(_descrever_pedido(decisao) for decisao in decisoes), decisoes
    if acao == "listar":
        solicitacoes = pedidos.listar()
        linhas = [
            f'{item["id"]}: {item["produto"]} — {item["tipo"]} ({item["status"]})'
            for item in solicitacoes
        ]
        return "\n".join(linhas) or "Ainda não há solicitações nesta sessão.", []
    return interpretacao["resposta"].strip() or "Como posso ajudar com sua compra?", []


def _conversar(llm, pedidos, arquivo):
    historico = []
    produtos = pedidos.produtos()
    while True:
        try:
            entrada = input("Você: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if entrada.casefold() == "sair":
            return
        if not entrada:
            continue
        evento = {"registrado_em": agora(), "entrada": entrada}
        mensagem = {"role": "user", "content": entrada}
        try:
            contexto = [*historico[-12:], mensagem]
            interpretacao = llm.interpretar(contexto, produtos)
            mensagens_usuario = "\n".join(
                turno["content"] for turno in contexto if turno["role"] == "user"
            )
            resposta, decisoes = _responder(interpretacao, pedidos, mensagens_usuario)
            evento.update(interpretacao=interpretacao, decisoes=decisoes)
            historico.extend((mensagem, {"role": "assistant", "content": resposta}))
        except (RuntimeError, ValueError) as erro:
            resposta = str(erro)
            evento["erro"] = resposta
        evento["resposta"] = resposta
        arquivo.write(json.dumps(evento, ensure_ascii=False) + "\n")
        arquivo.flush()
        print(f"Chatbot: {resposta}")


def main() -> int:
    """Inicia a conversa com o LLM e registra interpretações e decisões.

    Returns:
        Zero após encerrar a conversa ou um se a sessão não puder ser gravada.

    Raises:
        SystemExit: Se argparse exibir ajuda ou rejeitar as opções.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--saida", type=Path, default=Path("output/chatbot"))
    parser.add_argument("--modelo", default=os.environ.get("OLLAMA_MODEL", "llama3"))
    parser.add_argument("--ollama-url", default=os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"))
    args = parser.parse_args()
    url = args.ollama_url
    if "://" not in url:
        url = "http://" + url
    try:
        pedidos = PedidosColeta()
        args.saida.mkdir(parents=True, exist_ok=True)
        caminho = args.saida / f"sessao-{uuid4().hex}.jsonl"
        with caminho.open("x", encoding="utf-8") as arquivo:
            arquivo.write(json.dumps({
                "modo": "llm_ollama", "modelo": args.modelo, "versao_regras": 2,
                "iniciado_em": agora(),
            }) + "\n")
            print(f"Chatbot com {args.modelo}. Digite sua mensagem ou 'sair'. Registro: {caminho}")
            _conversar(Ollama(url, args.modelo), pedidos, arquivo)
    except (OSError, json.JSONDecodeError) as erro:
        print(f"Falha ao iniciar ou registrar a conversa: {erro}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
