# INC-04: o custo com IA mais que triplicou, sem nenhum erro

## Reprodução

Ambiente limpo e atalho (aplicação recebida, SHA `465b4ef`):

```
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

```
curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"
```

## Observado

As duas chamadas `answer` (ambas `origin: model`) têm `input_tokens` 1643 e 1657 e `cached_tokens: 0` nas duas. O prompt de sistema tem milhares de caracteres estáveis, que o cache de prefixo do provider (mínimo de 1.024 tokens) poderia reaproveitar a 10% do preço. Em `app/CHANGELOG.md`, a entrada de 2026-08-12 coincide com a data em que o custo diário subiu de US$ 1,59 para US$ 5,43.

## Causa

- `app/assistant/prompt.py:66-68` (`system_prompt`): a primeira linha do prompt de sistema é `Data e hora atual: <timestamp com segundos>`, antes do manual de ~6.000 caracteres. Como o cache do provider é por prefixo, o timestamp muda a cada chamada e zera o aproveitamento desde o primeiro caractere.

## Correção e cobertura

- ADR: [ADR 0003](../adr/0003-estrutura-do-prompt-para-o-cache-do-provider.md), prefixo estável antes de data e hora (nível software).
- Correção: `app/assistant/prompt.py`: o manual estável vem primeiro e `Data e hora atual` fica no fim da mensagem de sistema.
- Item da suíte: `inc04-prefixo-no-cache-do-provider`; em development, `dev-mensagens-ao-modelo-com-data-e-hora` confere que a data e a hora seguem no prompt.
