"""Integra o chatbot à API Gemini com saída estruturada."""

import json
import logging
import re
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

MODELO_PADRAO = "gemini-3.1-flash-lite"
_LOG = logging.getLogger(__name__)
_PRODUTOS_PILOTO = tuple(
    json.loads(Path(__file__).with_name("produtos_piloto.json").read_text(encoding="utf-8"))
)
_API_GEMINI = "https://generativelanguage.googleapis.com/v1beta/models"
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

_INSTRUCOES_CESTA = """
Interprete somente a mensagem atual como uma alteração na cesta fornecida.
A cesta é contexto, não repita seus produtos ao mudar apenas cidade, orçamento,
limite de lojas ou taxa da segunda parada. Omitir um campo preserva seu valor.
Use atualizar para mudanças, comparar para solicitar cálculo e conversar quando
não tiver pedido de cesta. Não invente preços, marcas, cidades ou quantidades.
Pedidos para rever o total ou descobrir onde comprar a cesta atual usam comparar,
sem repetir a lista. Para saudação ou dúvida sobre funcionamento, use conversar.
Inclua todos os produtos mencionados, inclusive o último depois de "e". Para
cada produto, preencha quantidade e unidade quando informadas no texto. Isso
vale também quando o produto tem um nome composto ou uma variante. Antes de
responder, confira cada par de quantidade e unidade contra a lista original.
Use o nome de referência da lista do piloto quando for o mesmo produto, separando
variante em campo próprio sem inventar subtipos não mencionados.
Corrija erros de grafia evidentes pelo contexto para identificar o produto,
sem trocar o que a pessoa quer comprar. Para cada produto novo, proponha
até dois termos em termos_busca, do mais específico ao mais curto. Não inclua
a quantidade comprada nos termos. Preserve variante, marca exigida e GTIN;
para GTIN não proponha buscas por texto. Em edições só de quantidade, não
repita os termos.
Exemplos:
- "6 pacotes de biscoito creamcraker": produto "biscoito", variante
  "cream cracker", quantidade "6", unidade "pct", sem marca, termos_busca
  ["biscoito cream cracker", "cream cracker"].
- "um detergente neutro": produto "detergente", variante "neutro",
  termos_busca ["detergente neutro"]. Não procure somente "detergente".
- "quero comprar café e pão": atualizar, itens [{produto:"café"}, {produto:"pão"}].
- "Em Ilhéus": atualizar, cidade "Ilhéus", sem itens.
- "500 g de café e 6 unidades de pão": atualizar ambos com quantidade como texto
  ("500" e "6") e unidade "g" e "un". Use "L" ou "mL" para volumes.
- "2 kg de arroz" é quantidade a comprar, não tamanho de pacote.
- "2 pacotes de macarrão" é quantidade "2", unidade "pct", sem deduzir peso.
  Use "pct" para contagens de pacotes ou embalagens, "un" para itens avulsos.
- "1 lata de Nescau em pó": produto "achocolatado", variante "em pó", marca
  "Nescau", quantidade "1", unidade "pct", tipo_embalagem "lata".
- Use tipo_embalagem para o formato exigido, como lata, sachê ou garrafa.
  Não inclua o formato nos nomes, variantes ou termos de busca. Não deduza
  o formato nem a gramatura se a pessoa não informou.
- "2 garrafas de suco de 500 mL": quantidade "2", unidade "pct",
  tipo_embalagem "garrafa" e conteudo_embalagem com quantidade "500" e
  unidade "mL". Se aceitar qualquer embalagem, use limpar_embalagem=true.
  Para trocar um formato anterior (por exemplo, "sachê em vez de lata"),
  use limpar_embalagem=true junto com o novo tipo e só informe medidas
  novamente se a pessoa pedir para mantê-las ou alterá-las.
- "um molho de tomate" ou "um sachê de molho de tomate" é uma embalagem:
  quantidade "1", unidade "pct". Não troque molho por extrato de tomate.
- "800 g de filé de peito de frango congelado": produto "peito de frango",
  variante "filé congelado", quantidade "800", unidade "g". Preserve a variante
  explícita, não simplifique para "congelado".
- "quero manter a marca do café": regra_marca obrigatoria, não invente marca;
  se uma marca anterior já estiver na cesta, deixe o campo marca de fora.
- "prefiro Pilão no café, mas pode trocar": marca "Pilão", regra_marca preferida.
- "qualquer marca de café": regra_marca livre; não inclua marca.
- "tira o pão": atualizar, item pão com remover=true.
- "agora só posso ir a um mercado": limite_filiais=1, sem itens.
- "considere R$ 7 de deslocamento": taxa_centavos=700, sem itens.
- "tenho até R$ 25 e o deslocamento custa R$ 0": orcamento_centavos=2500 e
  taxa_centavos=0. Preserve os dois valores também quando acompanharem produtos.
- "não sei o deslocamento" ou "tira a taxa": limpar_taxa=true, sem taxa_centavos
(use taxa_centavos=0 somente quando a pessoa disser R$ 0 ou deslocamento grátis).
- "esquece o orçamento" ou "sem limite de orçamento": limpar_orcamento=true, sem
  orcamento_centavos.
Se a pessoa ainda não informou cidade, não escolha. Se ela mencionar uma cidade
fora do escopo ou solicitar as duas de uma vez, use fora_do_escopo ou duas_cidades.
Extraia o destino da compra mesmo junto da lista: "Quero 500 g de café em
itabuna" é cidade "Itabuna"; "na cidade de ilheus" é "Ilhéus". Se a pessoa
disser "moro em Itabuna, mas quero comprar em Ilhéus", o destino é Ilhéus.
Não confunda cidade de residência, origem do produto ou cidade negada com
destino da compra. Não infira localização de "aqui" sem uma cidade na cesta.
Quando usar acao="conversar", escreva uma resposta breve em português no campo
mensagem sem inventar preços, totais, estoque ou buscas; para atualizar ou
comparar, deixe mensagem de fora.
Nunca calcule totais ou diga que consultou dados: essa é uma tarefa do Python.
""".strip()


