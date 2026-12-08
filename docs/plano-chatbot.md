# Plano do chatbot: comparar a cesta, não abrir chamados

## Resultado que o usuário precisa

Responder **onde a lista daquela pessoa custa menos**, entre as filiais com
preços comparáveis na cidade escolhida. Não existe um “mercado mais barato”
em geral: o resultado depende da cesta, das marcas exigidas e da cobertura
do lote. Itabuna e Ilhéus são comparadas separadamente. Se o usuário pedir
as duas, calcular a mesma cesta para cada cidade, sem misturar lojas.

O chatbot calcula a cesta com as observações disponíveis. No modo Neon com
atualizações habilitadas, a API usa o [fluxo de coleta](plano-coleta.md) como
apoio quando a comparação detecta itens sem oferta compatível.

## Conversa e responsabilidades

1. **Gemini interpreta a alteração.** Extrai itens, quantidades,
   unidade, cidade, orçamento, marcas e limite de lojas. Se faltar um dado
   necessário, faz uma pergunta em vez de inventar um valor.
2. **Agente mantém o estado.** Guarda a lista e as restrições. “Só posso ir a
   um mercado” muda o limite; “agora são R$ 7 de deslocamento” muda o custo
   extra; nenhuma reinicia a cesta nem repete uma busca que já está na fila
   ou dentro da janela de reconsulta.
3. **Python calcula.** Consulta preços compatíveis, testa planos e calcula
   centavos e quantidades de embalagens inteiras. O LLM não improvisa preço,
   filial, total, economia ou substituição.
4. **Python apresenta o resultado em português.** Usa a saída estruturada do
   motor, sem inferir valores ou preços. O chatbot mostra produto e
   marca, quantidade solicitada e comprada, filial, preço observado, subtotal,
   lote, data e fonte. Separa o custo dos produtos do deslocamento. Se não
   houver cestas completas, mostra os itens faltantes por filial, sem ordenar
   totais parciais como se fossem comparáveis.

No exemplo “queria achar leite, feijão, macarrão e peito de frango em
Itabuna”, a intenção é **comparar a compra em Itabuna**, não abrir quatro
pedidos. A próxima pergunta é sobre as quantidades. Se o tipo de peito de
frango mudar o que pode ser comparado, esclarecer também (por exemplo, filé
congelado ou resfriado). **Orçamento não é obrigatório para informar o menor
preço**; ele passa a ser necessário para avaliar se a cesta cabe no limite.
Sem custo da segunda parada, mostrar a economia bruta e o valor de empate,
sem afirmar que a divisão compensa para aquele usuário.

Se um item não estiver na base, informar a lacuna e enfileirar uma busca
quando as atualizações estiverem habilitadas. O front-end acompanha os
estados e recalcula com os resultados elegíveis. Não declarar vencedor para
a cesta completa enquanto faltar uma oferta compatível.

### Integração: um turno no LangGraph

O Gemini devolve somente a alteração estruturada da última mensagem. O
[grafo](../segunda_parada/sessao.py) aplica a alteração, valida o estado, pede
esclarecimento ou chama o motor. A resposta e os preços são formatados pelo
Python, sem segunda chamada ao Gemini. O modelo não executa SQL nem dispara
coleta.

O terminal mantém a cesta na sessão. A API recebe e devolve a cesta
estruturada a cada turno; a interface retém esse estado entre mensagens.
Edições manuais pulam a interpretação e usam os mesmos nós de validação e
cálculo. A fonte dos preços é escolhida no backend: cenário simulado ou lote
real catalogado no Neon.

O front-end também permite explorar grupos de filiais por índice de preço
de embalagens comparáveis e cobertura usando K-Means. Isso não muda o custo
da cesta. ID3 permanece para sugestão de correspondência na revisão, sem
aprovação automática de itens sem GTIN.

## Dados da primeira entrega

- **Primeiro, simulado e identificado:** duas lojas fictícias por município
  bastam para testar a comparação. Incluir o exemplo de quatro itens e um
  cenário independente com orçamento, marca obrigatória e troca permitida.
- **Depois, lote real:** até três filiais por cidade e cerca de 12 itens,
  começando pelos produtos que possam ser revisados. Incluir peito de frango
  no caso real se houver observações comparáveis; não ocultar sua ausência.
- Usar a mesma estrutura para real e simulado, mas nunca combinar os dois
  na mesma cesta. Para uma marca ou embalagem exata, priorizar GTIN igual;
  quando não houver, revisar categoria, variante, marca e quantidade.
