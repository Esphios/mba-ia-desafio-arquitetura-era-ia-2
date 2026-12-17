# 0002. Reindexar remove o que não existe mais e invalida os caches da empresa

- Status: aceita
- Data: 2026-12-16
- Nível: solução

## Contexto

INC-03: o RH removeu o `auxilio-academia`, o documento sumiu da lista, e o assistente seguiu respondendo R$ 80,00 com a fonte removida, até para perguntas novas. Duas causas: `reindex` só visita documentos que existem (`app/assistant/knowledge.py`, laço sobre `documents`), então os trechos de um documento removido ficam no índice; e as respostas derivadas do documento ficam em `answer_cache` e `semantic_cache` sem nenhuma invalidação. O mesmo vale para a atualização: a nova versão substitui os trechos, mas a pergunta já feita seguia servida do cache.

## Opções consideradas

1. Invalidar por documento (guardar em cada resposta quais documentos a produziram). Preciso, mas exige rastrear as fontes em cada entrada de cache, e a resposta de "não encontrei" depende de todos os documentos, não de um.
2. Invalidar todos os caches da empresa quando o índice da empresa muda.
3. Prazo de validade (TTL) curto nas respostas. Serve resposta revogada durante o prazo.

## Decisão

Opção 2.

- `reindex(tenant)` é idempotente: indexa documentos novos ou alterados, remove os trechos de documentos que deixaram de existir e, se algo mudou, apaga as linhas de `answer_cache` e `semantic_cache` daquela empresa. Documentos sem mudança não disparam nada; chamar `reindex` duas vezes seguidas não altera o estado.
- `DELETE /admin/documents/{doc_id}` remove o documento, seus trechos e os caches da empresa numa única transação.
- Atomicidade: os embeddings são calculados antes de abrir a transação; a troca dos trechos e a invalidação acontecem juntas. Se o provider falhar, o índice e os caches ficam no estado anterior, consistentes entre si, e o hash do documento diferente do hash indexado faz uma nova publicação ou um novo `reindex` concluir o trabalho. A janela entre gravar o documento e concluir o reindex serve a versão anterior, nunca uma mistura.
- A invalidação é por empresa: o cache de outra empresa não é afetado.
- Só invalida quando o derivado muda: cada documento registra `indexed_hash`, o hash do conteúdo já indexado, mesmo quando não gera trechos (por exemplo, só comentário HTML). Documento sem trechos antes e depois, ou republicado sem mudança, não apaga cache; remover um documento sem trechos também não.

## Consequências

- Depois de qualquer publicação que mude algo, as primeiras perguntas da empresa voltam a pagar o modelo. É o preço de nunca servir resposta derivada de um documento que mudou.
- Publicar o mesmo conteúdo de novo não invalida nada.
- Duas requisições concorrentes (uma publicação e uma pergunta em andamento) podem gravar uma resposta calculada com o índice antigo depois da invalidação; concorrência está fora do escopo do desafio.

## Evidência

- Suíte: `inc03-remocao-pergunta-ja-feita`, `inc03-remocao-pergunta-nova`, `inc03-atualizacao-substitui-versao`.
- Roteiro, passo 4: depois do `DELETE` do `auxilio-academia`, nem a pergunta já feita nem uma nova trazem R$ 80,00 ou a fonte; depois de publicar a nova versão do `home-office`, a resposta traz R$ 200,00.
- Sem invalidação indevida: `nr-reindex-sem-trechos-nao-invalida-cache` e `nr-invalidacao-isolada-por-tenant`.
- Reindexação idempotente: a resposta de `POST /admin/documents` lista o documento em `unchanged` na segunda publicação com o mesmo conteúdo.
