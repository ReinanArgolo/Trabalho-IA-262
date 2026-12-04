"""Integra o chatbot a um modelo Ollama com saída estruturada."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_CAMPOS_ITEM = (
    "produto", "variante", "embalagem", "marca", "gtin", "recurso",
)
_ACOES = ("pedir", "listar", "conversar")
_RECURSOS = ("", "granel", "outra fonte", "paginação", "outro recurso")
_CIDADES = ("", "Ilhéus", "Itabuna", "fora_do_escopo")
_ESQUEMA = {
    "type": "object",
    "properties": {
        "acao": {"type": "string", "enum": list(_ACOES),
                 "description": "Intenção da última mensagem, não das mensagens anteriores."},
        "cidade": {"type": "string", "enum": list(_CIDADES)},
        "resposta": {"type": "string"},
        "itens": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    **{campo: {"type": "string"} for campo in _CAMPOS_ITEM},
                    "recurso": {"type": "string", "enum": list(_RECURSOS)},
                    "mesma_marca": {"type": "boolean"},
                },
                "required": [*_CAMPOS_ITEM, "mesma_marca"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["acao", "cidade", "resposta", "itens"],
    "additionalProperties": False,
}
_INSTRUCOES = """
Você classifica somente a última mensagem do usuário da Segunda Parada. Use o
histórico apenas para resolver referências da última mensagem. Retorne JSON.
- acao "pedir": o usuário quer saber, buscar ou atualizar preços de produtos,
  adicionar um produto ou sugerir uma capacidade ligada a um item. Inclua um item
  por produto pedido. Use "listar" se quiser saber o estado dos pedidos.
- acao "conversar": saudações, definições de cidade sem produto, esclarecimentos
  sem item identificável, alterações só de orçamento/deslocamento ou outros
  assuntos. Escreva uma resposta breve em português no campo resposta.
- cidade é Ilhéus ou Itabuna. Use "fora_do_escopo" para outro município e ""
  se não houve cidade informada nem no histórico. Se pedirem busca em duas
  cidades no mesmo turno, pergunte por qual começar e não escolha uma sozinho.
- Use o nome de referência na lista do piloto se for o mesmo produto. Separe
  variante, marca e embalagem. Não adivinhe restrições; deixe campos ausentes
  como "". Quantidade pedida da compra não é tamanho da embalagem: 2 kg de arroz
  não significa embalagem de 2 kg. Não trate o nome de um produto como marca.
- Se o usuário pedir a mesma marca, marque mesma_marca=true e deixe marca em
  branco, salvo se ele informar a marca agora. O sistema resolve isso pela sessão.
- Use recurso="granel", "outra fonte", "paginação" ou "outro recurso" somente
  para uma capacidade ainda não suportada. Se não houver, recurso="".
  Um novo produto embalado não é um recurso novo.
- Não invente preços, não afirme que houve coleta e não diga que calculou uma
  cesta. Você não tem acesso ao portal ou ao banco nem executa comandos.

Exemplos de classificação (preencha campos não usados com "" ou false):
- "Em Itabuna quero arroz branco tipo 1 e café tradicional de 500 g da marca
  Pilão" → pedir. Primeiro item: produto=arroz, variante=branco tipo 1, marca="".
  Segundo: produto=café, variante=tradicional, embalagem=500 g, marca=Pilão.
  Mesma_marca=false em ambos. Resposta vazia para pedir.
- Depois disso, "Pode procurar o café da mesma marca?" → pedir, cidade=Itabuna,
  apenas produto=café, mesma_marca=true, marca=""; preserve variante e embalagem.
- "Me mostra os pedidos que já fiz" → listar, itens=[], resposta="". Não refaça
  pedidos do histórico, mesmo que ele contenha produtos e preços solicitados.
- "Agora só posso gastar R$ 60" → conversar, itens=[]. Não solicite novos dados.
- Depois de uma busca por leite, "Quero adicionar biscoito à lista" → pedir,
  itens contém SOMENTE produto=biscoito, recurso="". Não repita leite.