- Para cada observação, preservar cidade e filial, embalagem, marca,
  variante, GTIN quando disponível, preço em centavos, lote, fonte e data.
  Preço por kg ou litro ajuda a comparar; o total paga embalagens inteiras.
  Dados do portal representam venda observada, não oferta ou estoque atual.
  Usar coleta automatizada somente com acesso autorizado; a carga a partir
  de observações próprias continua possível.

## Algoritmos e sequência de implementação

| Entrega | Implementação | Critério de aceite |
|---|---|---|
| **1. Motor de cesta** | Python com entrada estruturada e base simulada; busca de custo uniforme para uma ou duas filiais. Cada transição aloca um item inteiro a uma filial e soma o preço das embalagens necessárias; incluir a taxa uma vez ao entrar na segunda filial. | Conferir por enumeração de lojas, pares e atribuições de itens; não misturar municípios nem comparar total parcial com completo. |
| **2. Trocas para caber no orçamento** | Fixar as marcas obrigatórias. Quando houver marca preferida que possa ser trocada, a busca em largura testa primeiro zero trocas, depois uma, depois duas, reotimizando o plano em cada alternativa. | A primeira camada que cabe no orçamento usa o menor número de trocas. Se não houver solução, informar a lacuna. Item sem preferência prévia não conta como troca. |
| **3. Conversa conectada ao motor** | Trocar a intenção principal de “solicitar busca” por “montar ou atualizar cesta”. O Gemini descreve a alteração; o grafo mantém o estado e executa o cálculo. | Alterar só o limite de lojas ou a taxa recalcula sem perder as demais condições. A resposta deve conferir com o resultado registrado da ferramenta. |
| **4. Base auditada e consultas reais** | Ler observações do Neon por cidade e lote. Mostrar no chat apenas o plano completo ou o motivo de não conseguir calculá-lo. | Cada preço é rastreável. O chat aguarda a coleta e distingue ausência de preço compatível de falha de consulta. |
| **5. Aprendizagem** | ID3 para correspondência de descrições sem GTIN, com pares rotulados e produtos de teste separados. K-Means por categoria e semana para demonstração e, se houver histórico suficiente, análise dos perfis reais. | Não usar ID3 ou K-Means para preencher preços ausentes. Separar demonstração com dados simulados de conclusões sobre lojas reais. |

No primeiro motor, cada item usa **uma filial e uma opção de embalagem por
plano**. Quantidades maiores usam múltiplas unidades dessa embalagem. Misturar
tamanhos ou repartir o mesmo item entre filiais pode ser avaliado depois;
a comparação inicial deve declarar essa restrição.

## Plano de desenvolvimento do motor de decisão

Nesta etapa, a entrega é um motor Python testável, com entrada estruturada e
preços simulados. Não depende do chatbot, do LangGraph, do Gemini, do Neon
ou de uma nova coleta. A integração com a conversa vem depois que os totais
e as sugestões puderem ser conferidos sem um modelo de linguagem.

| Ordem | Trabalho | Como verificar |
|---|---|---|
| **1. Fixar entrada e base simulada** | Definir a cesta, as observações de preço e os dois cenários de referência da seção abaixo. Validar quantidade, unidade, cidade, limite de lojas e valores monetários. | A mesma entrada é reproduzível sem rede. Dados de outra cidade, lote ou tipo não entram no cálculo. |
| **2. Gerar opções de compra** | Filtrar as observações compatíveis por item: produto/variante, unidade e marca ou GTIN, quando exigido. Converter kg/g e L/mL e calcular quantas embalagens inteiras são necessárias. | Para 1,2 kg em pacotes de 500 g, o plano compra três pacotes e informa 1,5 kg. Se não houver opção para um item em certa filial, registrar a lacuna. |
| **3. Comparar filiais por custo uniforme** | Obter o melhor plano completo de uma filial e, se permitido, o melhor que use duas filiais de fato. Mostrar o custo de produtos, o deslocamento e o valor de empate. | Conferir cada ótimo por enumeração independente de filiais, pares e atribuições dos itens; reproduzir os totais da tabela simulada. |
| **4. Encontrar trocas mínimas por busca em largura** | Usar a comparação como cálculo de custo em cada alternativa. Alterar apenas preferências flexíveis e comparar os resultados dentro do orçamento. | Testar orçamento já atendido, uma troca suficiente, duas necessárias e orçamento impossível sem violar uma restrição. |
| **5. Fechar o contrato de saída** | Entregar resultados estruturados com compras por filial, totais, restrições preservadas, trocas e cobertura. Expor um exemplo local reproduzível sem LLM. | Os testes verificam os resultados e a origem dos preços. Uma cesta incompleta não recebe total de cesta completa nem é declarada vencedora. |

### Contrato entre a cesta e o motor

