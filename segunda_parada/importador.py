"""Valida lotes do coletor e grava observações em PostgreSQL."""

import argparse
import csv
import getpass
import hashlib
import io
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from segunda_parada.coletor import CAMPOS, CIDADES, URL, agora, normalizar

_STATUS = {"ok", "sem_resultados", "sem_observacoes_validas", "erro"}
_OBRIGATORIOS = (
    "descricao_original", "loja", "endereco", "referencia_venda_exibida", "coletado_em",
)


class _Consulta(NamedTuple):
    status: str
    horario: datetime | None
    aceitos: int


def _data(valor: str) -> datetime:
    if not isinstance(valor, str):
        raise TypeError("Horário da coleta deve ser um texto ISO 8601 com fuso.")
    data = datetime.fromisoformat(valor[:-1] + "+00:00" if valor.endswith("Z") else valor)
    if data.utcoffset() is None:
        raise ValueError("Horário da coleta sem fuso.")
    return data


def _ler_consultas(itens):
    if not isinstance(itens, list):
        raise TypeError("O relatório deve conter uma lista de consultas.")
    consultas = {}
    for item in itens:
        if not isinstance(item, dict):
            raise TypeError("Consulta inválida no relatório.")
        cidade = item.get("cidade")
        termo = item.get("consulta")
        status = item.get("status")
        if not isinstance(cidade, str) or cidade not in CIDADES:
            raise ValueError(f"Município inválido no relatório: {cidade!r}.")
        if not isinstance(termo, str) or not termo.strip():
            raise ValueError(f"{cidade}: termo ausente no relatório.")
        if not isinstance(status, str) or status not in _STATUS:
            raise ValueError(f"{cidade} / {termo}: status inválido no relatório.")

        chave = (CIDADES[cidade], termo)
        aceitos = item.get("aceitos", 0)
        if chave in consultas:
            raise ValueError(f"{cidade} / {termo}: consulta repetida no relatório.")
        if type(aceitos) is not int or aceitos < 0 or (status == "ok") != (aceitos > 0):
            raise ValueError(f"{cidade} / {termo}: contagem de aceitos inválida.")
        horario = item.get("coletado_em")
        consultas[chave] = _Consulta(
            status, _data(horario) if horario is not None else None, aceitos,
        )
    return consultas


def _medida_embalagem(quantidade: str, unidade: str) -> tuple[Decimal | None, str | None]:
    if not quantidade and not unidade:
        return None, None
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", quantidade):
        raise ValueError("Quantidade da embalagem inválida.")
    medida = Decimal(quantidade)
    if medida <= 0:
        raise ValueError("Quantidade da embalagem deve ser positiva.")
    if unidade not in {"g", "kg", "ml", "l", "un"}:
        raise ValueError("Unidade da embalagem inválida.")
    return medida, unidade


def _validar_observacao(linha, lote_id, fonte, consultas):
    cidade = linha["cidade"]
    municipio = linha["municipio_ibge"]
    consulta = consultas.get((municipio, linha["consulta"]))
    if CIDADES.get(cidade) != municipio:
        raise ValueError("Município e código IBGE não correspondem.")
    if consulta is None or consulta.status != "ok":
        raise ValueError("Não existe consulta bem-sucedida correspondente no relatório.")
    if linha["lote_id"] != lote_id or linha["fonte"] != fonte:
        raise ValueError("Identificador do lote ou fonte diverge da entrada esperada.")
    if any(not linha[campo].strip() for campo in _OBRIGATORIOS):
        raise ValueError("Há campos obrigatórios em branco.")

    endereco, virgula, municipio_endereco = linha["endereco"].rpartition(",")
    if not virgula or not endereco.strip() or normalizar(municipio_endereco) != normalizar(cidade):
        raise ValueError("Endereço não confirma que a filial é do município da consulta.")
    if not re.fullmatch(r"[0-9]+", linha["preco_centavos"]):
        raise ValueError("Preço inválido: informe centavos inteiros e positivos.")
    preco = int(linha["preco_centavos"])
    if not 0 < preco <= 2_147_483_647:
        raise ValueError("Preço fora do intervalo aceito pelo banco.")
    gtin = linha["gtin"]
    if gtin and (not re.fullmatch(r"[0-9]{8}|[0-9]{12,14}", gtin) or not gtin.strip("0")):
        raise ValueError("GTIN inválido.")

    quantidade, unidade = _medida_embalagem(
        linha["quantidade_embalagem"], linha["unidade_embalagem"],
    )
    horario = _data(linha["coletado_em"])
    if consulta.horario is not None and horario != consulta.horario:
        raise ValueError("Horário da observação diverge do horário no relatório.")
    return (
        linha["descricao_original"], gtin or None, quantidade, unidade,
        preco, linha["referencia_venda_exibida"], horario,
    )