- "Queria pesquisar banana vendida a granel em Ilhéus" → pedir, cidade=Ilhéus,
  itens contém SOMENTE produto=banana, recurso="granel".
""".strip()


class _RespostaInvalida(ValueError):
    """Sinaliza que o conteúdo do modelo não segue o contrato."""


def _validar(dados: object) -> dict:
    if not isinstance(dados, dict):
        raise _RespostaInvalida("A interpretação do LLM não é um objeto.")
    if dados.get("acao") not in _ACOES:
        raise ValueError("O LLM retornou uma ação desconhecida.")
    if not all(isinstance(dados.get(campo), str) for campo in ("cidade", "resposta")):
        raise ValueError("A interpretação não contém cidade e resposta válidas.")
    if dados["cidade"] not in _CIDADES:
        raise ValueError("A interpretação retornou uma cidade fora do contrato.")
    itens = dados.get("itens")
    if not isinstance(itens, list):
        raise _RespostaInvalida("O LLM não retornou a lista de itens.")
    if dados["acao"] == "pedir" and not itens:
        raise ValueError("O LLM sugeriu um pedido sem identificar o produto.")
    for item in itens:
        if not isinstance(item, dict) or item.keys() != {*_CAMPOS_ITEM, "mesma_marca"}:
            raise ValueError("O LLM retornou um item com campos inesperados.")
        if not all(isinstance(item[campo], str) for campo in _CAMPOS_ITEM):
            raise ValueError("O LLM retornou uma restrição de produto inválida.")
        if item["recurso"] not in _RECURSOS:
            raise ValueError("O LLM retornou um recurso fora do contrato.")
        if not isinstance(item["mesma_marca"], bool):
            raise _RespostaInvalida("O LLM retornou uma preferência de marca inválida.")
    return dados


class Ollama:
    """Envia o contexto ao Ollama e aceita somente ações do contrato."""

    def __init__(self, url: str, modelo: str) -> None:
        """Configura o endpoint do modelo.

        Args:
            url: URL base do servidor Ollama, sem o caminho da API.
            modelo: Nome de um modelo disponível nesse servidor.
        """
        self._endpoint = url.rstrip("/") + "/api/chat"
        self._modelo = modelo

    def interpretar(self, historico: list[dict], produtos: list[str]) -> dict:
        """Extrai a intenção e os itens da conversa sem executar a ação.

        Args:
            historico: Mensagens recentes no formato de papéis do Ollama.
            produtos: Nomes de referência do piloto.

        Returns:
            Interpretação validada, com ação, cidade, itens e resposta.

        Raises:
            RuntimeError: Se o servidor Ollama não responder ou rejeitar a
                chamada.
            ValueError: Se a saída não respeitar o contrato de interpretação.
        """
        contexto = f"{_INSTRUCOES}\nProdutos do piloto: {', '.join(produtos)}."
        mensagens = [{"role": "system", "content": contexto}, *historico]
        corpo = {
            "model": self._modelo, "messages": mensagens, "format": _ESQUEMA,
            "stream": False, "options": {"temperature": 0},
        }
        requisicao = Request(
            self._endpoint, data=json.dumps(corpo).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urlopen(requisicao, timeout=90) as resposta:
                retorno = json.load(resposta)
        except HTTPError as erro:
            raise RuntimeError(f"Ollama retornou HTTP {erro.code}. Confira o modelo.") from erro
        except (URLError, TimeoutError) as erro:
            raise RuntimeError("Ollama indisponível ou tempo de resposta excedido.") from erro
        try:
            interpretacao = json.loads(retorno["message"]["content"])
        except (KeyError, TypeError, json.JSONDecodeError) as erro:
            raise ValueError("O Ollama não retornou uma interpretação estruturada.") from erro
        return _validar(interpretacao)
