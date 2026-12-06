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
recomenda uma cesta parcial. Depois da remoção, compara o café. Cada turno usa
uma chamada ao Gemini, sem disparar coleta, e registra estado, interpretação,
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

## Usar preços reais no Neon

Configure `FONTE_PRECOS=neon` e `DATABASE_URL` no arquivo local do servidor.
Opcionalmente, fixe `LOTE_PRECOS` para reproduzir uma comparação. Sem essa
opção, a consulta usa o lote real mais recente da cidade por data de coleta.
O backend usa uma conexão de leitura e não dispara coleta durante o chat.

Só observações vinculadas ao catálogo entram no motor. A importação bruta não
faz esse vínculo automaticamente: o grupo precisa revisar as observações e
associá-las a `produto_embalagem_id`. Sem vínculo, os preços ficam fora do
cálculo e a cobertura parcial aparece no resultado. Não há fallback silencioso
para preços simulados no modo Neon.

## O que ainda falta

1. **Revisar e vincular os preços ao catálogo.** Na última verificação
   (04/12/2026), os lotes consultados tinham 37 observações sem vínculo em
   Ilhéus e 30 em Itabuna, sem ofertas elegíveis. Revise primeiro os produtos
   e filiais do piloto, associe as embalagens por GTIN exato quando houver
   confirmação e deixe casos ambíguos fora do cálculo.
2. **Validar o piloto com preços reais.** Fixe um lote revisado por cidade,
   monte uma cesta conferida à mão e compare o mesmo cenário no terminal e na
   interface web. Confira preço por embalagem, filial, fonte, data e itens
   faltantes. Até haver cobertura para uma cesta completa, não há recomendação
   real de mercado.
3. **Publicar o app para a demonstração.** Defina a hospedagem do FastAPI,
   publique o build do front-end com a API e configure as credenciais de
   demonstração no servidor, usando uma conexão Neon só de leitura.
4. **Aplicar os modelos nos dados reais revisados.** Os módulos de árvore de
   decisão (`segunda_parada.id3`) e clusterização (`segunda_parada.kmeans`)
   estão implementados e validados por testes unitários. Após a revisão do
   item 1, execute o treino do ID3 sobre os pares rotulados reais sem GTIN
   isolando produtos inteiros no teste; conclusões do K-Means sobre lojas reais
   dependem de observações de várias semanas.

## Etapas de aprendizagem (ID3 e K-Means)

- **Árvore de Decisão ID3 (`segunda_parada/id3.py`):** Implementa indução
  recursiva por entropia de Shannon e ganho de informação, extração de
  atributos discretos normalizando acentos para pares `(observação, item do
  catálogo)`, fallback determinístico para valores não vistos no treino,
  separação de treino/teste isolando produtos inteiros e métricas de avaliação
  (acurácia, precisão, revocação e F1).
- **Clusterização K-Means (`segunda_parada/kmeans.py`):** Extrai indicadores
  das filiais por cidade (`extrair_perfis_filiais` — índice de preço relativo e
  cobertura de produtos), normaliza as escalas via Min-Max e agrupa as lojas em
  $k$ clusters determinísticos (`agrupar_perfis_filiais`). Nenhum dos dois
  algoritmos substitui preços ausentes nem cria vínculos automáticos sem revisão.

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

