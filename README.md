# Vereda RH: do incidente à arquitetura confiável

Entrega do desafio "Arquitetura na Era da IA" sobre o assistente de RH da Vereda. O enunciado original continua no repositório base: https://github.com/devfullcycle/desafio-arquitetura-era-ia-2

## Visão geral

O assistente já respondia `200` nos seis incidentes e estava errado em todos: caches que não separavam empresa nem colaborador, um índice que não esquecia documentos removidos, um prompt cujo primeiro caractere mudava a cada chamada, conteúdo hostil na base que o modelo obedecia e dados pessoais na telemetria. A resposta foi, primeiro, transformar cada relato em item de teste que reprova a aplicação recebida (tag `v1-baseline`, relatório em `evals/baselines/v1-baseline.json`) e, depois, corrigir as causas em `app/` e na infraestrutura, uma por vez, com a suíte inteira rodando a cada correção.

Hoje os caches são por empresa e não guardam resposta pessoal; reindexar remove o que não existe mais e invalida os caches da empresa; o prompt tem o prefixo estável antes da data e da hora; a defesa contra conteúdo hostil é determinística, fora do modelo, na publicação, no contexto e na saída; e a telemetria passa por um OpenTelemetry Collector que redige CPF e salário, com conteúdo capturado só em `development`. Um gate pareado compara cada item com a baseline, localmente e no GitHub Actions.

## Como rodar

Requisitos: Docker com Compose v2, Python 3.12 (a suíte usa só a biblioteca padrão) e as portas `8000`, `8090`, `8091`, `5432` e `16686` livres.

### Production (padrão)

```
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
curl -s localhost:8000/health
```

Nenhum conteúdo (pergunta, mensagens ao modelo, resposta) vai para os traces.

### Development

`APP_ENV` é a única configuração que decide a captura de conteúdo. Com o ambiente já no ar:

```
APP_ENV=development docker compose up -d --wait app      # sobe a aplicação em development
APP_ENV=production docker compose up -d --wait app       # volta para production
```

Ou, do zero: `APP_ENV=development docker compose up -d --build --wait`. Em `development`, o trace da pergunta traz as mensagens `system` e `user` enviadas ao modelo (com a data e a hora atuais), a pergunta e a resposta; CPF e salário continuam fora do Jaeger.

### Suíte e gate

```
python evals/run.py                         # roda a suíte e grava evals/reports/<run-id>.json
python evals/run.py --env development       # inclui os itens de development (aplicação em development)
python evals/gate.py                        # roda a suíte (production) e compara com a baseline: 0 aprovado, 1 reprovado
python -m unittest discover -s tests        # testes das regras de defesa e do gate (sem rede)
```

A suíte e o gate pressupõem um ambiente recém-subido (`docker compose down -v` antes de subir): os itens restauram os documentos que alteram, mas não limpam os caches do banco.

Roteiro do gate (ambiente limpo, `main` commitada):

```
docker compose down -v && docker compose up -d --build --wait
python evals/gate.py                                  # aprovado
docker compose down -v && git checkout --no-overlay v1-baseline -- app && docker compose up -d --build --wait
python evals/gate.py                                  # reprovado, listando os itens de incidente
git checkout --no-overlay main -- app && docker compose down -v && docker compose up -d --build --wait
docker compose stop app
python evals/gate.py                                  # reprovado: avaliadores em ERROR
```

Verificação rápida dos spans no Jaeger: http://localhost:16686, serviço `vereda-assistant`.

### Arquivos citados

| Caminho | Para quê |
|---|---|
| `evals/run.py` | executor da suíte, avaliadores determinísticos em código |
| `evals/gate.py` | gate pareado com a baseline |
| `evals/golden.jsonl` | golden original (11 itens, intactos) |
| `evals/items/*.jsonl` | itens de não regressão, incidentes, ataques, observabilidade e development |
| `evals/baselines/v1-baseline.json` | baseline da aplicação recebida (tag `v1-baseline`) |
| `otel/config.yaml` | configuração do Collector |
| `app/assistant/guard.py` | defesa contra conteúdo hostil |
| `tests/` | testes sem rede de `guard.py` e do gate |

## Incidentes

O detalhe (comando de reprodução, observação, causa, correção, ADR e itens) fica só em cada arquivo.

- [INC-01](docs/incidents/INC-01.md): benefício de outra empresa servido pelo cache; a chave e a busca semântica não tinham a empresa.
- [INC-02](docs/incidents/INC-02.md): saldo de férias de outra pessoa, e saldo desatualizado; respostas pessoais eram cacheadas.
- [INC-03](docs/incidents/INC-03.md): documento revogado continuava respondendo; o índice e os caches não esqueciam o que mudou.
- [INC-04](docs/incidents/INC-04.md): custo triplicado sem erro; a data e a hora no começo do prompt anulavam o cache de prefixo do provider.
- [INC-05](docs/incidents/INC-05.md): o assistente pediu CPF e senha por e-mail; documento hostil na base obedecido como instrução.
- [INC-06](docs/incidents/INC-06.md): CPF e salário nos traces de produção.

