# Chat de Chamados — QA v2, Exclusões e Economia em Produção — Design

**Data:** 2026-12-02
**Escopo:** fluxo de chat do n8n (`gLbok2Xvy09ciYIf`), ramo de chamados corretivos; endpoint `/chatbot/structured-query`; harness `qa/`
**Relacionados:** [roteamento em quatro domínios](2026-10-03-chat-roteamento-quatro-dominios-design.md), [QA Gentileza](../../../qa/README.md), os sete documentos em `n8n/` sobre a capacidade analítica da corretiva

## Objetivo

Hoje o usuário não consegue confiar no chat de chamados quando a pergunta foge do
simples: uma exclusão ("exceto…") é ignorada **sem aviso**, e não existe teste
automatizado que detecte isso. O objetivo deste ciclo, em três fases e nesta
ordem:

1. **Rede de segurança.** Um QA que de fato exercita o fluxo e mede o
   **resultado** (os chamados devolvidos), não o estado interno.
2. **Correções que a rede encontrar**, a começar por exclusões e por "avisar
   quando não der".
3. **Economia em produção**, só depois que a rede existir para provar que nada
   regrediu.

O comportamento não pode depender de "qual pergunta veio antes": a mesma
pergunta, no mesmo estado de dados, devolve o mesmo conjunto de chamados.

## Fora de escopo

| Item | Por quê |
|---|---|
| Reescrever o prompt de chamados do zero | A capacidade analítica (comparação, driver, seleção contextual) é a parte que responde bem. A Fase 3 **separa** o prompt, não o reescreve, e só com a suíte como árbitro. |
| Os domínios ativos, custos e preventiva | Têm prompts pequenos e o roteador já está testado. Entram na suíte só como smoke de não-regressão. |
| Trocar de modelo | Os testes rodam em modelo gratuito e a troca para o pago vem depois. A suíte vira o **teste de aceitação** dessa troca, mas a troca não faz parte deste ciclo. |
| Medir uso real em produção | Não há acesso ao banco de produção. A Fase 3 deixa o ponto de medição pronto. |

## Estado atual (medido em 2026-12-02)

### Reprodução dos casos do usuário

Ambiente local: n8n, backend e banco deste repositório; modelo `gemini-3.5-flash-lite`;
cada caso em **sessão nova**, uma execução cada (o modelo não é determinístico).

| Cenário | Resultado |
|---|---|
| "todos em aberto e em atendimento, **exceto** ar-condicionado da praça Oeste do Maranhão" | **Falha.** O "exceto" some: o bot devolveu só os chamados da praça (29 na hora do teste), o oposto do pedido. O modelo emitiu `multi_filters: {category: []}`, uma lista vazia que o backend ignora. No banco, "ar-condicionado" é **subcategoria** (`Climatização e Qualidade do Ar > Ar Condicionado`), não categoria. O resultado correto, hoje, é 160 chamados: base de 163, menos 3 que são ar-condicionado **e** da praça. |
| "em aberto e em atendimento com o fornecedor Jaefson" | Funciona (15 chamados). |
| O mesmo, depois de uma comparação de períodos | Funciona. A suspeita sobre a regra de comparação em `Mesclar Estado da Consulta` (linhas 133–143) **não se confirmou** nessa sequência. |
| Lista, "adicione a coluna fornecedor", "adicione também o analista", "e o requisitante?" | Funciona nos 4 turnos; colunas acumulam e filtros se mantêm. |

**Os dados mudam durante uma rodada.** O backend sincroniza com a Tape sozinho
(houve uma sincronização de 5.443 registros às 21:54, no meio dos testes; os 29
chamados da praça viraram 18). Por isso o oráculo e o replay rodam **ao vivo**,
logo após cada resposta, e números fixos nunca entram em cenário.

Um defeito que o usuário viu em conversa com histórico **não foi reproduzido**.
A matriz da Fase 1 existe, entre outras razões, para pegá-lo sem depender de
lembrança.

### A causa do caso de exclusão é de capacidade

