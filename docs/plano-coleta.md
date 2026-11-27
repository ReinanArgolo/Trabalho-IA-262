# Lista de produtos e pedidos de coleta

> A coleta abastece o [plano principal do chatbot](plano-chatbot.md). A resposta
> ao usuário é a comparação da cesta; pedidos de coleta são um fluxo de apoio.

Este é o plano de coleta do piloto em Ilhéus e Itabuna, não o catálogo
auditado de embalagens. A lista define **o que procurar**; não confirma que
uma filial vende o item, que o preço está vigente ou que o resultado já está
apto para comparar cestas.

## Lista inicial

As referências abaixo são o ponto de partida da busca, não tamanhos obrigatórios
para toda compra. Quando a pessoa exigir uma marca, variante ou embalagem,
a busca deve preservar essa restrição. Não cadastrar GTINs ou marcas sem
observação e revisão.

| Produto | Variante de referência | Embalagem | Busca inicial no portal |
|---|---|---:|---|
| Arroz | Branco, tipo 1 | 1 kg | `arroz branco tipo 1 1kg` |
| Feijão | Carioca, tipo 1 | 1 kg | `feijão carioca tipo 1 1kg` |
| Leite | Integral UHT | 1 L | `leite integral UHT 1l` |
| Café | Torrado e moído, tradicional | 500 g | `café tradicional torrado moído 500g` |
| Açúcar | Cristal | 1 kg | `açúcar cristal 1kg` |
| Óleo | De soja | 900 mL | `óleo de soja 900ml` |
| Macarrão | Espaguete de sêmola | 500 g | `macarrão espaguete sêmola 500g` |
| Farinha de trigo | Sem fermento | 1 kg | `farinha de trigo sem fermento 1kg` |
| Flocão de milho | Flocos de milho pré-cozidos | 500 g | `flocão de milho 500g` |
| Sal | Refinado iodado | 1 kg | `sal refinado iodado 1kg` |
| Aveia | Em flocos finos | 170 g | `aveia flocos finos 170g` |
| Molho de tomate | Tradicional | 300 g | `molho de tomate tradicional 300g` |

Arroz, feijão, leite e café são a prioridade para testar o fluxo. Os demais
ampliam o piloto após conferir cobertura. Validar os termos em cada cidade:
o coletor atual lê só a primeira página; `sem_resultados` não prova que
o produto não existe na cidade. Se uma descrição devolver variantes misturadas,
ajustar o termo ou buscar pelo GTIN depois de identificar a embalagem.

## O que o chatbot faz diante de um pedido

O chatbot interpreta o pedido; o backend aplica as regras e decide se precisa
abrir uma solicitação. A conversa não executa comandos do coletor diretamente.

| Situação | Ação proposta |
|---|---|
| Pedido ambíguo, como “café da mesma marca”, sem marca anterior | Pedir a informação que falta. Não trocar a marca ou variante por conta própria. |
| Produto conhecido com observações revisadas e recentes na cidade | Usar o dado já disponível; informar filial, data e fonte. |
| Produto conhecido com cobertura parcial, sem observações ou com coleta fora da janela de atualização | Abrir um pedido de coleta para aquela cidade e restrição. Se houver preço antigo, exibir como histórico, não como preço atualizado. |
| Produto fora da lista, mas embalado e pesquisável com o coletor atual | Registrar pedido de novo produto para o grupo definir referência, termos e critérios de revisão. Depois, enfileirar a busca. |
| Pedido exige uma capacidade inexistente, como pesar hortifruti a granel, paginar além do que o coletor lê ou usar outra fonte | Registrar uma solicitação de implementação separada, com motivo e exemplo. Não prometer busca automática nem usar um substituto sem consultar a pessoa. |

A quantidade que a pessoa quer comprar é diferente do tamanho da embalagem.
Por exemplo, “2 kg de arroz” pode ser atendido com duas embalagens de 1 kg.
Uma mudança no orçamento ou no custo da segunda parada recalcula a cesta,
mas não abre outra coleta por si só.

## Contrato mínimo do pedido de coleta

- **Entrada:** identificador da solicitação, cidade (código IBGE), produto
  de referência e restrições explícitas de variante, embalagem, marca ou GTIN.
  Registrar o motivo: sem dados, cobertura parcial, atualização ou novo item.
