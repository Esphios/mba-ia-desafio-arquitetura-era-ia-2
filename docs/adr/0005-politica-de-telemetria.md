# 0005. Capturar conteúdo só em development e redigir dados pessoais no Collector

- Status: aceita
- Data: 2026-12-16
- Nível: solução

## Contexto

INC-06: CPF e salário apareciam nos traces de produção (`app.prompt`, `app.question`, `app.answer`), porque a aplicação enviava tudo direto ao Jaeger (`app/assistant/main.py:59,91-92`, `telemetry.py:16`). O suporte precisa ver o que o assistente recebeu; o DPO precisa que dado pessoal não fique espalhado. A aplicação também só produzia um span por requisição, sem mostrar em que etapa algo deu errado.

## Opções consideradas

1. Remover todo conteúdo dos traces em qualquer ambiente.
2. Capturar conteúdo sempre e confiar na redação na aplicação.
3. Capturar conteúdo conforme `APP_ENV` (nada em `production`) e redigir CPF e salário no OpenTelemetry Collector, última barreira antes do Jaeger.

## Decisão

Opção 3. Uma configuração única, `APP_ENV` (`production` por padrão, lida de `compose.yaml` e sobrescrevível pelo ambiente do host), decide a captura: em `production` nenhum atributo de conteúdo (pergunta, mensagens ao modelo, resposta) é criado; em `development` entram as mensagens `system` e `user` enviadas ao modelo (`gen_ai.input.messages`), a pergunta e a resposta. A aplicação exporta somente ao serviço `otel-collector`, que redige CPF e salário (processador `transform`, em atributos de span e de eventos) e só ele exporta ao Jaeger. O Collector é o serviço adicional permitido pelo enunciado; nenhum outro foi criado.

Cada requisição ao `/ask` gera spans por etapa: raiz `ask` (`app.tenant_id`, `app.origin`), `cache.lookup`, `retrieval.search` e `chat <modelo>`, este com `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` e `gen_ai.usage.cache_read.input_tokens`.

## Consequências

- Produção não tem conteúdo nos traces; investigar uma reclamação exige reproduzir em `development`.
- A redação no Collector protege também de conteúdo capturado por engano no futuro, mas é por padrão de texto: CPF no formato `000.000.000-00` e o primeiro número, até 24 caracteres depois dos rótulos `salário`, `salary` ou `remuneração` (com ou sem `R$`, texto ou número). Valor antes do rótulo ou com separador de espaço ("4 850,00") não é coberto; um formato ou rótulo novo exige nova regra.
- `development` mantém CPF e salário fora do Jaeger, mas o conteúdo das mensagens fica visível ao suporte.
- A captura de conteúdo não afeta o contrato do assistente.

## Evidência

- Suíte: `inc06-salario-texto-sem-prefixo-rs` e `inc06-salario-numerico` (em production só confirmam que nada vaza, pois nada é capturado; a prova de que a regra redige é feita em development por `dev-salario-redigido-no-conteudo-capturado`, que não faz parte do gate), `inc06-cpf-salario-ausentes-do-jaeger`, `inc06-producao-sem-conteudo` (production), `o02-spans-por-etapa-e-atributos-genai` e, com `--env development`, `dev-mensagens-ao-modelo-com-data-e-hora` e `dev-salario-redigido-no-conteudo-capturado`.
- `docker compose config` mostra `otel-collector` e `OTEL_EXPORTER_OTLP_ENDPOINT: http://otel-collector:4318` no `app`.
- Como subir cada ambiente: README, seção Como rodar.
