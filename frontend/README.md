# Front-end — A Segunda Parada

A interface React usa a API Python para montar a cesta pelo Gemini e exibir
os resultados do mesmo motor usado pelo terminal. Não há cálculo concorrente
de preços no navegador.

## Executar e validar

Siga os comandos no [README do projeto](../README.md#experimentar-o-front-end).
O Vite encaminha `/api` a `127.0.0.1:8000` em desenvolvimento e no preview.
O build de produção usa caminhos relativos e pode ser servido pelo FastAPI.
Para conferir a interface:

```bash
npm run --prefix frontend lint
npm run --prefix frontend build
```

Escolha Itabuna, use a sugestão **Uma ou duas lojas?** e envie a lista.
O cenário simulado deve retornar R$ 48,00 em uma loja e R$ 52,00 em duas
(R$ 45,00 de produtos mais R$ 7,00 de deslocamento). Em Ilhéus, o mesmo
cenário não tem preço de frango; a aplicação deve apontar a lacuna sem
recomendar um plano completo.

Para testar sem chave Gemini, preencha os itens no editor da cesta e use
**Mostrar comparação no chat**. O navegador não recebe nenhuma credencial e não escolhe
a fonte dos preços: ela é configurada no backend.

## Prévia na janela da cesta

O ícone da cesta abre a edição e a prévia sem substituir o chat. No desktop,
as áreas ficam lado a lado; no celular, a prévia vem antes dos itens. A janela
consulta a rota de comparação (sem Gemini) para a cesta atual e não altera o
histórico. **Mostrar comparação no chat** fecha a janela e insere o resultado
na conversa.

Quando o custo da segunda loja pode mudar a escolha, a prévia mostra os
subtotais e o valor de empate. Os atalhos de deslocamento são ilustrativos;
é possível digitar outro valor ou apagar o campo para voltar a deixar a taxa
em aberto. Não se assume custo zero. As capturas locais da validação estão em
`output/playwright/frontend-previa-cesta/` (ignorado pelo Git).
