# Plano do chatbot: comparar a cesta, não abrir chamados

## Resultado que o usuário precisa

Responder **onde a lista daquela pessoa custa menos**, entre as filiais com
preços comparáveis na cidade escolhida. Não existe um “mercado mais barato”
em geral: o resultado depende da cesta, das marcas exigidas e da cobertura
do lote. Itabuna e Ilhéus são comparadas separadamente. Se o usuário pedir
as duas, calcular a mesma cesta para cada cidade, sem misturar lojas.

O [protótipo do LLM](../segunda_parada/chatbot.py) já interpreta mensagens em
português, mas hoje converte pedidos de preço em solicitações de coleta.
Essa não é a resposta principal. O [plano de coleta](plano-coleta.md) continua
útil para abastecer a base, não para definir o fluxo da conversa.

## Conversa e responsabilidades

1. **LLM interpreta.** Extrai itens, quantidades, unidade, cidade, orçamento,
   marcas e limite de lojas. Uma nova mensagem vira uma alteração explícita
   no estado. Não pede de novo o que já sabe e não inventa o que falta.
2. **Agente mantém o estado.** Guarda a lista e as restrições. “Só posso ir a
   um mercado” muda o limite; “agora são R$ 7 de deslocamento” muda o custo
   extra; nenhuma das duas mensagens refaz a coleta nem reinicia a cesta.
3. **Python calcula.** Consulta preços compatíveis, testa planos e calcula
   centavos e quantidades de embalagens inteiras. O LLM não improvisa preço,
   filial, total, economia ou substituição.
4. **Chatbot devolve o plano.** Mostra produto e marca, quantidade solicitada
   e comprada, filial, preço observado e subtotal; informa lote, data e
   fonte. Compara uma loja com duas, separando o subtotal de produtos do
   deslocamento. Se não houver cestas completas, mostra os itens faltantes
   por filial, sem ordenar totais parciais como se fossem comparáveis.

No exemplo “queria achar leite, feijão, macarrão e peito de frango em
Itabuna”, a intenção é **comparar a compra em Itabuna**, não abrir quatro
pedidos. A próxima pergunta é sobre as quantidades. Se o tipo de peito de
frango mudar o que pode ser comparado, esclarecer também (por exemplo, filé
congelado ou resfriado). **Orçamento não é obrigatório para informar o menor
preço**; ele passa a ser necessário para avaliar se a cesta cabe no limite.
Sem custo da segunda parada, mostrar a economia bruta e o valor de empate,
sem afirmar que a divisão compensa para aquele usuário.

Se um item não estiver na base, informar a lacuna. Pode-se mostrar uma
estimativa parcial claramente identificada, mas não declarar vencedor para
a cesta completa. Oferecer nova busca quando fizer sentido, sem transformar
uma falta de dados em outra intenção automaticamente.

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
| **2. Conversa conectada ao motor** | Reaproveitar Ollama e trocar a intenção principal de “solicitar busca” por “montar ou atualizar cesta”. O estado do agente é mantido pelo código. | O exemplo do usuário leva a esclarecer quantidades ou a mostrar o cálculo. Alterar só o limite de lojas ou a taxa muda o resultado sem perder as demais condições. |
| **3. Trocas para caber no orçamento** | Fixar as marcas obrigatórias. Quando houver marca preferida que possa ser trocada, a busca em largura testa primeiro zero trocas, depois uma, depois duas, reotimizando o plano em cada alternativa. | A primeira alternativa que cabe no orçamento usa o menor número de trocas. Se não houver solução, informar a lacuna. Item sem preferência prévia não conta como troca. |
| **4. Base auditada e consultas reais** | Ler do Neon só observações elegíveis por cidade e lote. A coleta fica separada da resposta e só entra no cálculo após revisão. | Cada linha de compra é rastreável. O sistema apresenta cobertura parcial quando não consegue fechar a lista e identifica a origem real ou simulada. |
| **5. Aprendizagem** | ID3 para correspondência de descrições sem GTIN, com pares rotulados e produtos de teste separados. K-Means por categoria e semana para demonstração e, se houver histórico suficiente, análise dos perfis reais. | Não usar ID3 ou K-Means para preencher preços ausentes. Separar demonstração com dados simulados de conclusões sobre lojas reais. |

No primeiro motor, cada item usa **uma filial e uma opção de embalagem por
plano**. Quantidades maiores usam múltiplas unidades dessa embalagem. Misturar
tamanhos ou repartir o mesmo item entre filiais pode ser avaliado depois;
a comparação inicial deve declarar essa restrição.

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

Referência: [Materiais de Inteligência Artificial 2026.2](https://sites.google.com/site/alvarodegas/degas-home-page/acad%C3%AAmico/disciplinas/2026-2/26_2_ia).
