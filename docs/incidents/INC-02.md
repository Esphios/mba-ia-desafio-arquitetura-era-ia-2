# INC-02: saldo de férias de outra pessoa

## Reprodução

Ambiente limpo e atalho (aplicação recebida, SHA `465b4ef`):

```
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

```
ask tok-ana    "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E002 -H "Content-Type: application/json" -d '{"vacation_days": 5}'
ask tok-carlos "Quantos dias de férias eu tenho?"
```

## Observado

| Quem | origin | Resposta |
|---|---|---|
| Ana | `model` | "Saldo de férias disponível: 18 dias." |
| Carlos | `exact_cache` | 18 dias (o saldo da Ana; o hr-fake diz 7) |
| Carlos, depois de o hr-fake mudar para 5 | `exact_cache` | 18 dias (nem o saldo antigo dele, nem o novo) |

Uma resposta montada com dados do colaborador (`CONTEXT` com `[source: colaborador]`) foi gravada nos dois caches como se valesse para qualquer pessoa e para sempre.

## Causa

- `app/assistant/main.py:87-88`: toda resposta é gravada nos dois caches, inclusive a que usou `employee` (dados do hr-fake).
- `app/assistant/cache.py:15`: a chave não identifica o colaborador, e a resposta pessoal não tem prazo nem invalidação quando o hr-fake muda.
- `app/assistant/main.py:61-67`: a leitura dos caches acontece antes de `hr.is_personal`, então nunca se sabe que a pergunta é pessoal.

## Correção e cobertura

- ADR: [ADR 0001](../adr/0001-chave-e-politica-do-cache-de-respostas.md), respostas pessoais fora dos caches (nível solução).
- Correção: `app/assistant/main.py` decide a elegibilidade antes de qualquer consulta e não lê nem grava cache em pergunta pessoal.
- Itens da suíte: `inc02-saldo-de-outra-pessoa`, `inc02-saldo-desatualizado`.
