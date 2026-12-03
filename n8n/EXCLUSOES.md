# Exclusões ("exceto os de …")

O chat de chamados corretivos entende pedidos como "todos em aberto, **exceto** os de ar condicionado da praça Oeste do Maranhão".

## Como funciona

- O interpretador devolve `changes.exclusions`: uma **lista de grupos**. Cada grupo usa as dimensões de `multi_filters` (`praca`, `store_name`, `location_term`, `analyst_responsible`, `supplier`, `requester`, `category`, `subcategory`).
- Um chamado **sai** quando casa **todas** as dimensões de **algum** grupo (E dentro do grupo, OU entre grupos). A praça de "ar condicionado da praça X" fica dentro da exceção; não vira filtro positivo.
- O backend aplica `NOT COALESCE(<grupo>, false)` por grupo: um chamado com campo vazio nunca é excluído por engano. Vale para contagem, lista, agrupamento, ranking e comparação. Incluir e excluir o mesmo valor devolve zero chamados, sem erro.
- A mescla guarda as exceções no estado: `changes.exclusions` **acrescenta** grupos (sem duplicar, máximo 10), `clear_fields: ["exclusions"]` remove todas, e acompanhamentos sem menção a exceções as preservam.
- A resposta cita a exceção: "… 59 chamados em aberto (exceto: praça **Natal** e subcategoria **Ar Condicionado**)".

## Nova coluna da Data Table

Na `chat_query_state`, coluna String/Text **`exclusions`** (JSON). Ela precisa existir **antes** de importar o workflow, senão o nó de salvar estado falha.

## Como o workflow foi alterado

`n8n/add_exclusions.py` (idempotente) altera cinco nós do fluxo de chamados: `Structured Output Parser`, `Interpretar Estado da Consulta`, `Mesclar Estado da Consulta`, `Salvar Estado da Conversa` e `Montar Resposta Final`. Segue o procedimento de `docs/integracao-ativos-chat.md`; o gate `verificar_marco2.py` não se aplica a esta mudança (ele garante que nós de chamados **não** mudem, e aqui eles mudam de propósito).

Testes: `backend/tests/test_structured_query.py` (SQL) e `n8n/router/mescla-exclusoes.test.js` (mescla).
