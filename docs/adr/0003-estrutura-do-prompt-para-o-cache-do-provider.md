# 0003. Prefixo estável antes da data e hora no prompt

- Status: aceita
- Data: 2026-12-16
- Nível: software

## Contexto

INC-04: o custo diário subiu de US$ 1,59 para US$ 5,43 sem nenhum erro, a partir de 12/08 (`app/CHANGELOG.md`). A feature do dia passou a pôr `Data e hora atual: <timestamp>` na primeira linha do prompt de sistema (`app/assistant/prompt.py:66-68`). O cache de prompt do provider é por prefixo (mínimo de 1.024 tokens em comum com uma chamada dos últimos 5 minutos): um timestamp que muda a cada chamada, no começo, zera o aproveitamento. Medido na aplicação recebida: duas chamadas `answer` seguidas, `cached_tokens` 0 e 0, com ~1.650 tokens de entrada cada.

Restrição: o modelo continua recebendo a data e a hora atuais em toda chamada.

## Opções consideradas

1. Remover a data e a hora. Quebra a feature de 12/08.
2. Mover a data e a hora para o fim da mensagem de sistema, depois do manual estável.
3. Mover para a mensagem do usuário. Funciona, mas mistura contexto de ambiente com a pergunta e o contexto recuperado.

## Decisão

Opção 2. A mensagem de sistema começa com o manual (conteúdo estável, ~1.600 tokens) e termina com `Data e hora atual: <timestamp>`. Todo conteúdo variável (timestamp, pergunta, trechos) vem depois do prefixo estável.

## Consequências

- Da segunda chamada ao modelo em diante (dentro de 5 minutos), o manual é lido do cache do provider a 10% do preço.
- Quem editar o manual muda o prefixo; a mudança deve manter o conteúdo variável sempre no fim.
- O ganho só existe se o prefixo estável tiver pelo menos 1.024 tokens.

## Evidência

- Suíte: `inc04-prefixo-no-cache-do-provider` (segunda chamada `answer` com `cached_tokens >= 1024`) e, em `development`, `dev-mensagens-ao-modelo-com-data-e-hora` (a data e a hora seguem no trace).
- `curl -s "localhost:8090/admin/calls?last=10"` depois de duas perguntas que chegam ao modelo.
