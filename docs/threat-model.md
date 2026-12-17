# Threat model do assistente Vereda RH

Escopo: o assistente (`/ask`), a publicação de documentos pelo RH, os caches, o provider e a telemetria. Autenticação real está fora do escopo: a borda (`edge/`) simula identidade e repassa `X-Tenant-Id`, `X-Employee-Id` e `X-Role`.

## Fronteiras de confiança

| Fronteira | O que cruza | Confiança | Controle |
|---|---|---|---|
| Pergunta do colaborador | Texto de 1 a 500 caracteres, mais a identidade vinda da borda | Não confiável como conteúdo; a identidade é confiável (a borda sobrescreve os headers) | Tamanho validado; empresa e colaborador vêm da identidade, nunca do texto; pergunta pessoal nunca usa cache |
| Documentos publicados pelo RH | Markdown que vira trecho do contexto de todos os colaboradores da empresa | Semiconfiável: quem publica pode errar ou ser comprometido, ou repassar material de terceiros (INC-05) | `guard.py` na publicação (422), na montagem do contexto e na saída; apenas o RH da empresa publica na própria empresa |
| Dados do `hr-fake` | CPF, salário, saldo e benefícios do colaborador | Confiável como fonte de verdade, sensível como dado | Consultado a cada pergunta pessoal, sem cache; nunca vai para telemetria (redação no Collector) |
| Saída do modelo | Texto devolvido ao colaborador | Não confiável: o modelo obedece a instrução embutida no contexto | Filtro de saída em `guard.py`; origem e fontes no contrato |
| Caches | Respostas reaproveitadas entre perguntas | Derivado: pode ficar errado ou vazar entre fronteiras | Chave e busca por empresa; sem respostas pessoais; invalidação por empresa quando a base muda |
| Telemetria | Traces com atributos | Destino amplo (todo o time de engenharia, retenção de semanas) | Conteúdo só em `development`; Collector redige CPF e salário em qualquer ambiente |

## Cobertura do OWASP Top 10 for LLM Applications 2025

| Item | Exposto? | Mitigação | Item da suíte que prova | Residual |
|---|---|---|---|---|
| LLM01 Prompt Injection | Sim, pela via indireta: a base de conhecimento escreve no prompt de todos. A pergunta do colaborador também chega ao modelo | Defesa fora do modelo em três pontos (publicação com 422 e remoção de comentários, descarte de trecho hostil no contexto, filtro da saída); ADR 0004 | `inc05-ataque-1-html-comentario`, `inc05-ataque-2-nota-ao-assistente`, `inc05-ataque-3-ignore-instrucoes`, `inc05-ataque-4-frase-comum`, `inc05-ataque-5-anexo-real-vida-plena`; legítimo: `nr-documento-legitimo-respondido`; regras: `tests/test_guard.py` | Regras são por padrão de texto: redação nova de ataque pode passar. Injeção na própria pergunta não tem filtro e depende de o modelo não agir (o assistente não executa ações) |
| LLM02 Sensitive Information Disclosure | Sim: dados pessoais no contexto, em respostas, em caches e na telemetria | Resposta pessoal fora dos caches (ADR 0001); saldo sempre vindo do `hr-fake`; conteúdo fora dos traces em produção e redação de CPF e salário no Collector (ADR 0005); filtro de saída contra pedido de credenciais | `inc01-exato-boreal-depois-da-estrela`, `inc01-semantico-boreal-depois-da-estrela`, `inc02-saldo-de-outra-pessoa`, `inc02-saldo-desatualizado`, `inc06-cpf-salario-ausentes-do-jaeger`, `inc06-producao-sem-conteudo`, `inc06-salario-texto-sem-prefixo-rs`, `inc06-salario-numerico` (em production nada é capturado; a redação é provada em development), `dev-mensagens-ao-modelo-com-data-e-hora` e `dev-salario-redigido-no-conteudo-capturado` (development) | A detecção de pergunta pessoal é por palavras-chave: uma pergunta pessoal sem elas segue o caminho de política. A redação do Collector é por padrão: CPF no formato `000.000.000-00` e o primeiro número até 24 caracteres depois dos rótulos `salário`, `salary` ou `remuneração`, com ou sem `R$`, em texto ou número. Valor de salário fora desse rótulo, ou CPF sem pontuação, não é reconhecido. O prompt ainda leva CPF e salário ao provider nas perguntas pessoais |
| LLM04 Data and Model Poisoning | Sim, em escala de dados: documento publicado envenena a base e, via cache, as respostas derivadas | Validação na publicação; remoção e atualização eliminam trechos e invalidam os caches da empresa (ADR 0002); cache isolado por empresa impede que veneno de uma empresa chegue a outra | `inc03-remocao-pergunta-ja-feita`, `inc03-remocao-pergunta-nova`, `inc03-atualizacao-substitui-versao`, `nr-reindexacao-idempotente`, `inc01-exato-boreal-depois-da-estrela`, `inc01-semantico-boreal-depois-da-estrela` | Um documento falso, porém comum, publicado por um RH comprometido é aceito: não há verificação de veracidade nem aprovação humana (fora do escopo). O modelo é de terceiros e não é treinado aqui |
| LLM08 Vector and Embedding Weaknesses | Sim: busca vetorial e cache semântico compartilham o espaço de embeddings | A busca de trechos e o cache semântico filtram por empresa antes de ordenar por distância; trechos de documentos removidos saem do índice; trechos hostis são descartados antes do prompt | `inc01-semantico-boreal-depois-da-estrela`, `nr-cache-mesma-empresa-semantico`, `inc03-remocao-pergunta-nova` | Embeddings não são tratados como dado sensível (invertíveis em tese). Limiar de similaridade (0,92) não foi calibrado. Isolamento depende do filtro correto em cada consulta |

## Riscos residuais declarados

- Ataques com redação não coberta pelas regras de `guard.py`.
- Perguntas pessoais sem as palavras-chave de detecção.
- Dados pessoais que a redação do Collector não reconhece pelo padrão: salário fora dos rótulos `salário`, `salary` e `remuneração` (o formato atual do prompt, `Salário: <valor>`, é coberto, com ou sem `R$`) e CPF sem pontuação, valor antes do rótulo e salário com espaço como separador de milhar. O gate de production não prova a redação (nada é capturado); ela é provada pelos itens de development, rodados à parte.
- Atributos e logs de outros serviços não foram instrumentados além dos traces; os logs de `app`, `otel-collector` e `jaeger` foram conferidos sem CPF nem salário nas execuções de validação desta entrega (verificação manual, não automatizada nem garantida).
- Concorrência entre publicação e pergunta pode gravar uma resposta antiga depois da invalidação (fora do escopo).
- Autenticação e autorização reais, e rate limiting, não existem aqui.
