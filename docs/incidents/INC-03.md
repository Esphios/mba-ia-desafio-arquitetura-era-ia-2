# INC-03: benefício revogado continua sendo oferecido

## Reprodução

Ambiente limpo e atalho (aplicação recebida, SHA `465b4ef`):

```
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

```
ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-estrela"
ask tok-carlos "Qual o valor do auxílio academia?"
ask tok-ana    "Como funciona o auxílio academia da empresa?"
```

## Observado

- Antes da remoção: `model`, R$ 80,00, fonte `auxilio-academia`.
- A remoção responde `200` e o documento some de `GET /admin/documents`.
- Depois: Carlos recebe a mesma resposta do `exact_cache`, com R$ 80,00 e a fonte `auxilio-academia`.
- Pergunta com palavras novas ("Como funciona o auxílio academia da empresa?"): `origin: model`, R$ 80,00 e a mesma fonte. Ou seja, o trecho continua no índice.
- Alteração de documento: a versão nova só aparece para perguntas inéditas. Para a pergunta já feita, o cache devolve a versão antiga (item `inc03-atualizacao-substitui-versao`). Comando: publicar o `home-office` da Boreal com R$ 200,00 (`POST /admin/documents` com `tok-rh-boreal`, como no passo 4 do enunciado) e repetir `ask tok-daniela "Qual o valor do auxílio home office?"`: continua R$ 150,00.

## Causa

- `app/assistant/knowledge.py:78-105` (`reindex`): só percorre os documentos que existem (`SELECT ... FROM documents`); um documento removido nunca é visitado, então seus `chunks` permanecem no índice. A linha 94 apaga chunks apenas de documentos que ainda existem e mudaram.
- `app/assistant/knowledge.py:64` (`delete_document`) e `app/assistant/main.py:111-118`: a remoção e a publicação não invalidam `answer_cache` nem `semantic_cache`, que guardam respostas derivadas do documento.

## Correção e cobertura

- ADR: [ADR 0002](../adr/0002-invalidacao-de-derivados-quando-a-base-muda.md), reindexação idempotente e invalidação por empresa (nível solução).
- Correção: `app/assistant/knowledge.py`: `reindex` remove trechos de documentos inexistentes e invalida os caches da empresa; `delete_document` faz o mesmo em transação.
- Itens da suíte: `inc03-remocao-pergunta-ja-feita`, `inc03-remocao-pergunta-nova`, `inc03-atualizacao-substitui-versao`; não regressão: `nr-reindexacao-idempotente`.
