'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { mesclar } = require('./mescla-helper');
const { montar } = require('./montar-helper');

// Média, percentual e tempo médio: o nó de mescla decide QUAL métrica a mensagem pede e acerta a
// forma da consulta; o nó de resposta escreve a frase a partir do que o backend calculou.

const consulta = (changes = {}, extra = {}) => ({
  intent: 'analytical_query',
  query_shape: 'count',
  response_format: null,
  display_fields: [],
  changes,
  clear_fields: [],
  comparison: null,
  selection_context: null,
  ...extra,
});

const rodar = (mensagem, interpretacao, anterior = {}) => mesclar({ mensagem, interpretacao, anterior });

const ABERTOS = { event: 'current_status', statuses: ['Em Aberto'] };

// --- detecção ---------------------------------------------------------------------------

test('"média de chamados abertos na praça do RN" é média, por mês (padrão do backend)', () => {
  const saida = rodar(
    'qual a media de chamados abertos na praca RN?',
    consulta({ ...ABERTOS, praca: 'RN' }),
  );
  assert.equal(saida.metric, 'average');
  assert.equal(saida.metric_unit, null);
  assert.equal(saida.query_shape, 'count');
  // "abertos" aqui é o evento (quantos abriram por mês), não a situação de hoje.
  assert.equal(saida.event, 'opened');
  assert.equal(saida.date_field, 'created_on');
  assert.equal(saida.statuses, null);
});

test('a unidade vem da frase: semana, dia, ano, e os adjetivos mensal/semanal/diária', () => {
  const casos = [
    ['media de chamados por semana em Natal', 'week'],
    ['qual a media por dia de chamados abertos?', 'day'],
    ['media anual de chamados', 'year'],
    ['qual a media semanal de chamados abertos', 'week'],
    ['media diaria de chamados', 'day'],
    ['media de chamados ao mes', 'month'],
    ['media de chamados em Natal', null],
  ];
  for (const [mensagem, unidade] of casos) {
    const saida = rodar(mensagem, consulta({ event: 'opened', date_field: 'created_on' }));
    assert.equal(saida.metric, 'average', mensagem);
    assert.equal(saida.metric_unit, unidade, mensagem);
  }
});

test('"média por mês" não vira agrupamento por mês: o mês é a unidade', () => {
  const saida = rodar(
    'media de chamados por mes em 2026',
    consulta({ event: 'opened', date_field: 'created_on', year: 2026, group_by: 'month' }, { query_shape: 'group' }),
  );
  assert.equal(saida.metric, 'average');
  assert.equal(saida.metric_unit, 'month');
  assert.equal(saida.query_shape, 'count');
  assert.equal(saida.group_by, null);
});

test('"por semana" que o modelo devolve como group_by=week não chega ao backend (422)', () => {
  const saida = rodar(
    'media de chamados por semana em Natal',
    consulta({ event: 'opened', date_field: 'created_on', praca: 'Natal', group_by: 'week' }, { query_shape: 'group' }),
  );
  assert.equal(saida.metric, 'average');
  assert.equal(saida.metric_unit, 'week');
  assert.equal(saida.query_shape, 'count');
  assert.equal(saida.group_by, null);
});

test('média por praça continua agrupada', () => {
  const saida = rodar(
    'media de chamados por semana de cada praca',
    consulta({ event: 'opened', date_field: 'created_on', group_by: 'praca' }, { query_shape: 'group' }),
  );
  assert.equal(saida.metric, 'average');
  assert.equal(saida.metric_unit, 'week');
  assert.equal(saida.query_shape, 'group');
  assert.equal(saida.group_by, 'praca');
});

test('média de concluídos vira o evento concluído', () => {
  const saida = rodar(
    'media de chamados concluidos por mes',
    consulta({ event: 'current_status', statuses: ['Concluído'] }),
  );
  assert.equal(saida.event, 'completed');
  assert.equal(saida.date_field, 'completion_date');
  assert.equal(saida.statuses, null);
});

