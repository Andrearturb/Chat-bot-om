# Série no tempo: "quantos chamados por mês?"

## O problema

"Quantos chamados foram abertos por mês em 2026?" dava `Error in workflow`. O modelo
interpretava certo (`group_by = month`, `event = opened`, `year = 2026`), mas o backend só
agrupava por campos de texto e respondia 422 `group_by inválido: month`.

## O que vale hoje

- **Backend** (`structured_query.py`): `group_by` aceita `month` e `year`, além dos campos de
  texto. O período vem da data do evento (`date_field`; sem ele, a data de abertura), em ordem
  cronológica ("Janeiro de 2026", "Fevereiro de 2026"…). Chamado sem a data do evento não entra
  em nenhum período. Em `ranking` (o mês com mais chamados) a ordem é pelo total.
  Funciona em PostgreSQL e SQLite (extrai ano e mês como inteiros; o rótulo é montado em Python).
  Filtros e exceções ("exceto os de…") continuam valendo.
- **Workflow** (`add_serie_temporal.py`): o prompt ensina "por mês / mensal / mês a mês" e "por
  ano"; a resposta rotula a coluna como "Mês" / "Ano".

Conferido ao vivo: os 12 meses de 2026 somam 3.601, o mesmo total de "quantos por ano".
Acompanhamentos ("e os concluídos?", "agora só da praça Natal") trocam o evento ou o filtro e
mantêm o agrupamento; uma pergunta nova recomeça (ver `PERGUNTA_NOVA.md`).

## Fora do que foi feito

Agrupar por semana ou dia, e quebrar uma comparação entre dois períodos por mês
(`comparison.breakdown_by`), continuam sem suporte.
