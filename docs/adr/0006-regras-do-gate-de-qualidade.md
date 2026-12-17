# 0006. Gate pareado com a baseline, fail-closed

- Status: aceita
- Data: 2026-12-16
- Nível: solução

## Contexto

Os seis incidentes responderam `200`: nenhum alerta de erro os acusou. Um gate do tipo "média acima de 0,80" não diz o que piorou e deixa um item crítico quebrar enquanto a média sobe. A decisão precisa acontecer onde a mudança entra (push e pull request) e um avaliador quebrado nunca pode parecer aprovação.

## Opções consideradas

1. Limiar de média de acertos. Esconde regressões individuais.
2. Exigir que todos os itens passem. Impede registrar o estado da aplicação recebida, em que os incidentes reprovam, e não protege o que já passava.
3. Comparar cada item com o mesmo item da baseline da aplicação recebida (`evals/baselines/v1-baseline.json`), com regras explícitas e fail-closed.

## Decisão

Opção 3. `python evals/gate.py` roda a suíte (`evals/run.py`) e compara o relatório com a baseline, item a item. Reprova (saída 1) quando:

- um item que passava na baseline não passa agora (regressão);
- um item de incidente ou de ataque não passa agora;
- um item acrescentado depois da tag (sem estado na baseline) não passa;
- qualquer item termina em `ERROR` (avaliador quebrado, serviço fora do ar, precondição não atendida);
- o relatório é inválido: ilegível, sem itens, parcial, com ids duplicados, com id esperado ou da baseline ausente, ou com status desconhecido;
- a baseline difere da registrada na tag `v1-baseline`.

A saída lista cada item com o motivo, o estado na baseline e o estado atual. A baseline nunca é regenerada na `main`. O workflow `.github/workflows/gate.yml` sobe o ambiente em `production` e roda o gate em todo push e pull request.

## Consequências

- Itens em que a baseline já falhava e que não são de incidente (nenhum hoje) podem continuar falhando sem reprovar; incidentes e ataques não.
- Item novo exige passar, sem estado anterior que o proteja de nascer quebrado.
- Itens de `development` (`--env development`) ficam fora do gate de produção e têm execução própria.
- A suíte pressupõe ambiente recém-subido (`docker compose down -v`); uma segunda execução sobre o mesmo banco falha por precondição e é reprovada, em vez de aprovar por engano.

## Evidência

- Reprova com o `app/` da tag e o compose atual, listando os itens de incidente; reprova com o serviço `app` parado (todos os itens em `ERROR`); aprova na `main`. Comandos: README, seção Como rodar.
- `python -m unittest discover -s tests` cobre regressão, incidente falhando, erro, item novo, id ausente ou duplicado e relatório inválido.