def _ler_observacoes(conteudo, lote_id, fonte, consultas):
    leitor = csv.DictReader(io.StringIO(conteudo.decode("utf-8-sig"), newline=""), strict=True)
    campos = leitor.fieldnames or []
    if len(campos) != len(CAMPOS) or set(campos) != set(CAMPOS):
        raise ValueError("Cabeçalho incompatível com o CSV do coletor.")
    observacoes = []
    contagens = Counter()
    for registro, linha in enumerate(leitor, start=1):
        try:
            if None in linha or None in linha.values():
                raise ValueError("Número de colunas diferente do cabeçalho.")
            valores = _validar_observacao(linha, lote_id, fonte, consultas)
        except (TypeError, ValueError) as erro:
            cidade, termo = linha.get("cidade"), linha.get("consulta")
            raise ValueError(f"Registro CSV {registro} ({cidade} / {termo}): {erro}") from erro
        filial = (linha["municipio_ibge"], linha["loja"], linha["endereco"])
        consulta = linha["consulta"]
        observacoes.append((registro, filial, consulta, valores))
        contagens[(filial[0], consulta)] += 1

    for chave, consulta in consultas.items():
        if contagens[chave] != consulta.aceitos:
            cidade, termo = chave
            raise ValueError(
                f"Consulta {cidade} / {termo}: CSV tem {contagens[chave]}, "
                f"relatório informa {consulta.aceitos} observações."
            )
    return observacoes


def _ler_lote(diretorio, fonte, resumo):
    csv_original = (diretorio / "precos.csv").read_bytes()
    relatorio_original = (diretorio / "relatorio.json").read_bytes()
    resumo["sha256_csv"] = hashlib.sha256(csv_original).hexdigest()
    resumo["sha256_relatorio"] = hashlib.sha256(relatorio_original).hexdigest()
    relatorio = json.loads(relatorio_original)
    if not isinstance(relatorio, dict):
        raise TypeError("O relatório original deve ser um objeto JSON.")
    lote_id = relatorio.get("lote_id")
    if not isinstance(lote_id, str) or not lote_id.strip():
        raise ValueError("Identificador do lote ausente no relatório.")
    resumo["lote_id"] = lote_id
    consultas = _ler_consultas(relatorio.get("consultas"))
    observacoes = _ler_observacoes(csv_original, lote_id, fonte, consultas)
    resumo["consultas"] = [
        {"municipio_ibge": cidade, "termo": termo, "status": status, "aceitos": aceitos}
        for (cidade, termo), (status, _, aceitos) in consultas.items()
    ]
    resumo["observacoes_validadas"] = len(observacoes)
    return relatorio, consultas, observacoes


def _registrar_lote(cursor, resumo, relatorio):
    from psycopg.types.json import Jsonb

    lote_id = resumo["lote_id"]
    assinatura = (
        resumo["sha256_csv"], resumo["sha256_relatorio"], resumo["fonte"], resumo["tipo_dado"],
    )
    cursor.execute(
        """
        INSERT INTO segunda_parada.lote_coleta
            (id, sha256_csv, sha256_relatorio, fonte, tipo_dado, relatorio_original, configuracao)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        RETURNING id
        """,
        (lote_id, *assinatura, Jsonb(relatorio), Jsonb(resumo.get("configuracao", {}))),
    )
    if cursor.fetchone() is not None:
        return True
    cursor.execute(
        """
        SELECT sha256_csv, sha256_relatorio, fonte, tipo_dado
        FROM segunda_parada.lote_coleta WHERE id = %s
        """,
        (lote_id,),
    )
    if cursor.fetchone() != assinatura:
        raise ValueError("Lote já cadastrado com hashes, fonte ou tipo de dado diferentes.")
    return False