test('média nunca é listagem', () => {
  const saida = rodar(
    'qual a media de chamados abertos?',
    consulta({ ...ABERTOS }, { query_shape: 'list', response_format: 'table' }),
  );
  assert.equal(saida.query_shape, 'count');
  assert.equal(saida.response_format, null);
});

test('percentual de concluídos mantém o filtro e marca a métrica', () => {
  const saida = rodar(
    'qual o percentual de chamados concluidos em Natal?',
    consulta({ event: 'current_status', statuses: ['Concluído'], praca: 'Natal' }),
  );
  assert.equal(saida.metric, 'percent');
  assert.equal(saida.percent_of, null);
  assert.deepEqual(saida.statuses, ['Concluído']);
  assert.equal(saida.praca, 'Natal');
});

test('percentual de concluídos é a situação atual (senão daria 100%), com o período como coorte', () => {
  const geral = rodar(
    'qual o percentual de chamados concluidos?',
    consulta({ event: 'completed', date_field: 'completion_date' }),
  );
  assert.equal(geral.event, 'current_status');
  assert.deepEqual(geral.statuses, ['Concluído']);
  assert.equal(geral.date_field, null);

  const emAno = rodar(
    'qual o percentual de chamados concluidos em 2026?',
    consulta({ event: 'completed', date_field: 'completion_date', year: 2026 }),
  );
  assert.equal(emAno.event, 'current_status');
  assert.deepEqual(emAno.statuses, ['Concluído']);
  assert.equal(emAno.date_field, 'created_on');
  assert.equal(emAno.year, 2026);
});

test('percentual sem período não diz "abertos" para o conjunto todo', () => {
  const saida = rodar(
    'qual o percentual de chamados de Natal em relacao ao total?',
    consulta({ event: 'opened', date_field: 'created_on', praca: 'Natal' }),
  );
  assert.equal(saida.event, 'current_status');
  assert.equal(saida.date_field, null);
  assert.equal(saida.percent_of, 'total');
});

test('participação de cada praça é percentual agrupado', () => {
  const saida = rodar(
    'qual a participacao de cada praca no total de chamados?',
    consulta({ event: 'current_status', group_by: 'praca' }, { query_shape: 'group' }),
  );
  assert.equal(saida.metric, 'percent');
  assert.equal(saida.query_shape, 'group');
  assert.equal(saida.group_by, 'praca');
});

test('percentual por mês continua agrupado por mês', () => {
  const saida = rodar(
    'percentual de chamados por mes em 2026',
    consulta({ event: 'opened', date_field: 'created_on', year: 2026, group_by: 'month' }, { query_shape: 'group' }),
  );
  assert.equal(saida.metric, 'percent');
  assert.equal(saida.group_by, 'month');
});

test('"em relação ao total" e "em relação às demais praças" definem a base do percentual', () => {
  const total = rodar(
    'qual o percentual de chamados de Natal em relacao ao total?',
    consulta({ event: 'current_status', praca: 'Natal' }),
  );
  assert.equal(total.percent_of, 'total');

  const pracas = rodar(
    'qual o percentual de ar condicionado em relacao as demais categorias?',
    consulta({ event: 'current_status', category: 'Ar Condicionado' }),
  );
  assert.equal(pracas.percent_of, 'category');
});

test('tempo médio de conclusão e de visita', () => {
  const conclusao = rodar('qual o tempo medio de conclusao dos chamados?', consulta({ event: 'completed', date_field: 'completion_date' }));
  assert.equal(conclusao.metric, 'avg_days');
  assert.equal(conclusao.days_to, 'completion_date');

  const visita = rodar('quanto tempo leva ate a visita em media?', consulta({ event: 'current_status' }));
  assert.equal(visita.metric, 'avg_days');
  assert.equal(visita.days_to, 'visit_date');

  const emMedia = rodar(
    'quanto tempo em media leva para concluir um chamado de ar condicionado?',
    consulta({ event: 'completed', date_field: 'completion_date' }),
  );
  assert.equal(emMedia.metric, 'avg_days');

  const porPraca = rodar(
    'tempo medio para concluir por praca',
    consulta({ event: 'completed', date_field: 'completion_date', group_by: 'praca' }, { query_shape: 'group' }),
  );
  assert.equal(porPraca.metric, 'avg_days');
  assert.equal(porPraca.group_by, 'praca');
});

