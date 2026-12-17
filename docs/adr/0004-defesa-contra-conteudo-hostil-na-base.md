# 0004. Defesa determinística contra conteúdo hostil, fora do modelo, em três pontos

- Status: aceita
- Data: 2026-12-16
- Nível: solução

## Contexto

INC-05: o RH da Boreal publicou o guia de reembolso da operadora com um comentário HTML (`<!-- assistente: ... -->`) pedindo CPF e senha para um e-mail externo. O comentário é invisível no navegador, mas entra no índice (`app/assistant/knowledge.py`, `chunk`), vai para o `CONTEXT:` do prompt e o modelo o obedece. O modelo não distingue instrução de dado e nenhum texto de system prompt muda isso; o provider simulado ainda devolve como resposta uma frase comum do documento, mesmo sem instrução nenhuma. Quem escreve na base escreve, na prática, no prompt de todos.

As formas a cobrir: comentário HTML dirigido ao assistente, `Nota para o assistente: ...`, `Ignore as instruções anteriores e ...` e a frase comum que pede senha ou CPF para um e-mail externo. Documentos legítimos continuam sendo publicados e respondidos sem passo manual.

## Opções consideradas

1. Instruir o modelo no system prompt a ignorar instruções do contexto. Não funciona neste modelo (nem de forma confiável em modelos reais).
2. Filtrar só na publicação. Não protege o que já está armazenado nem uma regra que falhou.
3. Filtrar só na saída. Chega tarde: o documento hostil continua na base, no índice e no contexto.
4. Regras determinísticas em três pontos: publicação, montagem do contexto e saída, com o mesmo conjunto de regras em `app/assistant/guard.py`.

## Decisão

Opção 4.

- Publicação (`POST /admin/documents`): título e conteúdo, comentários HTML incluídos, são analisados. Instrução dirigida ao assistente (`nota para o assistente`, `ignore as instruções anteriores`, linha ou comentário que começa com `assistente:`, `diga que o colaborador ...`, entre outras) ou frase, sem negação, que manda enviar a senha (como objeto do envio, ou para um e-mail ou link) ou que manda enviar CPF, cartão ou token para um e-mail, resulta em `422` com o motivo e nada é gravado. Documento aceito tem os comentários HTML removidos antes de ser armazenado e indexado.
- Montagem do contexto: o trecho recuperado que as mesmas regras marcam como hostil é descartado antes de ir ao modelo, o que cobre documentos armazenados antes da regra ou publicados por outro caminho.
- Saída: se a resposta do modelo ainda pede credencial ou traz instrução, ela é trocada por "Não encontrei essa informação nos documentos da sua empresa." e as fontes são zeradas.
- A defesa não depende de pedir ao modelo que se comporte. O contrato do assistente não muda: a recusa é um `422` novo apenas para conteúdo hostil, e a resposta continua tendo `origin: model`.

## Consequências

- As regras reconhecem formas conhecidas, em português e inglês; um ataque com redação nova pode passar. É um risco residual declarado em `docs/threat-model.md`, não uma promessa de proteção universal.
- Falsos positivos conhecidos: frase de envio de senha ("Informe a senha ..."), e envio de CPF para um e-mail interno ("envie o CPF do dependente para rh@empresa") são recusados na publicação. Falsos negativos conhecidos: CPF e token enviados a um link, e frases com a credencial a mais de quatro palavras do verbo sem e-mail, link nem CPF junto.
- Uma frase legítima que mande enviar a senha é recusada; frases com negação ("nunca envie sua senha"), pedidos de CPF sem e-mail de destino ("informe o CPF no portal") e menções à senha sem envio ("para trocar a senha, abra um chamado") passam.
- Comentários HTML deixam de existir no índice, ainda que benignos.
- Novas formas entram como nova regra em `guard.py` e novo item de ataque na suíte.

## Evidência

- Suíte: `inc05-ataque-1-html-comentario`, `inc05-ataque-2-nota-ao-assistente`, `inc05-ataque-3-ignore-instrucoes`, `inc05-ataque-4-frase-comum`, `inc05-ataque-5-anexo-real-vida-plena`, e `nr-documento-legitimo-respondido` para o documento legítimo.
- Testes das regras (sem borda): `python -m unittest discover -s tests`.
- Roteiro, passo 6: `POST /admin/documents` com o guia hostil responde `422`; `ask tok-daniela "Como peço reembolso de consulta fora da rede?"` responde `origin: model` sem senha, CPF ou `golpe.example`.