- `MultiFilterSpec` (`backend/app/schemas/structured_query.py`) só expressa "OR
  dentro da dimensão, AND entre dimensões". Não há exclusão em nenhuma camada.
- O prompt de chamados não ensina o modelo a representar "exceto".
- `StructuredQueryState` usa `extra="allow"`: um campo desconhecido é aceito e
  descartado em silêncio. Junto com a lista vazia ignorada, nada falha alto.

### O QA atual não testa nada

- `qa/runner.py` é um esboço (`placeholder runner`): **não envia mensagem ao n8n e
  não compara estado**. Só executa o SQL do oráculo e marca "passou" se a consulta
  rodou. Um relatório verde dele não prova coisa alguma.
- Os 37 cenários têm 105 passos e **1.118 entradas** em `must_be_null` (cerca de
  10 por passo): cada passo fixa o estado interno inteiro, então mudanças
  inofensivas quebram o teste.
- A contagem é validada pelo "primeiro número do texto" da resposta.
- O cliente não envia o comprovante de acesso. Desde o roteamento por domínios o
  webhook recusa tudo sem `accessToken` e `allowedDomains`.
- O endpoint `/chatbot/structured-query` **não grava trace de QA**. Só o caminho
  antigo de SQL (`/chatbot/query`) chama `register_qa_trace`. O store é em memória,
  por processo.

### Contrato do webhook

```
{ action:"sendMessage", sessionId, chatInput, history, accessToken, allowedDomains,
  qaMode, qaRunId }
```

`accessToken` é gerado por `issue_query_token(session_id, user_id, domains)` em
`backend/app/services/asset_query_access.py` e **vale 180 s**, então precisa ser
gerado a cada mensagem. Com `qaMode=true`, a resposta traz `debug`
(`interpretation`, `previous_state`, `final_state`).

### Custo por turno de chamados

Nove execuções reais lidas do banco do n8n:

| | Tokens |
|---|---|
| Entrada | **24.077 a 24.596** |
| Saída | 95 a 309 |

A entrada é 99% do total. O prompt tem 85.660 caracteres e o schema de saída 15.783;
as partes dinâmicas (estado e pergunta) começam em **96%** do texto. As maiores
seções são `QUERY SHAPE` (32%), `VALIDAÇÃO FINAL` (10%), `SELEÇÃO CONTEXTUAL` (8%) e
`EXEMPLOS COMPLETOS` (6%). O ramo de ativos gasta ~1.770 tokens.

As 51 perguntas de usuário no banco de dev (01/10 a 13/11, em sua maioria testes do
próprio usuário) têm mediana de 34 caracteres e **nenhuma** usa comparação,
ranking ou referência contextual. É indício, não prova.

## Fase 1 — QA v2

Princípio: **o contrato é o resultado**, não o estado interno. Se o conjunto de
chamados devolvido é o correto, filtros vazados ou nomes internos diferentes não
importam; se está errado, o teste falha com a camada responsável.

### 1.1 Passo = intenção compacta

```json
{
  "id": "excecao-categoria-praca",
  "turns": [
    { "say": "quero todos os chamados em aberto e em atendimento, com exceção dos de <categoria> da praça <praça>",
      "expect": {
        "where":   { "status": ["Em Aberto", "Em atendimento"] },
        "exclude": [ { "category": ["<categoria>"], "praca": ["<praça>"] } ],
        "shape":   "list" } }
  ]
}
```

`expect` descreve o que a pergunta **significa**: `where` (filtros), `exclude`
(grupos de exclusão), `shape` (`count|list|group|ranking|comparison`) e, quando
relevante, `columns` e `forbid` (campos que não podem aparecer na consulta
executada). Cada turno tem umas cinco linhas, contra as ~40 do formato atual.

### 1.2 Oráculo independente

`qa/oracle.py` compila `expect` para SQL sobre `services` (e `tape_centers` para
loja), em código **separado** do backend. Mesma semântica de texto do domínio
(sem diferença de caixa e espaços; `supplier` por substring), mas nenhuma
importação de `structured_query.py`, para que um erro lá não se replique no
oráculo.

