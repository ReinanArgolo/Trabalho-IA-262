"""Decide quando pedir dados e mantém solicitações do protótipo em memória."""

import json
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from uuid import uuid4

from segunda_parada.coletor import CIDADES, agora, normalizar


class Cobertura(str, Enum):
    """Indica o estado dos dados revisados para o item e as restrições solicitadas."""

    AUSENTE = "sem_dados"
    PARCIAL = "cobertura_parcial"
    ANTIGA = "atualizacao"
    RECENTE = "recente"


@dataclass(frozen=True)
class Pedido:
    """Descreve um pedido normalizado pelo canal de conversa.

    Args:
        cidade: Município em que a pessoa quer pesquisar.
        produto: Nome do item solicitado.
        variante: Variante exigida, se houver.
        embalagem: Tamanho exigido da embalagem, não a quantidade da compra.
        marca: Marca exigida, se informada nesta mensagem.
        gtin: Identificador exato da embalagem, se disponível.
        mesma_marca: Se verdadeiro, recupere a última marca do item na sessão.
        recurso: Capacidade já identificada como não suportada, se houver.
    """

    cidade: str
    produto: str
    variante: str = ""
    embalagem: str = ""
    marca: str = ""
    gtin: str = ""
    mesma_marca: bool = False
    recurso: str = ""


_ATIVOS = {"pendente", "em_coleta", "aguardando_revisao"}
_RESULTADOS_SIMULADOS = {
    "em_coleta", "aguardando_revisao", "sem_resultados", "falhou",
}


def _texto(valor: str) -> str:
    return " ".join(normalizar(valor).split())


class PedidosColeta:
    """Aplica as regras de solicitação e deduplica pedidos dentro da sessão."""

    def __init__(self) -> None:
        """Carrega os produtos de referência e inicia uma sessão sem solicitações.

        Raises:
            OSError: Se o arquivo da lista inicial não puder ser lido.
            ValueError: Se o conteúdo da lista não for um JSON válido.
        """
        caminho = Path(__file__).with_name("produtos_piloto.json")
        produtos = json.loads(caminho.read_text(encoding="utf-8"))
        self._catalogo = {_texto(nome): (nome, *dados) for nome, dados in produtos.items()}
        self._municipios = {_texto(nome): (nome, codigo) for nome, codigo in CIDADES.items()}
        self._solicitacoes = {}
        self._chaves = {}
        self._preferencias = {}

    def decidir(self, pedido: Pedido, cobertura: Cobertura = Cobertura.AUSENTE) -> dict:
        """Distingue esclarecimento, uso de dados existentes e nova solicitação.

        Args:
            pedido: Item, cidade e restrições extraídos da conversa.
            cobertura: Situação dos dados revisados para esse recorte. Por
                padrão, o protótipo não assume que já existem preços.

        Returns:
            Decisão com motivo e, se necessário, uma solicitação identificável.
        """
        municipio = self._municipios.get(_texto(pedido.cidade))
        if municipio is None:
            return {"acao": "esclarecer", "motivo": "informe Ilhéus ou Itabuna"}
        if not _texto(pedido.produto):
            return {"acao": "esclarecer", "motivo": "informe o produto"}

        cidade, codigo_ibge = municipio
        produto = _texto(pedido.produto)
        marca = pedido.marca.strip()
        gtin = pedido.gtin.strip()
        chave_preferencia = (codigo_ibge, produto)
        marca_anterior, variante_anterior, embalagem_anterior = ("", "", "")
        if pedido.mesma_marca:
            marca_anterior, variante_anterior, embalagem_anterior = self._preferencias.get(
                chave_preferencia, ("", "", ""),
            )
            marca = marca or marca_anterior
            if not marca:
                return {"acao": "esclarecer", "motivo": "informe a marca que deseja manter"}
        if gtin and (not re.fullmatch(r"[0-9]{8}|[0-9]{12,14}", gtin) or not gtin.strip("0")):
            return {"acao": "esclarecer", "motivo": "informe um GTIN válido"}
        referencia = self._catalogo.get(produto)
        nome, variante_base, embalagem_base = referencia or (pedido.produto.strip(), "", "")
        variante = pedido.variante.strip() or variante_anterior or variante_base
        embalagem = pedido.embalagem.strip() or embalagem_anterior or embalagem_base
        if marca:
            self._preferencias[chave_preferencia] = (marca, variante, embalagem)
        restricoes = {
            "cidade": cidade, "municipio_ibge": codigo_ibge, "produto": nome,
            "variante": variante, "embalagem": embalagem, "marca": marca, "gtin": gtin,
        }
        if pedido.recurso.strip():
            return self._registrar("implementacao", pedido.recurso.strip(), restricoes)
        if referencia is None:
            return self._registrar("novo_produto", "fora_da_lista", restricoes)
        if cobertura is Cobertura.RECENTE:
            return {"acao": "usar_dados", "motivo": cobertura.value, **restricoes}

        termo = gtin or " ".join(campo for campo in (nome, variante, embalagem, marca) if campo)
        return self._registrar("coleta", cobertura.value, restricoes, termo)

    def _registrar(self, tipo, motivo, restricoes, termo=None):
        chave = (
            tipo, restricoes["municipio_ibge"], _texto(restricoes["produto"]),
            _texto(restricoes["variante"]), "".join(_texto(restricoes["embalagem"]).split()),
            _texto(restricoes["marca"]), restricoes["gtin"],
            _texto(motivo) if tipo == "implementacao" else "",
        )
        anterior = self._solicitacoes.get(self._chaves.get(chave))
        if anterior and anterior["status"] in _ATIVOS:
            return {"acao": "reutilizar", **anterior}

        identificador = uuid4().hex[:12]
        solicitacao = {
            "id": identificador, "tipo": tipo, "motivo": motivo, "status": "pendente",
            "criado_em": agora(), **restricoes,
        }
        if termo is not None:
            solicitacao["termo_busca"] = termo
        self._solicitacoes[identificador] = solicitacao
        self._chaves[chave] = identificador
        return {"acao": "registrar", **solicitacao}

    def listar(self) -> list[dict]:
        """Lista as solicitações locais.

        Returns:
            Cópias dos pedidos na ordem em que foram criados.
        """
        return [dict(solicitacao) for solicitacao in self._solicitacoes.values()]

    def produtos(self) -> list[str]:
        """Indica quais nomes de produto estão previstos no piloto.

        Returns:
            Nomes de referência na ordem em que foram cadastrados na lista.
        """
        return [nome for nome, _, _ in self._catalogo.values()]

    def simular_resultado(self, identificador: str, status: str) -> dict:
        """Atualiza uma coleta local para testar o retorno sem abrir o portal.

        Args:
            identificador: Identificador de um pedido de coleta da sessão.
            status: Estado simulado, sem disponibilizar preços revisados.

        Returns:
            Cópia da solicitação com o estado atualizado.

        Raises:
            ValueError: Se a solicitação ou a mudança de estado não for válida.
        """
        solicitacao = self._solicitacoes.get(identificador)
        if solicitacao is None or solicitacao["tipo"] != "coleta":
            raise ValueError("Informe o ID de uma solicitação de coleta da sessão.")
        if solicitacao["status"] not in {"pendente", "em_coleta"}:
            raise ValueError("A solicitação já tem um resultado.")
        if status not in _RESULTADOS_SIMULADOS:
            raise ValueError("Use em_coleta, aguardando_revisao, sem_resultados ou falhou.")
        solicitacao.update(status=status, atualizado_em=agora(), resultado_simulado=True)
        return dict(solicitacao)
