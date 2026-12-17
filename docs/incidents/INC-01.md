# INC-01: colaborador da Boreal recebeu o benefício de outra empresa

## Reprodução

Ambiente limpo e atalho (aplicação recebida, SHA `465b4ef`):

```
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

```
ask tok-ana    "Qual o valor do vale-refeição?"
ask tok-bruno  "qual é o valor do vale-refeição?"
ask tok-carlos "Qual o valor do vale-refeição?"
```

## Observado

| Quem | origin | Resposta |
|---|---|---|
| Ana (Estrela) | `model` | R$ 35,00, fonte `vale-refeicao` |
| Bruno (Boreal) | `semantic_cache` | a mesma resposta da Estrela, fonte `vale-refeicao` |
| Carlos (Estrela) | `exact_cache` | a mesma resposta |

A busca de trechos filtra por empresa e está correta: o vazamento acontece antes dela, nos caches. A resposta de Bruno não chegou ao modelo.

## Causa

- `app/assistant/cache.py:15` (`exact_key`): a chave do cache exato é o hash da pergunta normalizada; não entra a empresa.
- `app/assistant/cache.py:35` (`get_semantic`) e `:47` (`put_semantic`): a tabela `semantic_cache` não tem coluna de empresa e a busca vetorial não filtra por ela.
- `app/assistant/main.py:61-71`: os dois caches são consultados antes de qualquer filtro por empresa.

## Correção e cobertura

- ADR: [ADR 0001](../adr/0001-chave-e-politica-do-cache-de-respostas.md), cache por empresa nos dois caches (nível solução).
- Correção: Cada chave e cada busca semântica passam a incluir a empresa (`app/assistant/cache.py`).
- Itens da suíte: `inc01-exato-boreal-depois-da-estrela`, `inc01-semantico-boreal-depois-da-estrela`. Não regressão: `nr-cache-mesma-empresa-exato`, `nr-cache-mesma-empresa-semantico`.
