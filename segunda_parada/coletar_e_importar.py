"""Executa sob demanda a coleta local e a importação do mesmo lote."""

import argparse
import json
import sys

from segunda_parada.coletor import adicionar_argumentos_coleta, coletar_lote
from segunda_parada.importador import adicionar_argumentos_conexao, importar_lote


def main() -> int:
    """Coleta, importa e salva o resultado da carga junto aos arquivos locais.

    Returns:
        Zero se a coleta e a carga terminarem com sucesso, ou um se houver
        falha. Um lote parcial salvo é importado com o relatório original.

    Raises:
        SystemExit: Se argparse exibir ajuda ou rejeitar os argumentos.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    adicionar_argumentos_coleta(parser)
    adicionar_argumentos_conexao(parser)
    args = parser.parse_args()

    try:
        diretorio, codigo_coleta = coletar_lote(
            args.cidade, args.termo, args.saida, visivel=args.visivel,
        )
    except (RuntimeError, OSError) as erro:
        print(json.dumps({
            "status": "erro", "etapa": "coleta", "cidades": args.cidade,
            "termos": args.termo, "saida": str(args.saida), "mensagem": str(erro),
        }, ensure_ascii=False), file=sys.stderr)
        return 1

    resumo = importar_lote(
        diretorio, tipo_dado="real", pedir_senha=args.pedir_senha, arquivo_env=args.env_file,
    )
    resumo["codigo_coleta"] = codigo_coleta
    caminho_relatorio = diretorio / "importacao.json"
    resumo["relatorio_importacao"] = str(caminho_relatorio)
    try:
        caminho_relatorio.write_text(
            json.dumps(resumo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
    except OSError as erro:
        # A transação pode ter sido confirmada antes de falhar a gravação local.
        resumo["erro_relatorio_importacao"] = str(erro)

    falhou = (
        codigo_coleta != 0
        or resumo["status"] == "erro"
        or "erro_relatorio_importacao" in resumo
    )
    print(json.dumps(resumo, ensure_ascii=False), file=sys.stderr if falhou else sys.stdout)
    return int(falhou)


if __name__ == "__main__":
    raise SystemExit(main())
