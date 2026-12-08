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
| Produto fora da lista, mas pesquisável com o coletor atual | Enfileirar o termo específico e tentar alternativas sugeridas pelo Gemini só quando não houver oferta compatível. As restrições continuam valendo na busca e no cálculo. |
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
  com marca obrigatória ou GTIN diferente não são equivalentes. No piloto
  web, a deduplicação usa município e termo efetivo normalizado, com janela
  de seis horas após conclusão (dois minutos após falha).
- **Execução:** o coletor existente recebe cidade e termo ou GTIN. Registrar
  horários, consulta efetiva e identificador do lote. A conversa pode seguir
  enquanto a coleta acontece, sem ficar aberta esperando o navegador.
- **Retorno:** distinguir `pendente`, `em_coleta`, `aguardando_revisao`,
  `coletado`, `sem_resultados` e `falhou`. Cartões encontrados
  não liberam automaticamente um preço para a comparação: candidatos
  sem vínculo revisado ficam como `aguardando_revisao`. Resultados parciais
  informam o que foi vinculado e o que faltou. Mesmo um lote coletado ainda
  passa pelas restrições da cesta antes de aparecer como preço compatível.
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

## Fluxo opcional de pedidos

O chatbot padrão monta e compara a cesta, como descrito no
[README](../README.md#executar-o-chatbot). Para experimentar separadamente
a classificação de pedidos de coleta, use:

```bash
python -m segunda_parada.chatbot --pedidos
```

Nesse modo opcional, o Gemini interpreta intenções de busca e o backend
registra ou reaproveita a solicitação. O modelo não recebe acesso ao banco,
não dispara coleta e não modifica o código. A API do Google recebe a
mensagem, até seis turnos anteriores e os nomes dos produtos do piloto.
A chave é usada para autenticar e a conexão do Neon nunca é enviada ao modelo.

O [adaptador Gemini](../segunda_parada/llm.py) valida a estrutura antes de passar
ao [módulo de pedidos](../segunda_parada/pedidos.py). Um GTIN exato precisa
aparecer em mensagem do usuário. O registro JSONL em `output/chatbot/`
guarda modelo, mensagem, interpretação, decisão e resposta. Os pedidos
ficam na sessão; não representam preços observados nem coleta concluída.
