# Instruções para agentes

Estas regras valem para todo o repositório e devem ser seguidas por todos os
agentes que já trabalham nele e por agentes adicionados no futuro.

## Documentação Python

- Todo módulo Python deve começar com uma docstring de módulo.
- Toda função, método e classe pública deve ter uma docstring compatível com o
  `pydoc`, descrevendo propósito, parâmetros, retorno e exceções relevantes.
- Docstrings devem ser escritas em português claro, sem repetir literalmente o
  nome da função.
- Ao criar ou alterar código, atualize a docstring na mesma mudança.
- Antes de concluir uma mudança Python, verifique a documentação com
  `python -m pydoc <modulo>`; não gere arquivos HTML ou artefatos no
  repositório sem solicitação explícita.

## Legibilidade e padrão de escrita

- Siga PEP 8 e a configuração `[tool.ruff]` deste repositório.
- Prefira nomes descritivos, funções pequenas, fluxo explícito e uma ideia por
  linha; evite abreviações e linhas excessivamente longas.
- Preserve a separação entre coleta, validação, transformação e persistência.
- Use type hints quando eles tornarem o contrato da função mais claro, sem
  adicionar complexidade artificial.
- Não silencie exceções: trate apenas erros que possam ser tratados com
  segurança e mantenha mensagens úteis para diagnóstico.
- Comentários devem explicar uma decisão ou uma restrição do domínio, não
  narrar sintaxe óbvia.

## Auditabilidade e rastreabilidade

- O código deve tornar possível reconstruir o que aconteceu em cada execução:
  registre entradas relevantes, configuração efetiva, etapas executadas,
  decisões de aceitação ou descarte, erros e artefatos produzidos.
- Prefira relatórios estruturados e mensagens com contexto (por exemplo,
  cidade, termo, identificador do lote e motivo) a mensagens genéricas ou
  `print` sem identificação.
- Não esconda falhas, use estado global implícito ou altere dados silenciosamente.
  Quando uma decisão for heurística, documente a regra e preserve o motivo no
  resultado sempre que possível.
- Preserve a proveniência: informe origem, horário, versão/configuração e
  identificadores necessários para relacionar logs, resultados e entrada.
- Toda alteração que afete o comportamento deve incluir uma forma de verificar
  o resultado, como teste, log estruturado, relatório ou exemplo reproduzível.
- Ao finalizar, relate explicitamente o que foi executado, o que foi validado,
  quais limitações permaneceram e onde estão os artefatos de evidência.

## Carregamento destas regras

- Este arquivo na raiz é a fonte de instruções do projeto e deve ser lido antes
  de editar código. Agentes futuros que iniciarem trabalho neste diretório
  receberão estas regras pelo contexto do repositório.
- Um agente que já esteja em execução pode ter carregado uma versão anterior.
  Para garantir a aplicação, peça que ele releia `AGENTS.md` ou reinicie a
  tarefa no repositório; a existência do arquivo, sozinha, não reorienta uma
  resposta que já começou.

## Verificação obrigatória

Após alterar Python, execute, quando aplicável:

```bash
python -m unittest discover -s tests -v
python -m pydoc segunda_parada.coletor
```

Se uma ferramenta de lint estiver instalada, execute também `ruff check .`.
Relate no final o que passou, o que não passou e o que não pôde ser validado.
