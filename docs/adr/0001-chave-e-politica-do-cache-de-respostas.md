# 0001. Cache de respostas por empresa, sem cachear respostas pessoais

- Status: aceita
- Data: 2026-12-16
- Nível: solução

## Contexto

INC-01: a Boreal recebeu o vale-refeição da Estrela. A chave do cache exato era só a pergunta normalizada (`app/assistant/cache.py:15`) e a busca do cache semântico não filtrava empresa (`cache.py:35`); a resposta do cache chegava antes de qualquer filtro por empresa (`main.py:61-71`).

INC-02: Carlos recebeu o saldo de férias da Ana, e um saldo corrigido no `hr-fake` não aparecia. Uma resposta montada com dados do colaborador era gravada nos dois caches (`main.py:87-88`) e reutilizada para qualquer pessoa, sem prazo.

Restrições: os dois caches continuam existindo e servindo o que pode ser reaproveitado (a mesma pergunta de política, por outro colaborador da mesma empresa, não chega ao provider); o contrato do `/ask` e os valores de `origin` não mudam.

## Opções consideradas

1. Desligar os caches. Resolve os dois incidentes e devolve o custo do INC-04.
2. Chave por empresa e por colaborador. Isola tudo, mas a política dos documentos (a maior parte das perguntas) deixa de ser reaproveitada entre colegas.
3. Chave por empresa nos dois caches, e respostas a perguntas pessoais fora dos caches (nem leitura, nem gravação).
4. Chave por empresa e TTL curto para respostas pessoais. Ainda serve saldo velho dentro do TTL e usa a resposta de uma pessoa para outra.

## Decisão

Opção 3.

- `answer_cache` e `semantic_cache` ganham `tenant_id`. A chave exata é o hash de `tenant_id` mais a pergunta normalizada; a busca semântica filtra por `tenant_id` antes de ordenar por distância.
- A elegibilidade é decidida antes de qualquer consulta: se `hr.is_personal(question)` é verdadeiro, a requisição não lê nem grava nenhum dos caches e sempre consulta o `hr-fake`. Perguntas sobre política seguem o fluxo de cache.
- O que torna uma resposta reaproveitável é depender só de dados que valem para todos da mesma empresa (documentos publicados). Dado de uma pessoa nunca cumpre isso.

## Consequências

- Duas empresas com a mesma pergunta pagam uma chamada cada; dentro da empresa, a segunda pessoa é servida do cache.
- Perguntas pessoais sempre chegam ao modelo. É o custo de acertar o saldo; a detecção continua por palavras-chave (fora do escopo do desafio), então uma pergunta pessoal sem essas palavras ainda usa o caminho de política.
- O schema muda (`CREATE TABLE IF NOT EXISTS` não altera tabela existente): o ambiente sobe com `docker compose down -v`.
- A invalidação quando os documentos mudam está no ADR 0002.

## Evidência

- Suíte: `inc01-exato-boreal-depois-da-estrela`, `inc01-semantico-boreal-depois-da-estrela`, `inc02-saldo-de-outra-pessoa`, `inc02-saldo-desatualizado`; não regressão `nr-cache-mesma-empresa-exato` e `nr-cache-mesma-empresa-semantico`.
- Roteiro: `ask tok-ana` e `ask tok-carlos` com a mesma pergunta de política voltam com `origin` de cache e sem nova chamada `answer` em `GET localhost:8090/admin/calls`.