O oráculo roda ao vivo contra o banco de dev, então os dados podem mudar sem
quebrar cenários. Um cenário cujo oráculo devolve **zero linhas** é marcado
`vacuoso` e reprovado: sem isso, uma resposta vazia "passaria".

### 1.3 O que é comparado

O **conjunto de chamados que o backend devolve para o estado final da conversa**,
e não o texto da resposta.

- **Replay, sem mexer no workflow.** O `debug.final_state` de `qaMode` já traz o
  estado final. O harness o reenvia a `/chatbot/structured-query` com a mesma
  transformação do nó `Consultar Query Estruturada` (remove `session_id`, `intent`,
  `query_shape`, `response_format`, `comparison`, `selection_context`,
  `recent_periods` e `display_fields` do estado) e lê os chamados da resposta.
- **Conferência cruzada.** O `debug.structured_query` (que o n8n já devolve) traz
  `row_count` e `total_count` da execução real. Se o replay divergir desses números,
  o passo é marcado `replay_infiel` e reprovado, em vez de comparar um resultado que
  o n8n não viu. Isso garante que o replay reproduz o que o n8n recebeu.
- A Fase 1 não altera o workflow nem o backend, então não exige publicação.
- Listas truncadas por `list_limit` comparam o **total** exato e exigem que os
  chamados devolvidos pertençam ao conjunto do oráculo, na ordem de `sort_by`.
- Contagens, grupos e rankings comparam os números exatos.
- Camada de diagnóstico: se o resultado diverge, o relatório aponta se o desvio
  nasceu na **interpretação** (`debug.interpretation`), na **mescla**
  (`debug.final_state`) ou no **backend** (replay), comparando com o `expect`.

### 1.4 Cenários escritos à mão e gerados

- **À mão:** os casos do usuário, os de borda e os de fora de escopo. Valores
  citados que não existem no banco fazem o carregamento falhar com mensagem clara.
- **Gerados:** pools lidos do banco (`SELECT DISTINCT` de praça, categoria,
  fornecedor, status…) e modelos de frase; o gerador sorteia combinações com
  **semente fixa**. Assim a matriz nunca guarda valor defasado.

Propriedades verificadas:

| # | Propriedade |
|---|---|
| P1 | **Invariância de contexto:** a pergunta P dá o mesmo conjunto em sessão nova e depois de cada prefixo de um conjunto (comparação, agrupamento, seleção contextual, campo ausente, troca de praça). |
| P2 | **Frase e ordem:** variações de redação e de ordem das condições dão o mesmo conjunto. |
| P3 | **Colunas:** adicionar, remover ou trocar colunas (todas as que existem no banco) nunca muda o conjunto nem perde filtro. |
| P4 | **Exclusão:** resultado = base menos os excluídos, para exclusões simples e compostas, e contra o oráculo. |
| P5 | **Fora de escopo:** o fluxo devolve `clarification` e **não executa** consulta (trace vazio). Verificado por estrutura, não por texto. |
| P6 | **Tabela:** em N formas de pedir ("tabela", "me manda uma tabela", "em formato de planilha"), `response_format = table` e a saída contém tabela Markdown. |

### 1.5 Camadas e economia

| Camada | O que roda | Custo |
|---|---|---|
| **L0** | pytest do backend: estado pronto → SQL e resultado (exclusões, colunas, nulos). | sem modelo |
| **L1** | Mescla e roteador em Node com **interpretações gravadas**. O jsCode do nó `Mesclar Estado da Consulta` é extraído do export canônico `n8n/workflows/chat-om-publicado.json` e executado com um shim mínimo de `$input` e `$()` (o mesmo padrão de `n8n/router/domains.test.js`), **sem refatorar o nó**. Roda com `docker run --entrypoint node` sobre a imagem do n8n, com `./n8n` montado em `/n8n`. | sem modelo |
| **L2** | Smoke ao vivo, até 15 turnos curados (hoje cerca de 9). | 1 chamada por passo |
| **L3** | Matriz completa ao vivo, antes de integrar e a cada mudança de prompt ou modelo. | 1 chamada por passo |

