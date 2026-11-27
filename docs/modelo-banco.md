# Banco de dados da Segunda Parada

## Servidor escolhido

**Um único PostgreSQL compartilhado no Neon Free, em São Paulo (`aws-sa-east-1`).**
Para o piloto, não manter outro banco nem criar branches no Neon. A branch
`feature/banco-remoto` é do código no Git, não do banco. Guardar os lotes
originais e uma exportação local para a apresentação; a exportação não é
outro banco em operação.
[Regiões](https://neon.com/docs/introduction/regions) ·
[Plano Free](https://neon.com/pricing)

O catálogo fica no esquema interno `segunda_parada`, acessado por conexão
PostgreSQL, sem expor uma API de dados. Planejar credenciais distintas no
mesmo banco: administração aplica migrações; o importador tem acesso às
operações necessárias à carga; o chatbot só lê dados. Guardar credenciais
fora do Git.

## Modelo relacional

| Tabela | O que representa |
|---|---|
| `municipio` | Código IBGE; o piloto começa com Ilhéus e Itabuna. |
| `filial` | Estabelecimento identificado por município, nome e endereço; uma rede pode ter várias filiais. |
| `produto_embalagem` | Categoria, marca, variante, tamanho e unidade revisados. GTIN é texto, opcional e único quando informado. |
| `lote_coleta` | Fonte, tipo de dado (real/simulado), versão/configuração quando conhecidas, hashes do CSV e relatório e relatório original. |
| `consulta_coleta` | Município e termo dentro do lote, com status. Uma busca vazia ou com erro existe mesmo sem observações. |
| `observacao_preco` | Uma linha do CSV vinculada à consulta e à filial do mesmo município. Preserva descrição, GTIN e medida extraídos, preço da embalagem em centavos, data da coleta e referência da venda exibida pelo portal. |

## Regras da carga e da comparação

- A [migração inicial](../db/migrations/20261127000100_catalogo_e_precos.sql)
  define chaves, vínculos e restrições. Não faz scraping, importação ou
  provisionamento do projeto remoto.
- O importador valida primeiro se o identificador e os hashes do lote
  coincidem. O mesmo lote e os mesmos hashes resultam em uma operação sem
  alterações; o mesmo identificador com arquivos diferentes é erro.
  `registro_csv` conta **registros de dados**, a partir de 1 e sem o cabeçalho.
  A chave `(lote_id, registro_csv)` impede repetir a linha daquele arquivo. O
  mesmo preço em uma nova coleta é uma nova observação, não uma atualização.
- Marca e variante não vêm normalizadas no CSV. Uma observação pode entrar
  com o produto ainda não identificado. O vínculo ao catálogo é atribuído
  após conferir o GTIN ou revisar a descrição e a embalagem. A medida
  extraída é evidência, não substitui a medida do catálogo.
- Filtrar explicitamente município, tipo de dado e lote na comparação do
  piloto. Não usar registros sem produto identificado na cesta. Converter
  medidas para uma unidade comum para calcular preço por kg ou litro, mas
  somar preços de embalagens inteiras. Não misturar real com simulado.
- A referência de venda do portal permanece texto: “há 2 horas” não é o
  horário exato da venda. Preço observado não garante estoque nem oferta.

## Configurar o acesso no .env

Na raiz do repositório, instale as dependências e crie o arquivo local se
ele ainda não existir:

```bash
python -m pip install -r requirements.txt
test -e .env || (umask 077 && cp .env.example .env)
```

No painel do Neon, abra **Connect** e copie a URL PostgreSQL completa (não
o comando `psql` nem a chave de API). Cole a URL dentro das aspas de
`DATABASE_URL` no arquivo local, mantendo os parâmetros TLS fornecidos pelo
Neon. O `.env` é ignorado pelo Git; só o exemplo sem credenciais deve ser
versionado. Se precisar de um arquivo alternativo no repositório, use um nome
como `.env.neon`, também ignorado pelo Git.

O importador e o comando integrado procuram a configuração nesta ordem:
arquivo selecionado com `--env-file`, variável `DATABASE_URL` já exportada,
configuração `PGHOST` ou `PGSERVICE`, e por fim `.env` no diretório atual.
Com a URL completa não é necessário passar `--pedir-senha` nem exportar
variáveis manualmente. Os relatórios indicam a origem da configuração,
sem registrar a URL.

## Importar uma coleta

Depois de instalar as dependências atualizadas com
`python -m pip install -r requirements.txt` e aplicar a migração, indique a
pasta que contém o CSV e o relatório do mesmo lote. Primeiro, valide sem gravar:

```bash
LOTE='output/playwright/20261127T162713Z-d402e1e6'
python -m segunda_parada.importador "$LOTE" --tipo-dado real --validar
```

Com a conexão no `.env`, importe o mesmo lote sem abrir o navegador:

```bash
python -m segunda_parada.importador "$LOTE" --tipo-dado real
```

Sem o arquivo local, você também pode reutilizar o host, banco e usuário da
conexão PostgreSQL. A senha será solicitada sem eco interativamente:

```bash
env -u DATABASE_URL PGHOST='HOST' PGDATABASE='neondb' PGUSER='USUARIO' \
  PGSSLMODE=require PGCHANNELBINDING=require \
  python -m segunda_parada.importador "$LOTE" --tipo-dado real --pedir-senha
```

Se já tiver `DATABASE_URL` configurada no ambiente, também pode executar o
importador sem as variáveis `PG*` e sem `--pedir-senha`. Não registre a URL
com senha no Git ou nos relatórios. Para lotes simulados, use
`--tipo-dado simulado` e informe `--fonte` se a fonte do CSV não for o portal.

O importador emite um resumo JSON com hashes, contagens por consulta, etapa e
status. A primeira carga retorna `importado`; repetir o comando para os mesmos
arquivos retorna `ja_importado`, com zero observações inseridas. Qualquer
inconsistência na entrada impede a gravação. Se ocorrer erro no banco, a
transação da carga é desfeita e o resumo indica a etapa da falha.

Para conferir a carga no `psql`, substitua o identificador se usar outro lote:

```sql
SELECT municipio_ibge, count(*) AS observacoes
FROM segunda_parada.observacao_preco
WHERE lote_id = '20261127T162713Z-d402e1e6'
GROUP BY municipio_ibge ORDER BY municipio_ibge;
```

## Coletar e gravar em um comando

Com a conexão configurada no `.env`, execute:

```bash
python -m segunda_parada.coletar_e_importar --termo 'arroz 1kg' --termo 'café 500g'
```

Para digitar a senha, use a configuração `PGHOST`, `PGDATABASE`, `PGUSER`,
`PGSSLMODE` e `PGCHANNELBINDING` do exemplo de importação e acrescente
`--pedir-senha`. O comando usa as mesmas opções de cidade e saída do coletor.
Ele roda sob demanda; não cria agendamento nem acompanha buscas feitas
manualmente no site.

O lote é salvo antes de abrir a conexão com o banco. O comando escreve o
resultado em `importacao.json`, separado do relatório original da coleta.
Se a coleta for parcial, o importador guarda as observações válidas e o
relatório original, mas o comando termina com código 1 para indicar a falha.
Se a carga falhar, execute somente o importador sobre a pasta informada no
resumo, sem consultar o portal de novo.

## Verificação local

Para validar alterações no esquema, basta um PostgreSQL temporário, sem manter
um segundo serviço nem rodar dados de teste no banco compartilhado. Em um
PostgreSQL de teste vazio (a migração cria o esquema uma única vez):

```bash
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 \
  -f db/migrations/20261127000100_catalogo_e_precos.sql \
  -f tests/sql/modelo_banco.sql
```

O teste usa dados sintéticos e desfaz suas inserções. A migração e os dois
municípios permanecem no banco de teste.