- **Deduplicação:** se já houver pedido em andamento para a mesma cidade,
  produto e restrições normalizadas, retornar o mesmo identificador. Pedidos
  com marca obrigatória ou GTIN diferente não são equivalentes.
- **Execução:** o coletor existente recebe cidade e termo ou GTIN. Registrar
  horários, consulta efetiva e identificador do lote. A conversa pode seguir
  enquanto a coleta acontece, sem ficar aberta esperando o navegador.
- **Retorno:** distinguir `pendente`, `em_coleta`, `aguardando_revisao`,
  `disponivel`, `sem_resultados` e `falhou`. Cartões encontrados
  não liberam automaticamente um preço para a comparação: candidatos
  sem vínculo revisado ficam como `aguardando_revisao`. Resultados parciais
  informam o que foi confirmado e o que faltou.
- **Atualização:** definir a janela de reconsulta após observar a cobertura
  nas duas cidades. Guardar separadamente o horário de coleta e a referência
  da venda mostrada pelo portal; uma busca nova pode trazer uma venda antiga.

Exemplo: “Quero café tradicional de 500 g da marca X em Itabuna”. Se não houver
dados comparáveis para essa restrição, o chatbot registra a busca e responde:
“Solicitei uma busca por café da marca X em Itabuna. Ainda não tenho preço
confirmado para esse item”. Se a pessoa alterar só o orçamento, continua
acompanhando a mesma solicitação.

## Ordem das próximas entregas

1. Revisar a lista e os termos iniciais, sem cadastrar embalagens no Neon.
2. Prototipar a decisão do chatbot e o contrato dos pedidos. Testar com produto
   conhecido, busca repetida, cobertura parcial, item novo e capacidade ausente.
3. Ligar o pedido de busca ao coletor e conferir o retorno com um lote piloto.
   Uma melhoria que exige código continua em uma lista de trabalho da equipe.
4. Só então montar o catálogo auditado: validar município e filial, revisar
   embalagem e variante e vincular observações por GTIN exato quando disponível.
   Casos ambíguos ficam sem vínculo até revisão. Depois disso, calcular a cesta.

## Chatbot com LLM

Neste protótipo, o terminal é só o canal da conversa. O **LLM no Ollama**
interpreta mensagens em português e produz uma resposta estruturada com
intenção, município, produtos e restrições. O backend aplica as regras:
valida a cidade, recupera marca já informada e decide se registra ou
reaproveita uma solicitação. O modelo não recebe ferramentas para acessar
o banco, executar o coletor ou aplicar mudanças no código.

Com o serviço Ollama ativo, prepare o modelo (se ainda não estiver instalado)
e abra o chatbot:

```bash
ollama pull llama3
python -m segunda_parada.chatbot
```

O padrão é `llama3` em `http://127.0.0.1:11434`. Para escolher outro modelo
instalado ou apontar para um servidor Ollama da equipe, use `--modelo` ou
`--ollama-url` (também há `OLLAMA_MODEL` e `OLLAMA_HOST`). O serviço recebe
a mensagem e até seis turnos anteriores. Se for hospedá-lo, mantenha o
endpoint acessível ao backend, não como a interface pública do chatbot.
Para esta etapa não é necessário contratar uma API.

Experimente mensagens em linguagem natural:

```text
Em Itabuna, quero ver preços de arroz branco e café de 500 g da marca Pilão.
Pode procurar o café da mesma marca?
Me mostra os pedidos que já fiz.
Quero adicionar biscoito à lista.
Podemos buscar banana a granel em Ilhéus?
sair
```

A lista de nomes usada na extração está em
[`produtos_piloto.json`](../segunda_parada/produtos_piloto.json). O
[adaptador Ollama](../segunda_parada/llm.py) valida a estrutura antes de enviar
qualquer intenção ao [módulo de pedidos](../segunda_parada/pedidos.py). Uma
busca por GTIN só usa um código que apareça em mensagem do usuário; um código
gerado sem essa evidência é descartado e o ajuste fica no registro da sessão.

Por enquanto, os pedidos ficam na sessão. O registro JSONL em
`output/chatbot/` guarda modelo, mensagem, interpretação, decisão e resposta.
Não há leitura de preços, coleta disparada, persistência no Neon ou cálculo
de cestas. Para a próxima etapa, uma interface web pode reutilizar a mesma
camada de interpretação e decisão, enquanto o backend conecta a fila ao coletor.