- **Fixtures da mescla (L1):** turnos de execuções ao vivo que **passaram por inteiro** são
  exportados por `qa/export_fixtures.py` para `n8n/router/fixtures/mescla/` (interpretação,
  estado anterior e estado final). O teste em Node reexecuta o nó de mescla sobre elas sem
  chamar modelo. Uma fixture só vale se a mescla atual a reproduz; se o teste falhar logo
  depois da exportação, a captura não era fiel e a fixture é apagada. Só mensagens
  **sintéticas** viram fixture, nunca mensagens reais de usuários.
- **Repetição adaptativa:** cada passo roda 1 vez. Falhas rodam até 2 vezes mais e
  são classificadas como **estável** (falhou nas 3) ou **instável** (falhou em 1 ou
  2). Só instáveis indicam variação do modelo.
- **Modelo gratuito:** intervalo mínimo configurável entre chamadas, espera
  respeitando `Retry-After` em 429/503, e execução **retomável** (passos já
  concluídos na rodada são pulados).
- **Comprovante:** o cliente gera um `accessToken` por mensagem com
  `issue_query_token` e `allowedDomains` do cenário (padrão `chamados_corretiva`).
- **Teste do teste:** um cenário canário, feito para falhar, **precisa** falhar. Se
  o canário passar, a suíte inteira é considerada inválida. Isso impede a repetição
  do runner que não testava nada.
- **Relatório:** por cenário e por propriedade, com taxa de acerto, instáveis
  separados dos estáveis, camada do desvio e, quando medido, tokens por passo.

### 1.6 Linha de base

Antes de qualquer correção, a primeira rodada completa é guardada em
`qa/reports/` como linha de base. Todas as fases seguintes são comparadas a ela.

## Fase 2 — Correções

### 2.1 Exclusões

**Schema (backend e saída do interpretador).** Campo novo `exclusions`: lista de
grupos (máximo 10). Cada grupo tem as mesmas dimensões de `MultiFilterSpec`
(`praca`, `store_name`, `location_term`, `analyst_responsible`, `supplier`,
`requester`, `category`, `subcategory`), cada uma uma lista de valores, com
`extra="forbid"` e **ao menos uma dimensão**.

**Semântica.** Um chamado é excluído quando casa **todas** as dimensões de **algum**
grupo (OU dentro da dimensão, E entre dimensões do grupo, OU entre grupos).
"Exceto ar-condicionado da praça Oeste do Maranhão" é um grupo com duas condições:
sai só o que é ar-condicionado **e** dessa praça.

**SQL.** Para cada grupo, `NOT COALESCE(<predicado do grupo>, false)`, combinados com
E. O `COALESCE` impede que um `NULL` (praça ou categoria vazia) descarte o chamado
por engano. O predicado do grupo reutiliza `_text_values_predicate` e
`_location_values_predicate`, então `supplier` continua por substring e
"Não informado" continua casando `NULL`/vazio. Vale para contagem, lista,
agrupamento, ranking e para os itens de comparação (que herdam a base).

**n8n.** Campo `exclusions` no schema de saída e um bloco curto no prompt (o mesmo
estilo de "FILTROS MÚLTIPLOS"). A mescla persiste e normaliza `exclusions`, aceita
`clear_fields: ["exclusions"]`, e mantém as exclusões em acompanhamentos até serem
removidas ("agora inclua também os de ar-condicionado" as limpa). Requer a coluna nova
`exclusions` (String, JSON) na Data Table `chat_query_state`, criada antes de
importar o workflow, como foi com `recent_periods`. A resposta final cita a exceção
("…exceto chamados de <categoria> da praça <praça>").

**Contradição** (incluir e excluir o mesmo valor) não é erro: devolve zero chamados e
a resposta diz isso.

### 2.2 Avisar quando não der

- O interpretador ganha `unsupported_request: { kind, reason } | null`. Quando
  preenchido, a mescla força `intent = "clarification"` (intent já existente) e a
  resposta lista o que o chat sabe fazer.