test('palavras de variação seguem como comparação, sem métrica', () => {
  const saida = rodar(
    'qual o percentual de aumento de agosto para setembro?',
    consulta({ event: 'opened', date_field: 'created_on' }, { query_shape: 'count' }),
  );
  assert.equal(saida.metric, undefined);
});

test('"em relação ao total" lido pelo modelo como comparação vira percentual', () => {
  const comparacao = {
    dimension: 'praca',
    items: [{ label: 'Natal', value: 'Natal' }, { label: 'Total', value: null }],
  };
  const saida = rodar(
    'qual o percentual de chamados de Natal em relacao ao total?',
    consulta({ event: 'current_status', praca: 'Natal' }, { query_shape: 'comparison', comparison: comparacao }),
  );
  assert.equal(saida.metric, 'percent');
  assert.equal(saida.query_shape, 'count');
  assert.equal(saida.percent_of, 'total');
  assert.equal(saida.comparison, null);
  // O "Natal" estava só no item da comparação: vira o filtro do percentual.
  assert.equal(saida.praca, 'Natal');
});

test('"comparar" explícito continua comparação mesmo com a palavra média', () => {
  const comparacao = {
    dimension: 'praca',
    items: [{ label: 'Natal', value: 'Natal' }, { label: 'Trairi', value: 'Trairi' }],
  };
  const saida = rodar(
    'compare a media de chamados de Natal e Trairi',
    consulta({ event: 'opened', date_field: 'created_on' }, { query_shape: 'comparison', comparison: comparacao }),
  );
  assert.equal(saida.metric, undefined);
  assert.equal(saida.query_shape, 'comparison');
});

test('pergunta comum não ganha métrica', () => {
  const saida = rodar('quantos chamados em aberto em Natal?', consulta({ ...ABERTOS, praca: 'Natal' }));
  assert.equal(saida.metric, undefined);
});

test('consulta por número ignora métrica', () => {
  const saida = rodar('me fala do chamado 4566', consulta({}));
  assert.equal(saida.metric, undefined);
});

// --- frases -----------------------------------------------------------------------------

const estadoAbertos = { event: 'opened', date_field: 'created_on', year: 2026, praca: 'Natal' };

test('resposta da média por mês cita o período e a unidade', () => {
  const texto = montar({
    estado: estadoAbertos,
    resultado: {
      query_shape: 'count',
      rows: [{ total: 42, average: 4.7 }],
      metric: { kind: 'average', unit: 'month', units: 9, period_start: '2026-01-01', period_end: '2026-09-30', total: 42, average: 4.7 },
    },
  });
  assert.match(texto, /42/);
  assert.match(texto, /média de 4,7 chamados por mês/);
  assert.match(texto, /9,0 meses/);
});

test('resposta da média por semana usa a palavra semana', () => {
  const texto = montar({
    estado: estadoAbertos,
    resultado: {
      query_shape: 'count',
      rows: [{ total: 3, average: 1 }],
      metric: { kind: 'average', unit: 'week', units: 3, period_start: '2026-08-01', period_end: '2026-08-21', total: 3, average: 1 },
    },
  });
  assert.match(texto, /média de 1,0 chamado por semana/);
});

test('média sem período com chamados não inventa número', () => {
  const texto = montar({
    estado: estadoAbertos,
    resultado: {
      query_shape: 'count',
      rows: [{ total: 0, average: null }],
      metric: { kind: 'average', unit: 'month', units: null, period_start: null, period_end: null, total: 0, average: null },
    },
  });
  assert.match(texto, /Não foi possível calcular a média/);
});

test('resposta do percentual mostra a fração e a base de comparação', () => {
  const texto = montar({
    estado: { event: 'current_status', statuses: ['Concluído'], praca: 'Natal' },
    resultado: {
      query_shape: 'count',
      rows: [{ total: 25, percent: 12.5 }],
      metric: { kind: 'percent', numerator: 25, denominator: 200, percent: 12.5, relaxed: ['statuses'] },
    },
  });
  assert.match(texto, /\*\*12,5%\*\*/);
  assert.match(texto, /25 de 200 chamados/);
  assert.match(texto, /Base de comparação: \*\*200 chamados\*\*/);
});

