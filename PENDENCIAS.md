# Pendências do chat (chamados corretivos)

O que ficou para depois, com o contexto para retomar sem reler a conversa. Atualizado em
08/12/2026. Ao concluir um item, apague-o daqui (o histórico fica no git).

## Como o chat é testado e publicado (resumo)

- Os ajustes do workflow n8n são feitos por scripts em `n8n/add_*.py`, idempotentes, aplicados em
  cima de `n8n/workflows/chat-om-publicado.json`. A lógica determinística fica em
  `n8n/router/route.js` e `n8n/router/periodo.js` (fonte única, injetada nos nós pelos scripts).
- Testes: `docker compose run --rm --no-deps -T frontend node --test "/n8n/router/*.test.js"` e
  `.venv/Scripts/python.exe -m pytest backend/tests -q`.
- Publicar: `docker compose up -d --build backend`; `docker cp` + `n8n import:workflow` +
  `n8n publish:workflow --id=gLbok2Xvy09ciYIf` + `docker restart n8n`; conferir `active` e
  `activeVersionId = versionId` no SQLite do n8n (passo a passo em
  `docs/integracao-ativos-chat.md`). Colunas novas na Data Table `chat_query_state` precisam
  existir **antes** do import.
- O n8n que o app usa é o Docker local (`http://n8n:5678`). Se existir um n8n de produção em
  outra máquina, o mesmo procedimento vale lá; este repositório não diz onde ele fica.

## 1. "Quantos chamados atrasados?" (SLA)

**Hoje:** o chat responde "não tenho prazo nem SLA", mas a base tem `services.sla_late` (valor
`Atrasado` em 1.189 de 5.494 chamados). O aviso não é verdadeiro.

**Já pronto:** o backend filtra por `sla_late` (`true` = só atrasados, `false` = não atrasados) e
tem teste.

**Falta:**
1. Criar a coluna `sla_late` (texto) em `chat_query_state` (a pessoa que administra o n8n).
2. `route.js`: `foraDeEscopo` não pode mais barrar "atrasados" e "atraso" nos corretivos (continuam
   fora de escopo `sla`/`prazo` soltos, `vencido`, `vence` e previsões).
3. Mesclar Estado da Consulta: detectar "atrasados" / "fora do SLA" (`true`) e "no prazo" /
   "dentro do SLA" / "não atrasados" (`false`), restaurar o campo do estado anterior e aplicá-lo.
4. Salvar Estado da Conversa: mapear a coluna nova.
5. Montar Resposta Final: dizer "com SLA atrasado" na frase e no "Considerei".
6. Testes no mesmo padrão de `mescla-ajustes.test.js`; atualizar `n8n/FORA_DE_ESCOPO.md`.

## 2. Busca por palavra na descrição

"Chamados com vazamento" ou "que falam de goteira" viram filtro de local/subcategoria e dão 0
resultados; a palavra está no texto livre (`services.service_description`). Precisa de um campo de
busca por trecho no backend (accent-insensitive, como `_fold_column`) e de uma regra no Mesclar para
as frases "com X", "que falam de X", "que mencionam X".

## 3. Erros de digitação nas palavras-chave do roteamento

Nos valores de filtro (praça, loja, categoria, subcategoria) o backend já corrige ("natall",
"ar concdicionado"). Falta nas palavras que decidem o assunto: "chmados em abrto" cai em "não
identifiquei o assunto", porque o roteador é por palavra exata. Opção: tolerância a 1 letra em
chamado/aberto/praça. Cuidado com falso positivo.

## 4. Métricas: o que já existe e o que falta

Já funciona (`add_metricas.py`, `structured_metrics.py`, número calculado no SQL):

- **Média**: "média de chamados abertos por mês/semana/dia/ano" (padrão: mês), com ou sem agrupamento
  ("média por praça por mês"). Divide pelo período da pergunta; sem período, vai do primeiro ao último
  chamado do conjunto; o fim nunca passa de hoje.
- **Percentual**: "% de concluídos", "% de Natal em relação ao total", "participação de cada praça",
  "% sem visita". Mostra a fração e a base de comparação.
- **Tempo médio** em dias da abertura até a conclusão ou a visita, geral ou por grupo.

Falta:

- A métrica vale só para a pergunta em que foi pedida: "e por semana?" depois de uma média não
  funciona (precisaria de coluna nova na Data Table para lembrar a métrica).