def _registrar_filiais(cursor, observacoes):
    ids = {}
    # Ordem estável impede que cargas concorrentes travem filiais em ordem oposta.
    for filial in sorted({filial for _, filial, _, _ in observacoes}):
        cursor.execute(
            """
            INSERT INTO segunda_parada.filial (municipio_ibge, nome, endereco)
            VALUES (%s, %s, %s)
            ON CONFLICT (municipio_ibge, nome, endereco) DO NOTHING
            """,
            filial,
        )
        cursor.execute(
            """
            SELECT id FROM segunda_parada.filial
            WHERE municipio_ibge = %s AND nome = %s AND endereco = %s
            """,
            filial,
        )
        ids[filial] = cursor.fetchone()[0]
    return ids


def _persistir(conexao, resumo, relatorio, consultas, observacoes):
    lote_id = resumo["lote_id"]
    with conexao.cursor() as cursor:
        resumo["etapa"] = "registrar_lote"
        if not _registrar_lote(cursor, resumo, relatorio):
            return False

        resumo["etapa"] = "registrar_consultas"
        cursor.executemany(
            """
            INSERT INTO segunda_parada.consulta_coleta
                (lote_id, municipio_ibge, termo, status, coletado_em)
            VALUES (%s, %s, %s, %s, %s)
            """,
            [(lote_id, cidade, termo, status, horario)
             for (cidade, termo), (status, horario, _) in consultas.items()],
        )
        resumo["etapa"] = "registrar_filiais"
        filiais = _registrar_filiais(cursor, observacoes)
        resumo["etapa"] = "registrar_observacoes"
        for registro, filial, termo, valores in observacoes:
            # O catálogo não pode ser inferido só pelo texto da oferta.
            resumo["registro_csv"] = registro
            cursor.execute(
                """
                INSERT INTO segunda_parada.observacao_preco
                    (lote_id, registro_csv, municipio_ibge, termo, filial_id,
                     descricao_original, gtin_informado, quantidade_extraida, unidade_extraida,
                     preco_centavos, referencia_venda_exibida, coletado_em)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (lote_id, registro, filial[0], termo, filiais[filial], *valores),
            )
        resumo.pop("registro_csv", None)
        return True


def adicionar_argumentos_conexao(parser: argparse.ArgumentParser) -> None:
    """Registra as opções de conexão usadas pelos comandos de importação.

    Args:
        parser: Interpretador de argumentos que receberá as opções.
    """
    parser.add_argument("--env-file", type=Path, help="Arquivo com a DATABASE_URL a usar.")
    parser.add_argument("--pedir-senha", action="store_true", help="Lê a senha sem exibi-la.")


def _argumentos():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lote", type=Path, help="Pasta com precos.csv e relatorio.json.")
    parser.add_argument("--tipo-dado", choices=("real", "simulado"), required=True)
    parser.add_argument("--fonte", default=URL, help="Fonte esperada nas linhas do CSV.")
    parser.add_argument("--validar", action="store_true", help="Valida sem conectar ao banco.")
    adicionar_argumentos_conexao(parser)
    return parser.parse_args()


def _conexao_dotenv(caminho: Path) -> str:
    from dotenv import dotenv_values

    # Uma URL de conexão é literal e não deve alterar o ambiente do processo.
    with caminho.open(encoding="utf-8-sig") as arquivo:
        conexao = dotenv_values(stream=arquivo, interpolate=False).get("DATABASE_URL")
    if not conexao or not conexao.strip():
        raise ValueError(f"Preencha DATABASE_URL em {caminho} com a conexão PostgreSQL.")
    return conexao


def _configurar_conexao(arquivo_env: Path | None) -> tuple[str, str]:
    if arquivo_env is not None:
        return _conexao_dotenv(arquivo_env), "arquivo_env"
    conexao = os.environ.get("DATABASE_URL", "")
    if conexao.strip():
        return conexao, "variavel_ambiente"
    if os.environ.get("PGHOST") or os.environ.get("PGSERVICE"):
        return "", "variaveis_libpq"
    try:
        return _conexao_dotenv(Path(".env")), "arquivo_env"
    except FileNotFoundError as erro:
        raise ValueError(
            "Configure DATABASE_URL no .env ou no ambiente; alternativamente, use PGHOST ou PGSERVICE.",
        ) from erro


def _importar(pedir_senha, arquivo_env, resumo, relatorio, consultas, observacoes):
    import psycopg

    resumo["etapa"] = "configurar_conexao"
    conexao, origem_conexao = _configurar_conexao(arquivo_env)
    resumo["origem_conexao"] = origem_conexao
    resumo["etapa"] = "conectar"
    opcoes = {"password": getpass.getpass("Senha do PostgreSQL: ")} if pedir_senha else {}
    try:
        with psycopg.connect(conexao, **opcoes) as banco:
            inserido = _persistir(banco, resumo, relatorio, consultas, observacoes)
            resumo["etapa"] = "confirmar_transacao"
    except psycopg.Error as erro:
        resumo["sqlstate"] = erro.sqlstate
        if resumo["etapa"] != "conectar" and erro.diag.message_primary:
            raise ValueError(erro.diag.message_primary) from erro
        raise ValueError(
            f"Falha PostgreSQL ({type(erro).__name__}); verifique conexão e credenciais."
        ) from erro

    resumo["status"] = "importado" if inserido else "ja_importado"
    resumo["observacoes_inseridas"] = len(observacoes) if inserido else 0


def importar_lote(
    diretorio: Path,
    *,
    tipo_dado: str,
    fonte: str = URL,
    validar: bool = False,
    pedir_senha: bool = False,
    arquivo_env: Path | None = None,
    configuracao: dict | None = None,
) -> dict:
    """Valida os arquivos de um lote e grava a carga em uma transação.

    Args:
        diretorio: Pasta que contém o CSV e o relatório da coleta.
        tipo_dado: Classificação da entrada como real ou simulada.
        fonte: Origem esperada das observações no CSV.
        validar: Se verdadeiro, só verifica os arquivos, sem abrir conexão.
        pedir_senha: Se verdadeiro, solicita a senha na sessão do terminal.
        arquivo_env: Arquivo explícito com DATABASE_URL. Sem ele, usa o
            ambiente ou busca .env no diretório atual.
        configuracao: Metadados auditáveis do fluxo que originou a coleta.

    Returns:
        Resumo com status, contagens, hashes e diagnóstico de falhas tratadas.
    """
    resumo = {
        "diretorio": str(diretorio),
        "fonte": fonte,
        "tipo_dado": tipo_dado,
        "iniciado_em": agora(),
        "modo": "validar" if validar else "importar",
        "etapa": "validar_arquivos",
        "configuracao": configuracao or {},
    }
    try:
        if tipo_dado not in {"real", "simulado"}:
            raise ValueError("Tipo de dado deve ser real ou simulado.")
        if not fonte.strip():
            raise ValueError("A fonte não pode ser vazia.")
        dados = _ler_lote(diretorio, fonte, resumo)
        if validar:
            resumo["status"] = "validado"
            resumo["observacoes_inseridas"] = 0
        else:
            _importar(pedir_senha, arquivo_env, resumo, *dados)
    except ModuleNotFoundError as erro:
        if erro.name not in {"dotenv", "psycopg"}:
            raise
        resumo.update(status="erro", mensagem="Instale as dependências de requirements.txt.")
    except (TypeError, ValueError, OSError, EOFError, csv.Error) as erro:
        resumo.update(status="erro", mensagem=str(erro))
    resumo["finalizado_em"] = agora()
    return resumo


def main() -> int:
    """Executa o importador pela linha de comando e imprime o resumo JSON.

    Returns:
        Zero se a validação ou a carga terminar com sucesso; um se houver erro.

    Raises:
        SystemExit: Se argparse exibir ajuda ou rejeitar os argumentos.
    """
    args = _argumentos()
    resumo = importar_lote(
        args.lote, tipo_dado=args.tipo_dado, fonte=args.fonte,
        validar=args.validar, pedir_senha=args.pedir_senha, arquivo_env=args.env_file,
    )
    falhou = resumo["status"] == "erro"
    print(json.dumps(resumo, ensure_ascii=False), file=sys.stderr if falhou else sys.stdout)
    return int(falhou)


if __name__ == "__main__":
    raise SystemExit(main())
