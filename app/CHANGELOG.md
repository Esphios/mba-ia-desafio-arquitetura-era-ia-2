# Changelog do assistente

## 2026-12-16
- Redação de salário no Collector por rótulo (com ou sem `R$`, texto ou número); reindexação não invalida caches quando o documento não gera trechos (`documents.indexed_hash`).
- Caches de resposta por empresa (exato e semântico); respostas a perguntas pessoais não entram nem saem do cache (INC-01, INC-02).
- Reindexação remove trechos de documentos removidos e invalida os caches da empresa; a remoção é transacional (INC-03).
- A data e a hora atuais passam para o fim da mensagem de sistema, depois do manual estável, para o cache de prompt do provider (INC-04).
- Defesa contra conteúdo hostil na base: recusa na publicação (422), descarte no contexto e filtro da saída (INC-05).
- Traces exportados ao OpenTelemetry Collector, com spans por etapa e atributos GenAI; conteúdo só em `APP_ENV=development`; CPF e salário redigidos no Collector (INC-06).

## 2026-08-12
- O assistente passa a receber a data e a hora atuais no início das instruções do modelo. Pedido do produto: responder perguntas que dependem do dia, como prazos de solicitação de férias.

## 2026-07-20
- Cache semântico de respostas no pgvector: perguntas parecidas reaproveitam uma resposta já gerada (similaridade mínima de 0,92). Objetivo: reduzir custo e tempo de resposta.

## 2026-07-01
- Cache exato de respostas: a mesma pergunta não chama o modelo de novo.

## 2026-06-10
- O RH de cada empresa publica e revoga documentos pelo painel (`/admin/documents`), com reindexação automática.

## 2026-05-15
- Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte.

## 2026-05-02
- Lançamento do assistente para as duas primeiras empresas clientes: Padaria Estrela e Metalúrgica Boreal.
