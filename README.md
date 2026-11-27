# A Segunda Parada

Projeto da disciplina de Inteligência Artificial da UESC (2026.2). O coletor usa a
interface pública do [Preço da Hora Bahia](https://precodahora.ba.gov.br/) para
registrar observações de preços de filiais de Ilhéus e Itabuna.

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
nem confirmação de estoque. Esta etapa não grava no Supabase.

## Testes locais

```bash
python -m unittest discover -s tests -v
```