- **Entrada:** município, itens identificados com quantidade e unidade,
  variante e restrições de marca/GTIN, limite de uma ou duas filiais, taxa da
  segunda parada e orçamento opcional. Marca obrigatória não pode ser trocada;
  preferência flexível só pode ser relaxada pela busca de trocas. Marca não
  informada não é uma preferência. Os preços vêm de um lote e tipo explícitos.
- **Cálculo:** usar unidades-base inteiras (g, mL ou unidade) e centavos. A
  quantidade de pacotes é o arredondamento para cima de “quantidade solicitada
  ÷ tamanho do pacote”. O preço por unidade-base é informativo: o motor soma
  o preço dos pacotes efetivamente comprados.
- **Saída:** plano de uma filial, plano de duas quando permitido, ou motivo
  de indisponibilidade para cada modalidade. Cada opção completa contém itens,
  embalagens, filial, preços, fonte, data e lote; a saída também descreve lacunas,
  se o orçamento foi respeitado e quais preferências foram trocadas.

### Como cada busca funciona

**Custo uniforme — minimizar centavos.** Um estado representa o próximo item
da cesta e o conjunto de filiais já usadas. Uma ação escolhe uma das opções
compatíveis para aquele item e soma seu subtotal. A taxa de deslocamento entra
somente quando uma ação acrescenta a segunda filial. Com custos não negativos,
o primeiro plano completo retirado da fila de prioridade para a quantidade de
filiais buscada é ótimo. Usar desempate determinístico para reproduzir a saída.
Sem taxa informada, comparar subtotais e informar o valor de empate quando
houver uma economia bruta na compra dividida; não supor deslocamento grátis.
Um plano de duas filiais com taxa desconhecida não deve ser dado como
confirmado dentro do orçamento: informar seu subtotal e a margem para a taxa.

**Busca em largura — minimizar trocas.** A camada zero preserva todas as
preferências. Cada ação libera uma única preferência flexível para o mesmo
item, sem mudar variante, quantidade, GTIN obrigatório, cidade ou limite de
filiais. Para cada conjunto de preferências liberadas, recalcular o menor custo
por busca de custo uniforme. Avaliar toda a primeira camada viável e escolher
o menor custo entre as cestas que cabem no orçamento. Contar na saída as
trocas efetivas, não marcas escolhidas para itens sem preferência. Se não
houver solução, distinguir preço acima do orçamento de falta de cobertura.

A enumeração de conferência deve usar as mesmas **regras de elegibilidade**,
mas não a mesma fila ou a mesma rotina de busca. Guardar no resultado a
origem do lote e as condições efetivas para conferir os números e explicar
por que uma filial ou uma alternativa ficou fora.

## Primeiro teste de apresentação — valores simulados

Cesta em Itabuna: 2 L de leite, 1 kg de feijão, 500 g de macarrão e 1 kg de
filé de peito de frango congelado. A tabela mostra o **subtotal para a
quantidade pedida** (o leite é vendido em caixas de 1 L).

| Item | Mercado A (fictício) | Mercado B (fictício) |
|---|---:|---:|
| Leite | R$ 12 | R$ 14 |
| Feijão | R$ 9 | R$ 7 |
| Macarrão | R$ 5 | R$ 6 |
| Peito de frango | R$ 24 | R$ 21 |
| **Tudo em uma loja** | **R$ 50** | **R$ 48** |

Dividindo: leite e macarrão no A (R$ 17), feijão e frango no B (R$ 28).
Total de **R$ 45 antes do deslocamento**. Com R$ 3, empata com comprar tudo
no B. Com R$ 7, dividir custa R$ 52 e a melhor opção é o B por R$ 48.
Se faltar o preço do frango em ambas as lojas, não há vencedor para a
cesta completa, em vez de somar só leite, feijão e macarrão.

### Caso de verificação das trocas

Em uma única filial fictícia, suponha leite preferido por R$ 18, feijão
preferido por R$ 16 e café de marca obrigatória por R$ 20. As alternativas
compatíveis de leite e feijão custam R$ 13 e R$ 9. Sem trocar marcas, a cesta
custa R$ 54. Com orçamento de R$ 50, trocar só o feijão vence: R$ 47, em vez
de R$ 49 trocando só o leite. Com R$ 43 de orçamento, só trocar ambos resolve
(R$ 42). Com R$ 41, nenhuma troca permitida dá uma cesta viável. O café deve
permanecer fixo em todos os casos.

Referência: [Materiais de Inteligência Artificial 2026.2](https://sites.google.com/site/alvarodegas/degas-home-page/acad%C3%AAmico/disciplinas/2026-2/26_2_ia).