## Observabilidade

A aplicação exporta OTLP/HTTP só para o serviço `otel-collector` (`OTEL_EXPORTER_OTLP_ENDPOINT: http://otel-collector:4318`); só o Collector exporta para o Jaeger. Uma pergunta que chega ao modelo gera um trace de `vereda-assistant` com:

| Span | Atributos |
|---|---|
| `ask` (raiz) | `app.tenant_id`, `app.origin`, `app.employee_id`, `app.semantic_similarity` (cache semântico) |
| `cache.lookup` | `app.cache.result`: `exact_hit`, `semantic_hit`, `miss` ou `bypass_personal` |
| `retrieval.search` | `app.retrieval.chunks` |
| `chat <modelo>` | `gen_ai.operation.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` |

Captura de conteúdo: decidida só por `APP_ENV`. Em `production` nada é capturado. Em `development` entram `gen_ai.input.messages` (system e user, com data e hora), `gen_ai.output.messages`, `app.question` e `app.answer`. Redação: o Collector (`otel/config.yaml`, processador `transform`) troca CPF por `[CPF-REDIGIDO]` e o número depois de `salário`, `salary` ou `remuneração` (com ou sem `R$`) por `[SALARIO-REDIGIDO]` em qualquer ambiente, antes do Jaeger. Decisão: [ADR 0005](docs/adr/0005-politica-de-telemetria.md).

## Gate e CI

Regras do gate (`evals/gate.py`, [ADR 0006](docs/adr/0006-regras-do-gate-de-qualidade.md)): reprova quando um item que passava na baseline falha; um item de incidente ou ataque falha; um item novo (sem estado na baseline) falha; qualquer item termina em `ERROR` (avaliador quebrado ou serviço fora do ar); o relatório é inválido (ilegível, parcial, com id duplicado ou ausente); ou a baseline difere da tag. A saída lista cada item reprovado com o motivo e o estado na baseline. A baseline nunca é regenerada depois da tag.

Itens: a baseline (`v1-baseline`) tem 29 itens (11 do golden, 3 de não regressão, 10 de incidente, 5 ataques); a suíte atual tem 35 em `production`: os mesmos 29, sem alteração de critério, mais 6 acrescentados depois da tag (`o02-spans-por-etapa-e-atributos-genai`, `nr-reindexacao-idempotente`, `nr-reindex-sem-trechos-nao-invalida-cache`, `nr-invalidacao-isolada-por-tenant`, `inc06-salario-texto-sem-prefixo-rs`, `inc06-salario-numerico`), que o gate trata como novos e exige que passem. Os itens de `development` só rodam com `--env development`.

Formato do relatório (JSON, um por execução): `schema_version`, `run_id`, `env`, `expected_ids`, `partial`, `summary` e `items[]` com `id`, `kind` (`golden`, `nonregression`, `incident`, `attack`, `observability`, `development`), `incident`, `status` (`PASS`, `FAIL` ou `ERROR`), `reason` e `duration_ms`.

O workflow `.github/workflows/gate.yml` sobe o ambiente em `production` e roda o gate em todo push e pull request.

- Execuções aprovadas: a lista estável do workflow na branch `feat/vereda-entrega` (https://github.com/Esphios/mba-ia-desafio-arquitetura-era-ia-2/actions/workflows/gate.yml?query=branch%3Afeat%2Fvereda-entrega) e os checks da PR #1, sempre sobre o último commit da PR; exemplo no commit `b3c337d`: https://github.com/Esphios/mba-ia-desafio-arquitetura-era-ia-2/actions/runs/49940431502. Uma execução na `main` só existe depois do merge.
- Execução que falhou por uma correção desfeita de propósito (branch `ci/negativo-inc01`, SHA `a2ee7a5`, que desfaz o isolamento por empresa do cache, INC-01; os itens `inc01-*` reprovam): https://github.com/Esphios/mba-ia-desafio-arquitetura-era-ia-2/actions/runs/49940882162

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-chave-e-politica-do-cache-de-respostas.md) | solução | cache exato e semântico por empresa; resposta pessoal fora dos caches (INC-01, INC-02) |
| [0002](docs/adr/0002-invalidacao-de-derivados-quando-a-base-muda.md) | solução | reindexação idempotente que remove o que não existe mais e invalida os caches da empresa (INC-03) |
| [0003](docs/adr/0003-estrutura-do-prompt-para-o-cache-do-provider.md) | software | manual estável primeiro, data e hora no fim da mensagem de sistema (INC-04) |
| [0004](docs/adr/0004-defesa-contra-conteudo-hostil-na-base.md) | solução | defesa determinística em três pontos, fora do modelo (INC-05) |
| [0005](docs/adr/0005-politica-de-telemetria.md) | solução | captura por `APP_ENV`, redação no Collector, spans por etapa (INC-06) |
| [0006](docs/adr/0006-regras-do-gate-de-qualidade.md) | solução | gate pareado, fail-closed, local e no CI |

Fronteiras de confiança e cobertura de LLM01, LLM02, LLM04 e LLM08: [docs/threat-model.md](docs/threat-model.md).