class _RespostaInvalida(ValueError):
    """Sinaliza que o conteúdo do modelo não segue o contrato."""


class _TempoGemini(RuntimeError):
    """Sinaliza tempo excedido sem expor dados da chamada."""


def _esquema_gemini(valor):
    # O Gemini rejeita a combinação de limites aninhados; o Pydantic aplica
    # todos eles após a resposta. Mantenha a estrutura e os tipos na geração.
    palavra_chave_local = {
        "title", "default", "minLength", "maxLength", "pattern",
        "minItems", "maxItems", "minimum", "maximum",
    }
    if isinstance(valor, dict):
        return {chave: _esquema_gemini(item) for chave, item in valor.items()
                if chave not in palavra_chave_local}
    if isinstance(valor, list):
        return [_esquema_gemini(item) for item in valor]
    return valor


def _validar(dados: object) -> dict:
    if not isinstance(dados, dict):
        raise _RespostaInvalida("A interpretação do LLM não é um objeto.")
    if dados.keys() != {"acao", "cidade", "resposta", "itens"}:
        raise _RespostaInvalida("A interpretação do LLM contém campos inesperados ou ausentes.")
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


class Gemini:
    """Envia o contexto ao Gemini e aceita somente ações do contrato."""

    def __init__(self, chave_api: str, modelo: str = MODELO_PADRAO) -> None:
        """Configura a autenticação e o modelo na API oficial do Google.

        Args:
            chave_api: Chave da API Gemini emitida no Google AI Studio.
            modelo: Identificador do modelo, sem o prefixo `models/`.

        Raises:
            ValueError: Se a chave estiver ausente ou o identificador for inválido.
        """
        if not chave_api.strip():
            raise ValueError("Configure GEMINI_API_KEY no ambiente ou no .env da raiz.")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", modelo):
            raise ValueError("Informe um identificador de modelo Gemini válido.")
        self._chave_api = chave_api.strip()
        self._endpoint = f"{_API_GEMINI}/{modelo}:generateContent"

    def interpretar(self, historico: list[dict], produtos: list[str]) -> dict:
        """Extrai a intenção e os itens da conversa sem executar a ação.

        Args:
            historico: Mensagens recentes com papel `user` ou `assistant` e texto.
            produtos: Nomes de referência do piloto.

        Returns:
            Interpretação validada, com ação, cidade, itens e resposta.

        Raises:
            RuntimeError: Se a API Gemini não responder ou rejeitar a chamada.
            ValueError: Se a saída não respeitar o contrato de interpretação.
        """
        contexto = f"{_INSTRUCOES}\nProdutos do piloto: {', '.join(produtos)}."
        return _validar(self._gerar(contexto, historico, _ESQUEMA))

    def interpretar_cesta(self, entrada: str, cesta):
        """Extrai somente alterações da mensagem atual em uma chamada lógica ao Gemini.

        Retorna uma Alteracao validada; repete uma indisponibilidade transitória
        e propaga erros persistentes de transporte ou contrato.
        """
        from segunda_parada.sessao import Alteracao

        produtos = ", ".join(_PRODUTOS_PILOTO)
        contexto = (
            f"{_INSTRUCOES_CESTA}\n"
            f"Produtos de referência do piloto: {produtos}.\n"
            f"Cesta atual: {cesta.model_dump_json()}"
        )
        esquema = _esquema_gemini(Alteracao.model_json_schema())
        dados = self._gerar(contexto, [{"role": "user", "content": entrada}], esquema)
        try:
            return Alteracao.model_validate(dados)
        except ValueError:
            raise ValueError("O Gemini retornou uma alteração de cesta inválida.") from None

    def _gerar(self, contexto, historico, esquema):
        corpo = {
            "systemInstruction": {"parts": [{"text": contexto}]},
            "contents": [
                {
                    "role": "model" if mensagem["role"] == "assistant" else mensagem["role"],
                    "parts": [{"text": mensagem["content"]}],
                }
                for mensagem in historico
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": esquema,
            },
        }
        requisicao = Request(
            self._endpoint, data=json.dumps(corpo).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        # A credencial não deve ser encaminhada caso haja redirecionamento HTTP.
        requisicao.add_unredirected_header("x-goog-api-key", self._chave_api)
        retorno = self._enviar(requisicao)
        try:
            partes = retorno["candidates"][0]["content"]["parts"]
            conteudo = "".join(
                parte["text"] for parte in partes if "text" in parte and not parte.get("thought")
            )
            return json.loads(conteudo)
        except (IndexError, KeyError, TypeError, AttributeError, json.JSONDecodeError):
            raise ValueError("O Gemini não retornou uma interpretação estruturada.") from None

    def _enviar(self, requisicao):
        for tentativa in range(2):
            try:
                return self._ler_resposta(requisicao)
            except _TempoGemini:
                if tentativa == 1:
                    raise
                _LOG.warning("gemini_tempo_excedido nova_tentativa=1")
                sleep(0.75)
            except HTTPError as erro:
                erro.close()
                _LOG.warning("gemini_http=%d tentativa=%d", erro.code, tentativa + 1)
                if tentativa == 0 and erro.code in (502, 503, 504):
                    sleep(0.75)
                    continue
                motivos = {
                    400: "Confira a chave, o modelo e a configuração da requisição.",
                    401: "Confira se a chave está ativa.",
                    403: "Confira se a chave tem acesso à API Gemini.",
                    404: "Confira se o modelo está disponível.",
                    429: "Confira a cota do projeto e tente novamente mais tarde.",
                }
                motivo = motivos.get(erro.code, "Tente novamente mais tarde.")
                raise RuntimeError(f"Gemini retornou HTTP {erro.code}. {motivo}") from None

    def _ler_resposta(self, requisicao):
        try:
            with urlopen(requisicao, timeout=25) as resposta:
                return json.load(resposta)
        except HTTPError:
            raise
        except TimeoutError:
            raise _TempoGemini("Tempo de resposta do Gemini excedido.") from None
        except URLError as erro:
            if isinstance(erro.reason, TimeoutError):
                raise _TempoGemini("Tempo de resposta do Gemini excedido.") from None
            raise RuntimeError("Gemini indisponível.") from erro
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ValueError("A API Gemini retornou um corpo inválido.") from None
