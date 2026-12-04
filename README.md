# A Segunda Parada

Projeto da disciplina de Inteligência Artificial da UESC (2026.2). O coletor usa a
interface pública do [Preço da Hora Bahia](https://precodahora.ba.gov.br/) para
registrar observações de preços de filiais de Ilhéus e Itabuna.

O [plano do chatbot](docs/plano-chatbot.md) define como comparar a cesta e
quais entregas ainda faltam. O protótipo atual interpreta a conversa, mas
ainda não calcula a compra mais barata.

## Experimentar o chatbot

Com o Ollama ativo e o modelo `llama3` instalado, rode
`python -m segunda_parada.chatbot` e escreva em linguagem natural.
O [plano de coleta](docs/plano-coleta.md#chatbot-com-llm) mostra como configurar
o modelo e quais partes ainda não estão integradas ao banco e ao portal.

## Executar o coletor

Com Python 3.10 ou mais recente, na raiz do repositório:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium --only-shell
python -m segunda_parada.coletor --termo 'arroz 1kg' --termo 'café 500g'
```

Sem `--cidade`, o coletor pesquisa nas duas cidades. Para limitar a uma cidade,
acrescente `--cidade Itabuna` ou `--cidade Ilhéus`. Cada `--termo` pode ser um GTIN
ou uma descrição específica. Em buscas numéricas, só entram resultados com o
GTIN exato. Use `--help` para ver as opções de saída e visualização do navegador.

## Conferir o lote

Cada execução escreve dois arquivos em um subdiretório próprio de
`output/playwright/`, sem sobrescrever lotes anteriores:

- `precos.csv`: cidade e código IBGE, termo da busca, descrição original,
  GTIN quando exibido, filial e endereço, preço em centavos, referência da venda
  tal como aparece no site, horário UTC de coleta e URL da fonte.
- `relatorio.json`: situação de cada consulta, contagem de cartões lidos,
  observações aceitas e motivos dos descartes. `sem_resultados` significa que o
  portal indicou uma busca vazia; `erro` indica uma consulta não concluída.
  O programa retorna código 1 se houve erro ou se o lote ficou sem observações.
  Se apenas parte das consultas falhar, os resultados válidos são preservados.

O coletor lê a **primeira página** de cada busca, em sequência. Ele só exporta
filiais cujo município no endereço corresponde ao da consulta. Uma busca por
descrição pode incluir produtos diferentes: revise a descrição e o GTIN antes
de usar a linha em uma cesta. O tamanho da embalagem é extraído apenas quando
há uma medida simples na descrição; em caso de ambiguidade, fica em branco.
Os valores são **preços observados de vendas anteriores**, não ofertas vigentes
nem confirmação de estoque. O comando do coletor salva somente os arquivos
locais. Para coletar e gravar no Neon com um comando, use o
[fluxo integrado](docs/modelo-banco.md#coletar-e-gravar-em-um-comando).

## Testes locais

```bash
python -m unittest discover -s tests -v
```

## Documentação do código

As docstrings dos módulos, funções e classes são a documentação executável do
projeto. Para consultar um módulo no terminal:

```bash
python -m pydoc segunda_parada.coletor
```

Para abrir a documentação navegável em um navegador local, use:

```bash
python -m pydoc -b
```

O comando informa o endereço local e permanece executando até ser encerrado.
Não é necessário gerar arquivos HTML no repositório.

As regras de documentação, legibilidade e auditabilidade para agentes estão em
[`AGENTS.md`](AGENTS.md).

## Banco remoto

O [modelo do banco](docs/modelo-banco.md) descreve o PostgreSQL único e
compartilhado no Neon, o esquema e [como importar um lote sem duplicar
observações](docs/modelo-banco.md#importar-uma-coleta).
Para executar a coleta e a carga sem digitar a senha a cada vez, configure
[a conexão no arquivo local](docs/modelo-banco.md#configurar-o-acesso-no-env).