- Estados e siglas de praça (feito): RN/Rio Grande do Norte = Natal, RN Sul, Mossoró, Litoral Norte,
  Litoral Sul, Escritório;
  Maranhão = São Luís, Oeste do Maranhão; Paraíba = Campina Grande, Leste da Paraíba e a praça
  cadastrada "Paraíba"; Ceará = Oeste do Ceará; OCE, OMA e "Leste" são siglas de uma praça. A lista
  é fixa em `backend/app/services/praca_aliases.py`; praça nova entra lá.
- "Compare o RN com o Maranhão" sem a palavra "chamados" cai em "assunto desconhecido": o roteador
  não trata estado ou sigla de praça como sinal de chamado.
- Série por semana ou por dia ("chamados por semana", "média por dia da semana") não existe no
  agrupamento; só mês e ano.
- Ranking de tempo médio mostra praça com poucos chamados no topo (ex.: 27 chamados); considerar
  mínimo de amostra.
- Idade dos chamados ainda abertos ("há quanto tempo, em média, estão abertos?") e percentual de
  atrasados dependem do SLA (item 1).
- "Percentual de ar condicionado em relação às demais categorias" quando o modelo devolve
  agrupamento por categoria com a subcategoria como filtro.

## 5. Acabamentos pequenos

- "Quantos fornecedores diferentes…" mostra a tabela, mas o título deveria dizer o número (92).
- "E o 4567?" logo depois de uma consulta por número não vira outro chamado; precisa repetir a
  palavra "chamado". O número não é guardado no estado de propósito (ver
  `n8n/add_numero_chamado.py`).
- `ranking_order` e `list_offset` não são guardados entre turnos: "e agora de dezembro?" depois de
  "as 5 com menos" volta para as 5 com mais.
- Agrupamento por semana/dia e `breakdown_by` mensal em comparação não existem.
- Consulta por número ainda passa pelo modelo; poderia pular o interpretador (menos custo e sem a
  falha de formato).

## 6. Estabilidade do modelo (Gemini grátis)

- Às vezes a saída vem fora do formato ("Model output doesn't fit required format"). Há 3 tentativas
  automáticas (`add_retry_interpretador.py`), mas uma falha ainda vira "Error in workflow" para o
  usuário. Falta uma resposta amigável quando as 3 falham (caminho de erro no nó do interpretador).
- "Em aberto" às vezes vira só `Em Aberto` e às vezes `Em Aberto` + `Em atendimento` + `Pendente de
  aprovação`. A regra de negócio precisa ser decidida e virar regra determinística, não instrução
  de prompt (o modelo ignora instruções novas no prompt de ~88 mil caracteres).
- "Parado sem ninguém atender" foi lido como "sem analista" em vez de status `Em Aberto`.
- **Cota do Gemini grátis é o maior risco de produção.** Os logs mostraram 429: limite de **15
  requisições/min** e **250 mil tokens de entrada/min** (modelo `gemini-3.5-flash-lite`). Com ~24 mil
  tokens por turno, ~10 perguntas por minuto esgotam a cota e as demais viram "Error in workflow"
  (retry de 1,5 s não resolve cota por minuto). Também aparece 503 "modelo sobrecarregado". Em teste,
  usar 1 consulta por vez com ~7 s de intervalo. Saídas: modelo pago, reduzir o prompt, ou pular o
  modelo nos casos determinísticos (consulta por número, por exemplo).

## 7. Custo de tokens (fase 3)

Cada turno envia ~24 mil tokens de entrada. Para o modelo pago: conferir no Google AI Studio se o
cache de prompt está sendo usado e, se não estiver, separar a parte fixa do prompt da parte variável.

## 8. Limpeza

- `qaMode`/`qaRunId` continuam no workflow e no backend (restos do QA removido). Só remover se o
  usuário pedir.
- Branch local `feat/qa-v2-fase-1`: mantida, sem merge nem push. Excluir exige o usuário digitar
  `discard`.
- Arquivos soltos na raiz (planilhas `.xlsx`) e `n8n/workflows/gLbok2Xvy09ciYIf.json` estão fora do
  git de propósito.

## 9. Ainda não explorado

A bateria de perguntas variadas de 08/12 cobriu só chamados corretivos. Falta o mesmo teste para
preventivas, ativos e custos (custos depende do BI, que ainda não existe).

## Decisões já tomadas (não refazer)

- **Valor aprovado (`approved_value`) não entra no chat.** A parte de custos vem do BI, que ainda não
  existe, e responder valor de chamado confundiria com ela. "Valor aprovado" continua caindo no aviso
  genérico "não identifiquei o assunto".
- **Exclusões, agrupamento por mês/ano, consulta por número, datas relativas e idade do chamado** são
  decididos em código determinístico (`route.js`, `periodo.js`, nó Mesclar), não por instrução ao
  modelo.