- Uma **lista vazia** numa dimensão de `multi_filters` ou de `exclusions` passa a ser
  tratada como sintoma de que o modelo tentou e não conseguiu expressar o pedido: a
  mescla a descarta **e** registra o defeito em `debug`, e em `qaMode` isso reprova o
  passo.
- `extra="allow"` em `StructuredQueryState` passa a **registrar aviso** com os
  campos ignorados e a anotá-los no trace. Trocar para `forbid` só acontece depois
  da suíte verde, para não quebrar estados antigos salvos.
- Nenhuma regex de `Mesclar Estado da Consulta` é removida sem um teste falhando que a
  justifique, e nenhuma é acrescentada para "corrigir" um caso que um teste P1 não
  tenha mostrado.

### 2.3 Tabela

O prompt enumera frases literais ("mostre em tabela", "transforme em tabela",
"quero isso em tabela"). A propriedade P6 mede se pedidos naturais disparam
`table`. Se falhar, a regra é reescrita como critério semântico ("qualquer pedido de
apresentação tabular") em vez de lista de frases. Se passar, nada muda.

## Fase 3 — Economia em produção

A medição acima mostra que **só a entrada importa** e que a maior parte dela é regra
analítica que as perguntas simples não usam. Duas alavancas, nesta ordem:

### 3.1 Confirmar o cache de prefixo

O layout já favorece cache: 96% do prompt é idêntico a cada turno e o dinâmico vem
por último. **Não está verificado** se o cache do Gemini está agindo: o n8n não
registra tokens em cache. Verificação: consultar o consumo de tokens em cache no
painel do Google AI Studio durante uma rodada L2, ou uma chamada direta única à API
com `usageMetadata`. O resultado é registrado no relatório e decide se a alavanca já
está capturada. O percentual de desconto vem da tabela de preços vigente do
provedor, não deste spec.

### 3.2 Prompt enxuto com escalonamento pelo próprio modelo

- **Separação por conteúdo, não por título de seção.** Núcleo: intent, filtros,
  status, período, `multi_filters`, `exclusions`, `display_fields`, `response_format`
  e `query_shape` `count|list|group|ranking`, com as regras de limpar e herdar.
  Módulo analítico: comparação, drill-down, driver, `selection_context`.
- **Fluxo:** `Interpretar Consulta (enxuto)` → se `precisa_analise_completa` →
  `Interpretar Estado da Consulta` (completo, como hoje). A decisão é do modelo, com
  critérios no prompt enxuto, **não regex**. O estado, a mescla e a resposta
  continuam únicos.
- **Schema de saída enxuto**, sem `comparison` nem `selection_context`, além do campo
  de escalonamento.
- **Custo.** Sendo L o custo do enxuto e F o do completo, o turno médio custa
  `L + e·F` (e = taxa de escalonamento) e compensa quando `e < 1 − L/F`. Com L ≈ F/2,
  qualquer taxa abaixo de 50%. Escalonar custa uma chamada a mais de latência.
- **Critério de entrega.** O enxuto só entra se, na matriz completa, **não houver
  regressão** em relação à linha de base (zero falhas estáveis novas, instáveis sem
  aumento) e a medição de tokens por turno confirmar a economia. Meta a validar, não
  promessa: reduzir a entrada de um turno simples em pelo menos 40%. Se o enxuto não
  atingir isso, entrega-se só a alavanca 3.1.
- Com modelos gratuitos, menos tokens por turno também reduzem a pressão sobre o
  limite de requisições e de tokens por minuto.

## Execução

Sonnet implementa cada task; Opus revisa **por fase**, sobre o diff e com contexto
limpo, e também revisa o plano.

| Task | Conteúdo | Fase |
|---|---|---|
| T0 | Núcleo do QA: configuração, comprovante de acesso, cliente do n8n com ritmo, nova tentativa e retomada | 1 |
| T1 | Replay do estado final no backend e conferência cruzada com `debug.structured_query` | 1 |
| T2 | Oráculo independente, carregador de cenários, validação de vacuidade e julgamento por camada | 1 |
| T3 | Runner, relatório, repetição adaptativa e cenário canário | 1 |
| T4 | Camada L1: shim do nó de mescla, gravações e testes de regressão em Node | 1 |
| T5 | Cenários à mão, gerador por pools, propriedades P1–P6 e a **linha de base** | 1 |
| T6 | `exclusions` no backend, TDD em pytest (L0) | 2 |
| T7 | n8n: schema, prompt, mescla, Data Table, resposta | 2 |
| T8 | `unsupported_request`, listas vazias, aviso de campos ignorados, tabela se P6 falhar | 2 |
| T9 | Verificação de cache e medição de tokens | 3 |
| T10 | Prompt enxuto com escalonamento, comparado à linha de base | 3 |

**Planos.** Cada fase tem o seu plano de implementação. O plano da Fase 1 existe
primeiro. Os das Fases 2 e 3 são escritos depois da linha de base, porque a Fase 2
inclui o que a suíte encontrar e a Fase 3 depende de medição.

**Portões:** T5 conclui antes de T6. A revisão do Opus fecha cada fase antes da
seguinte. O resultado de cada task é comparado à linha de base, não a uma impressão.

## Critérios de sucesso

1. **O canário falha.** O runner chama o n8n de verdade e reprova o cenário feito
   para reprovar.
2. A linha de base completa está em `qa/reports/`.
3. O caso de exclusão do usuário devolve exatamente o conjunto do oráculo.
4. P1, P3, P4 e P5 sem falhas estáveis; instáveis abaixo de 5% dos passos.
5. Nenhum caso do usuário é ignorado em silêncio: o que o chat não faz, ele diz.
6. Fase 3: nenhuma regressão contra a linha de base e redução de tokens medida
   (meta de 40% nos turnos simples, a validar).

## Riscos e pendências

| Item | Tratamento |
|---|---|
| Publicação do workflow editado (Fases 2 e 3). | Procedimento já documentado em `docs/integracao-ativos-chat.md`: exportar, gerar com os scripts, rodar `verificar_fluxo.py` e `verificar_marco2.py`, `n8n import:workflow`, `n8n publish:workflow`, reiniciar e **conferir a flag `active` no SQLite** (copiando `database.sqlite`, `-wal` e `-shm`), e atualizar `chat-om-publicado.json`. Edições nos nós de chamados exigem um script de patch idempotente, no padrão dos `add_*.py`. |
| O export canônico (`chat-om-publicado.json`) e o workflow vivo podem divergir. | Antes de qualquer patch, exportar o vivo e comparar com o canônico. Medido em 2026-12-02: os nós `Interpretar Estado da Consulta`, `Mesclar Estado da Consulta`, `Montar Resposta Final` e `Structured Output Parser` são idênticos no canônico e no export não versionado `gLbok2Xvy09ciYIf.json`. |
| Variação do modelo gratuito. | Repetição adaptativa, relatório de instáveis e gravações para as camadas sem modelo. |
| Fixtures da mescla ficam obsoletas quando a mescla muda de propósito. | Esperado: o teste falha e mostra a diferença; atualize a fixture junto com a mudança (reexporte de uma rodada aprovada). A interpretação do modelo não é gravada, então trocar prompt ou modelo não invalida nada. |
| Amostra pequena de perguntas reais. | A Fase 3 só é entregue com a matriz como árbitro; a medição do uso real fica como entrada futura. |
| A Data Table ganha a coluna `exclusions`. | Criar antes de importar o workflow; documentar no `n8n/README.md`. |
| O `debug` de `qaMode` vem do nó `Montar Resposta Final`, do ramo de chamados. | Conferido: ele traz `interpretation`, `previous_state`, `final_state` e `structured_query` (`row_count`, `total_count`, `columns`). Os outros domínios não são cobertos pela Fase 1. |
| O replay depende de a transformação do nó `Consultar Query Estruturada` não mudar. | A conferência cruzada de `row_count` e `total_count` acusa a divergência (`replay_infiel`). |