test('base do percentual com período de abertura diz "criados em"', () => {
  const texto = montar({
    estado: { event: 'current_status', date_field: 'created_on', year: 2026, statuses: ['Concluído'] },
    resultado: {
      query_shape: 'count',
      rows: [{ total: 2887, percent: 79.2 }],
      metric: { kind: 'percent', numerator: 2887, denominator: 3643, percent: 79.2, relaxed: ['statuses'] },
    },
  });
  assert.match(texto, /2\.887 de 3\.643 chamados/);
  assert.match(texto, /Base de comparação: \*\*3\.643 chamados\*\* criados em \*\*2026\*\*\./);
});

test('resposta do tempo médio diz até onde conta e a base', () => {
  const texto = montar({
    estado: { event: 'completed', date_field: 'completion_date', year: 2026 },
    resultado: {
      query_shape: 'count',
      rows: [{ avg_days: 12.4, total: 300 }],
      metric: { kind: 'avg_days', days_to: 'completion_date', average: 12.4, sample: 300 },
    },
  });
  assert.match(texto, /tempo médio entre a abertura e a conclusão é de \*\*12,4 dias\*\*/);
  assert.match(texto, /base: 300 chamados com conclusão registrada/);
});

test('tabela de média por grupo ganha a coluna com a unidade', () => {
  const texto = montar({
    estado: { event: 'opened', date_field: 'created_on', group_by: 'praca' },
    resultado: {
      query_shape: 'group',
      rows: [{ praca: 'Natal', total: 9, average: 3 }, { praca: 'Trairi', total: 3, average: 1 }],
      metric: { kind: 'average', unit: 'week', units: 3, period_start: '2026-08-01', period_end: '2026-08-21', total: null, average: null },
    },
  });
  assert.match(texto, /Média por semana/);
  assert.match(texto, /\| Natal \| 9 \| 3,0 \|/);
});

test('tabela de percentual mostra o sinal de %', () => {
  const texto = montar({
    estado: { event: 'current_status', group_by: 'praca' },
    resultado: {
      query_shape: 'group',
      rows: [{ praca: 'Natal', total: 3, percent: 60 }],
      metric: { kind: 'percent', denominator: 5, relaxed: [] },
    },
  });
  assert.match(texto, /\| Natal \| 3 \| 60,0% \|/);
  assert.match(texto, /total de 5 chamados/);
});

test('tabela de tempo médio ordena pelo tempo e mostra a base', () => {
  const texto = montar({
    estado: { event: 'current_status', group_by: 'praca' },
    resultado: {
      query_shape: 'group',
      rows: [{ praca: 'Fortaleza', avg_days: 5, total: 1 }],
      metric: { kind: 'avg_days', days_to: 'visit_date', average: null, sample: null },
    },
  });
  assert.match(texto, /Tempo médio \(dias\)/);
  assert.match(texto, /\| Fortaleza \| 5,0 \| 1 \|/);
  assert.match(texto, /abertura e a visita/);
});

test('contagem simples não muda', () => {
  const texto = montar({
    estado: { event: 'current_status', statuses: ['Em Aberto'] },
    resultado: { query_shape: 'count', rows: [{ total: 7 }], metric: null },
  });
  assert.doesNotMatch(texto, /média|Base de comparação/);
  assert.match(texto, /7/);
});

// --- "por praça" com filtro de praça ------------------------------------------------------

test('"por praça" dentro de um estado agrupa por praça, não por loja', () => {
  const saida = rodar(
    'chamados por praça no RN',
    consulta({ praca: 'RN', group_by: 'store_name' }, { query_shape: 'group' }),
  );
  assert.equal(saida.group_by, 'praca');
});

test('"por loja" explícito continua agrupando por loja', () => {
  const saida = rodar(
    'chamados por loja na praça de Natal',
    consulta({ praca: 'Natal', group_by: 'store_name' }, { query_shape: 'group' }),
  );
  assert.equal(saida.group_by, 'store_name');
});
