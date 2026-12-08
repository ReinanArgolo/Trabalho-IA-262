# A Segunda Parada

Projeto da disciplina de Inteligência Artificial da UESC (2026.2). O coletor usa a
interface pública do [Preço da Hora Bahia](https://precodahora.ba.gov.br/) para
registrar observações de preços de filiais de Ilhéus e Itabuna.

O Gemini interpreta cada mensagem. O LangGraph mantém o fluxo de atualização
da cesta, validação e cálculo; o motor Python compara uma e duas filiais e busca
trocas mínimas de marca. Terminal e interface web usam o mesmo motor. Por
padrão, os preços são **simulados e identificados no resultado**.

## Executar o chatbot

Na raiz, com Python 3.11 ou mais recente:

```bash
python -m pip install -r requirements.txt
test -e .env || (umask 077 && cp .env.example .env)
```

Preencha `GEMINI_API_KEY` no arquivo local com uma chave do
[Google AI Studio](https://aistudio.google.com/apikey), sem alterar a conexão do
Neon. Rode `python -m segunda_parada.chatbot`. O modelo padrão é
`gemini-3.1-flash-lite`; use `GEMINI_MODEL` ou `--modelo` para trocá-lo.

Para reproduzir a conversa, envie:

1. “Quero comprar café e pão.”
2. “Em Ilhéus.”
3. “500 g de café e 6 unidades de pão.”
4. “Considere R$ 7 de deslocamento.”
5. “Retire o pão e considere só uma filial.”

As duas primeiras mensagens guardam os itens e a cidade sem consultar preços.
No lote simulado não há preço de pão em Ilhéus: o chatbot mostra a lacuna, não
recomenda uma cesta parcial. Depois da remoção, compara o café. Cada turno
normalmente usa uma chamada ao Gemini e repete uma vez se o servidor devolver
HTTP 502, 503 ou 504. Não dispara coleta e registra estado, interpretação,
lote, resultado e resposta em `output/chatbot/`.

Para executar apenas o motor, sem chaves:

```bash
python -m segunda_parada.cesta exemplos/cesta_itabuna.json --taxa-centavos 700
```

## Experimentar o front-end

Inicie o backend na raiz:

```bash
python -m uvicorn segunda_parada.api:app --port 8000
```

Em outro terminal, com Node.js 20.19+ da série 20, ou 22.12+:

```bash
npm ci --prefix frontend
npm run --prefix frontend dev
```

Abra o endereço exibido pelo Vite. O chat usa Gemini; a edição manual e a
comparação usam só o motor Python e funcionam sem chave Gemini. Depois de
`npm run --prefix frontend build`, o mesmo backend serve o site em
`http://127.0.0.1:8000/`. Os contratos HTTP estão em `/docs`.

### Demonstração da segunda parada

Para preparar e abrir a apresentação no notebook, execute:

```bash
bash função.sh
```

Na primeira execução, use uma conexão à internet para instalar as dependências.
O script compila o site e imprime os endereços locais. Com a chave do Gemini
no `.env`, inicia a apresentação normal e uma sessão offline de reserva.
Sem chave, ou com `--offline`, abre somente o roteiro offline da primeira
cesta e seus ajustes de deslocamento. Os dois modos usam preços fictícios.
O script não substitui o `.env` existente. Mantenha o terminal aberto e use
Ctrl+C para parar os servidores. Use `--sem-abrir` para não abrir o navegador.

Na tela inicial do aplicativo, clique em um dos três pedidos. Cada cartão
envia o texto ao Google Gemini, que interpreta a lista e as condições. O
motor calcula com preços fictícios, sem consultar o Neon ou o portal.

| Pedido para digitar | Resultado esperado |
|---|---|
| Quero 2 L de leite, 1 kg de feijão, 500 g de macarrão e 1 kg de filé de peito de frango congelado em Itabuna. | R$ 48,00 em uma loja ou R$ 45,00 só em produtos em duas. O deslocamento fica em aberto. |
| Quero 2 kg de arroz e 500 g de café em Itabuna. Tenho até R$ 31 e meu deslocamento custa R$ 0. | R$ 30,80 em duas lojas cabe no orçamento. R$ 31,60 em uma loja passa do limite. |
| Quero 1 kg de feijão e 500 g de café em uma loja só, em Itabuna. | Mercado Beira Rio, R$ 28,00. Só aparece um plano de uma loja. |

Para digitar cada pedido do zero nesse mesmo aplicativo, clique em **Digitar
com preços fictícios** na tela inicial. O mesmo fluxo envia o pedido digitado
ao Gemini. Depois do primeiro pedido, use os botões de deslocamento ou
digite os três valores na mesma conversa: ambos passam pelo intérprete.
Para voltar à fonte de preços configurada no servidor, clique em **Sair do
exemplo**.

Para ensaiar uma sessão separada a partir da lista escrita, compile o
front-end, execute na raiz e abra
`http://127.0.0.1:8001/`:

```bash
.venv/bin/python -m exemplos.demo_apresentacao
```

A sessão é separada do servidor principal. Os preços são fictícios, sem Neon
nem portal de preços. Para ensaiar o primeiro roteiro sem acesso ao Gemini,
há a opção explícita `--offline`. O motor calcula os valores na hora nos dois
modos.

1. **Quero 2 L de leite, 1 kg de feijão, 500 g de macarrão e 1 kg de filé de peito de frango congelado em Itabuna.**
2. **Considere R$ 0 de deslocamento.**
3. **Considere R$ 3 de deslocamento.**
4. **Considere R$ 7 de deslocamento.**

| Custo extra | Uma filial | Duas filiais | Resultado |
|---|---:|---:|---|
| Não informado | R$ 48,00 | R$ 45,00 só em produtos | Mostra o ponto de empate, sem declarar vencedor |
| R$ 0,00 | R$ 48,00 | R$ 45,00 | Duas filiais |
| R$ 3,00 | R$ 48,00 | R$ 48,00 | Empate |
| R$ 7,00 | R$ 48,00 | R$ 52,00 | Uma filial |

Para explicar o custo: em uma filial, o menor subtotal é o do Mercado Vila Sul.
Dividindo a lista, o Mercado Beira Rio fica com leite e macarrão (R$ 17),
e o Vila Sul com feijão e frango (R$ 28). O motor soma os subtotais e inclui a
taxa **uma vez** no plano que usa a segunda filial, então o empate ocorre em
R$ 48 − R$ 45 = R$ 3. A fila da busca de custo uniforme escolhe o próximo
estado pelo custo acumulado, e não pelo número de itens já atendidos.

Se o portal pedir verificação humana, o coletor pausa novas buscas por
`PORTAL_COOLDOWN_SEGUNDOS` (60 por padrão). Para itens ainda sem oferta, o
chat consulta os últimos `PRECO_HISTORICO_DIAS` dias no Neon (30 por padrão).
Dois timeouts consecutivos também pausam a coleta. Timeout não equivale a
uma busca sem resultados, e o relatório registra a etapa em que houve falha.
O histórico também é consultado quando os itens têm preço isoladamente, mas
nenhuma filial cobre a cesta inteira. A prévia usa esse mesmo histórico sem
disparar coleta externa.
Cotações recuperadas incluem a data e são identificadas como históricas.
Com uma cesta incompleta, o subtotal parcial prioriza a filial que cobre
mais itens e desempata pelo custo. O chat separa os itens sem preço e permite
comparar apenas o que foi encontrado, aceitar um similar com preço confirmado
no mesmo mercado ou manter os itens pendentes. Nenhuma troca é automática.

## Usar preços reais no Neon

Configure `FONTE_PRECOS=neon` e `DATABASE_URL` no arquivo local do servidor.
Opcionalmente, fixe `LOTE_PRECOS` para reproduzir uma comparação. Sem essa
opção, a consulta usa o lote real mais recente da cidade por data de coleta.
A consulta usa uma conexão de leitura. Por padrão, o chat não dispara coleta.

### Atualizar preços ausentes pela interface

Em modo Neon, habilite `ATUALIZAR_PRECOS=1` ao iniciar a API para autorizar o
coletor e a importação de lotes do chat. É necessário ter o Chromium do
Playwright instalado e acesso de escrita para importar o lote:

```bash
python -m playwright install chromium --only-shell
FONTE_PRECOS=neon ATUALIZAR_PRECOS=1 python -m uvicorn segunda_parada.api:app --port 8000
```

A cidade pode vir na própria mensagem (por exemplo, “quero 500 g de café
em Itabuna”) ou em uma resposta posterior (“Em Ilhéus”). Não é necessário
usar o seletor. Sem contexto, “aqui” não escolhe uma cidade; se a pessoa
pedir as duas de uma vez, o chat pede um destino para a cesta atual.

Ao enviar uma cesta com cidade, quantidade e unidade, a API dispara buscas
para itens sem oferta compatível. O Gemini separa produto, variante, quantidade
pedida, tipo de embalagem e conteúdo por embalagem. O editor permite
ajustar essas condições separadamente. O coletor começa por um termo curto
e só tenta alternativas quando não há oferta calculável. O termo da coleta
fica como proveniência: identidade, marca, variante, embalagem e medida
são verificadas na oferta, não inferidas da busca. O chat mostra uma única resposta
depois das buscas. Se não houver plano completo, mostra os preços confirmados
por item e o que faltou, sem inventar um total. O lote-base é
complementado por atualizações das últimas seis horas, preservando o lote,
a fonte e a data por oferta. Sem a opção, ou em modo simulado, não há coleta.

O resultado mostra filial, endereço, pedido, quantidade a levar, preço
unitário e subtotal de cada item sem exigir o custo do deslocamento. A
exploração de perfis (K-Means) fica fora da resposta de compra.

Uma medida na descrição não basta para assumir venda por embalagem: a
oferta precisa de um código comercial ou indicação explícita de embalagem.
Venda por kg exige referência explícita junto ao preço. Quando KG aparece só
na descrição, a unidade fica a confirmar e o valor não entra no total.
A regra não deduz marcas nem grava vínculos. A prévia do editor não
dispara buscas. A fila do piloto é por processo; lotes e relatórios ficam no
Neon e em `output/playwright/`. Ao reiniciar o servidor, buscas concluídas
recentemente podem ser recuperadas do Neon; buscas interrompidas são
retomadas numa nova comparação. Para reprodução estrita de um lote sem
atualizações, deixe a opção desligada.

O motor prefere ofertas catalogadas. Quando faltam, a comparação pode usar
as regras de identificação acima, preservando descrição, lote e registro do
portal. A importação bruta não muda o catálogo. Não há fallback silencioso
para preços simulados no modo Neon.

### Cenário real verificado

Em Itabuna, dois pacotes de biscoito de maisena e dois litros de leite sem
lactose somaram **R$ 22,76** em uma filial ou **R$ 19,96** em duas antes do
deslocamento. A segunda parada deixa de economizar a partir de **R$ 2,80**.

Na cesta revisada de Itabuna, `pct` indica número de embalagens, não peso.
Se um item ficar sem preço, o chat informa o que falta sem recomendar um
mercado para uma cesta incompleta. A marca exigida não muda automaticamente.

A [revisão dos lotes de Itabuna](db/piloto_catalogo_itabuna_20261207.sql)
distingue molho de tomate de extrato. Foi encontrado **extrato Elefante**, mas
nenhum **molho Elefante** nos lotes revisados. Para a cesta de um pacote de
pão, dois de macarrão, 1 kg de açúcar, 3 kg de salsicha, dois pacotes de
feijão e uma embalagem de tomate, o piloto validou:

- **R$ 120,25** com molho de outra marca.
- **R$ 122,54** com extrato Elefante, caso fosse esse o produto pretendido.

Os dois valores são de um plano em duas filiais, com deslocamento de R$ 0.
As observações são históricas e não garantem disponibilidade. As atualizações
recentes entram no resultado apenas com o modo de atualização habilitado.

Para a lista de Itabuna com filé de peito de frango congelado, presunto e
carne de porco, as buscas alternativas consideram termos como `filé peito
frango`, `presunto fatiado` e `bisteca suína`, mas validam a descrição antes
de usar qualquer cotação. Um quilo de carne de porco pode exigir duas
embalagens de um corte suíno quando cada pacote tiver menos de 1 kg; a
comparação mostra o corte e o peso que será comprado. A
[revisão do filé Seara](db/piloto_catalogo_carnes_itabuna_20261207.sql)
confirma a variante pelo GTIN, não pelo nome abreviado do cartão.
Se o portal exigir verificação humana, a coleta para sem confundir a
interrupção com falta de produto.

Para café sem subtipo, uma unidade significa uma embalagem comercial, sem
presumir peso. Para Melitta, o motor aceita uma observação ainda não
catalogada se a descrição confirmar café e marca e a embalagem tiver medida
e código comercial. A cotação continua restrita à cidade escolhida.

Em 07/12/2026, a [revisão por GTIN](db/piloto_catalogo_20261127.sql) vinculou 11
observações em Ilhéus e 12 em Itabuna no lote `20261127T173739Z-849cfac1`.
As 44 observações restantes não entram no cálculo. A revisão não altera
preços e pode ser reaplicada sem duplicar produtos ou substituir vínculos.

Com esse lote fixado em `LOTE_PRECOS`, compare **1 kg de arroz e 500 g de café**,
sem restringir marcas ou variantes, com deslocamento adicional de R$ 0:

| Cidade | Uma filial | Duas filiais |
| --- | --- | --- |
| Ilhéus | R$ 35,48 | R$ 35,37 (economia de R$ 0,11 antes do deslocamento) |
| Itabuna | Sem cobertura completa | R$ 32,38 |

Os valores são observações históricas de 27/11/2026, não ofertas atuais.
Acrescente 6 unidades de pão para verificar que o app identifica a lacuna
e deixa de recomendar uma cesta completa nas duas cidades.

## Aprendizagem e próximos passos

- [ID3](segunda_parada/id3.py): induz a árvore, separa exemplos por produto e
  calcula métricas. Os testes usam rótulos didáticos; falta avaliar com pares
  reais rotulados por pessoas, mantendo produtos inteiros fora do treino.
- [K-Means](segunda_parada/kmeans.py): agrupa filiais por índice de preço e
  cobertura dentro de uma cidade, usando a mesma embalagem como referência.
  Com três ou mais filiais e perfis distintos, a interface exibe essa análise
  separadamente. Os grupos não determinam a recomendação da cesta; ainda não
  há avaliação por categoria e semana nem série histórica para tirar conclusões.
- **Operação:** ampliar a revisão para outros produtos, manter uma coleta
  atualizada e definir hospedagem e credenciais de demonstração. O app local
  tem edição manual para comparar cestas mesmo quando o Gemini está indisponível.

## Credenciais da equipe

- **Gemini:** cada pessoa gera sua chave de desenvolvimento no
  [Google AI Studio](https://aistudio.google.com/docs/api-key).
  Para a demonstração, use uma chave separada, guardada apenas no servidor.
- **Neon:** não distribua a URL do proprietário (`neondb_owner`).
  Crie [papéis PostgreSQL com permissões limitadas](https://neon.com/docs/manage/roles):
  leitura para consulta, escrita necessária apenas para quem importa e
  administração reservada a quem aplica as migrações. Prefira logins separados
  por pessoa para revogar acessos individualmente.
- **Entrega:** se precisar entregar uma credencial, use um cofre de senhas
  com compartilhamento restrito aos destinatários autorizados. Não envie
  chaves nem o arquivo de configuração local por chat, e-mail ou Git. Se uma
  credencial for exposta, revogue a chave ou troque a senha e atualize a aplicação.
- **Deploy:** mantenha as credenciais como variáveis de ambiente do servidor
  FastAPI, não no Git nem em variáveis públicas do Vite. Esta entrega não
  publica o servidor.

## Executar o coletor

Com Python 3.11 ou mais recente, na raiz do repositório:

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
