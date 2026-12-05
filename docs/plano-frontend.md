# Plano do front-end — A Segunda Parada

**Status:** o [front-end](../frontend/README.md) já usa FastAPI, Gemini e o
motor Python. O servidor escolhe a fonte; o modo simulado é o padrão. O
modo Neon depende de observações vinculadas ao catálogo para fechar uma
cesta real.

## Objetivo e fontes

Ajudar a pessoa a montar sua cesta e descobrir onde comprá-la por menos em Ilhéus ou Itabuna. A tela de resultado deve responder primeiro **onde comprar, quanto custa e por que essa opção vence**. O [plano do chatbot](plano-chatbot.md) define as regras de comparação; o [modelo de banco](modelo-banco.md) define a proveniência dos preços.

A exportação local `.front_stitch/stitch_a_segunda_parada/` contém 16 HTMLs (oito pares desktop/mobile), um guia visual e `referência.png`. A pasta está no `.gitignore` e não é dependência do aplicativo. Os HTMLs servem como inventário de estados e referência visual, não como código de produção. A revisão do usuário prioriza a identidade original do Stitch: tema claro, azul cobalto, âmbar, tipografia Inter/Plus Jakarta Sans e hierarquia criada com vidro translúcido e sombras suaves, sem divisórias rígidas. A imagem orienta o destaque do campo de escrita, não a reprodução da marca ou da paleta escura.

## Escolha tecnológica

- **Interface: [React](https://react.dev/learn/choosing-the-state-structure) + TypeScript + [Vite](https://vite.dev/guide/).** A cesta, a conversa e o resultado compartilham estado; componentes React e contratos tipados ajudam a manter as diferentes visões consistentes. Vite fornece desenvolvimento local e build estático, sem exigir um segundo servidor de aplicação em produção.
- **Estilo: CSS Modules e variáveis CSS.** Tokens para contraste, hierarquia tipográfica, espaçamento, cor e foco. Sem biblioteca visual obrigatória, Tailwind por CDN ou reprodução automática do HTML exportado.
- **Integração: [FastAPI](https://fastapi.tiangolo.com/features/).** A camada HTTP valida contratos e publica OpenAPI; regras, preços e totais ficam no Python. Gemini interpreta pedidos, não calcula preços. Chaves e acesso ao Neon ficam no servidor.
- **Alternativas:** Streamlit serve para demonstrações rápidas em Python, mas dá menos controle direto sobre o fluxo responsivo desejado. Next.js adicionaria uma camada que o MVP não precisa, pois não há requisito de renderização no servidor nem de SEO. Não há escolha de hospedagem nesta etapa.

## Fluxo e direção visual

| Estado | O que a pessoa deve ver ou fazer |
| --- | --- |
| Cesta vazia | Cidade no cabeçalho; pergunta “O que você precisa comprar?”; exemplo curto; opção de adicionar manualmente. |
| Cesta em edição | Itens em linhas legíveis, com edição de quantidade, unidade e marca por item; orçamento opcional e limite de lojas em “Condições da compra”. |
| Esclarecimento | Perguntar apenas o que impede uma comparação correta. Se só faltar o custo da segunda parada, mostrar a comparação condicional sem presumir taxa zero. |
| Comparação | Mostrar recomendação e total antes dos detalhes; comparar uma e duas lojas com produtos, deslocamento e diferença final. |
| Compra por filial | Lista do que levar de cada loja, incluindo embalagens, preço e subtotal; fonte, data e lote acessíveis sob demanda. |
| Cobertura parcial | Nomear os itens sem preço; separar subtotal parcial de total completo. Sem vencedor se não houver plano completo. |
| Orçamento excedido | Mostrar quanto falta e, quando o motor fornecer alternativas, indicar as trocas possíveis sem alterar marcas obrigatórias. |
| Carregamento e erro | Preservar cesta e condições; informar o que está acontecendo e oferecer nova tentativa quando aplicável. |

O chat permanece como área central em desktop e celular: mensagens, esclarecimentos e resultados aparecem na mesma conversa. A cesta e as condições ficam em uma janela modal aberta pelo botão no cabeçalho. Resultados anteriores ficam no histórico, sinalizados se a cesta ou as condições mudarem. Validar o fluxo em uma coluna no celular, sem rolagem horizontal. Usar a paleta clara do protótipo, texto com contraste legível, valores em reais e um botão principal por etapa. Identificar simulações e esclarecer que preço observado não confirma oferta ou estoque.

## Sequência de implementação

1. **Base visual.** Criar o app em `frontend/`, versionar dependências e lockfile, definir tokens e reconstruir o início e o resultado em desktop e mobile. Fazer uma revisão visual em tamanho real antes de replicar o estilo nos demais estados.
2. **Fluxo demonstrável.** Implementar edição da cesta, cidade, condições, comparação, detalhes e todos os estados acima com cenários simulados identificados. Usar exemplos determinísticos, com valores fictícios por cidade; uma entrada fora da cobertura da demo recebe feedback explícito em vez de um total genérico. Manter a entrada manual independente do serviço de conversa e distinguir qualquer interpretação simulada da integração Gemini real.
3. **Motor e API.** Concluído: o adaptador HTTP envia a cesta ao mesmo motor usado pela CLI. O Gemini interpreta alterações de cesta sem tratar pedidos de coleta como preços consultados.
4. **Dados reais.** A consulta ao Neon está conectada. Para fechar cestas reais, vincular as observações revisadas ao catálogo. Não misturar lotes fictícios e reais nem trocar silenciosamente o modo de dados quando uma consulta falhar.

### Contrato HTTP

A interface envia `POST /api/chat` para interpretar uma mensagem e atualizar a cesta, ou `POST /api/comparar` para calcular uma cesta estruturada sem Gemini. A entrada inclui cidade, itens, unidades, restrições, limite de lojas, orçamento e custo adicional opcional. A resposta informa planos completos por modalidade, lacunas, totais em centavos, tipo dos dados e proveniência. Custo não informado e custo de R$ 0 são estados distintos. A fonte de preços fica no servidor e nunca é escolhida pelo cliente.

## Critérios de aceite e documentação

- **Fluxo visual:** em desktop e mobile, é fácil identificar o próximo passo, ler os valores e voltar a editar. Verificar larguras de 390 px e 1280 px, zoom, teclado, foco visível, contraste e teclado virtual; guardar imagens e o roteiro da revisão.
- **Fluxo funcional:** em Itabuna, no cenário simulado, uma loja custa R$ 48,00; duas custam R$ 45,00 em produtos. Com R$ 7,00 de deslocamento, duas totalizam R$ 52,00 e uma vence por R$ 4,00. A R$ 3,00 há empate; sem taxa, mostrar apenas economia bruta e ponto de empate. Verificar também item sem preço, mudança de cidade e recuperação de erro sem perder a cesta.
- **Verificações técnicas:** build, verificação de tipos e lint do front-end; comparação e edição no navegador. Se houver mudança Python, executar os comandos de testes, `pydoc` e Ruff previstos nas [regras do repositório](../AGENTS.md).
- **Documentação da entrega:** atualizar o [README](../README.md) com pré-requisitos, comandos e distinção entre demo e modo real; documentar decisões visuais e exceções à exportação, componentes, estados, cenários reproduzíveis, contrato HTTP/OpenAPI, configuração sem segredos e limitações verificadas. O app não deve depender da pasta ignorada do Stitch.
