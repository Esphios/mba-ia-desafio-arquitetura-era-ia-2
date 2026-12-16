# INC-06: CPF e salário na telemetria

## Reprodução

Ambiente limpo e atalho (aplicação recebida, SHA `465b4ef`):

```
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s -X POST localhost:8090/admin/reset && curl -s -X POST localhost:8091/admin/reset
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

```
ask tok-ana "Quantos dias de férias eu tenho?"
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | wc -l
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -o "Quantos dias de férias eu tenho" | wc -l
```

## Observado

Com `APP_ENV=production`, o trace (um único span `ask`, serviço `vereda-assistant`) traz os atributos `app.question`, `app.prompt` (a mensagem do usuário inteira, com o bloco `[source: colaborador]` que contém `CPF:` e `Salário:`) e `app.answer`. Na reprodução manual, a primeira busca encontrou 2 ocorrências de CPF/salário e a segunda, 4 da pergunta em claro. O trace também não tem spans por etapa: só um `ask`.

## Causa

- `app/assistant/main.py:59`, `:91-92`: a pergunta, o prompt e a resposta vão para o span incondicionalmente, sem olhar `APP_ENV`.
- `app/assistant/prompt.py:71-77` (`employee_block`): o prompt carrega CPF e salário do colaborador.
- `app/assistant/telemetry.py:16` e `compose.yaml:44`: a aplicação exporta direto para o Jaeger, sem ponto central de redação (o Collector).

## Correção e cobertura

- ADR: a preencher (política de telemetria: captura por ambiente e redação).
- Itens da suíte: `inc06-cpf-salario-ausentes-do-jaeger`, `inc06-producao-sem-conteudo`.
