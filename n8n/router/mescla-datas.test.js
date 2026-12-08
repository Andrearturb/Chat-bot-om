'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { mesclar } = require('./mescla-helper');

// Testa, no nó "Mesclar Estado da Consulta" do export canônico, os períodos relativos
// ("ontem", "mês passado") e a rede de segurança contra datas inválidas.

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

// Terça-feira, 8 de dezembro de 2026, 09:00.
function hoje8dez(fn) {
  const Real = Date;
  const fixo = new Real(2026, 11, 8, 9, 0, 0).getTime();
  global.Date = class extends Real {
    constructor(...args) {
      if (args.length === 0) super(fixo);
      else super(...args);
    }

    static now() {
      return fixo;
    }
  };
  try {
    return fn();
  } finally {
    global.Date = Real;
  }
}

const rodar = (mensagem, interpretacao, anterior = {}) =>
  hoje8dez(() => mesclar({ mensagem, interpretacao, anterior }));

test('"ontem" vira a data de ontem, mesmo quando o modelo devolve a palavra "yesterday"', () => {
  const saida = rodar(
    'quantos chamados foram abertos ontem?',
    consulta({ event: 'opened', date_field: 'created_on', start_date: 'yesterday', end_date: 'yesterday' }),
  );
  assert.equal(saida.start_date, '2026-12-07');
  assert.equal(saida.end_date, '2026-12-07');
  assert.equal(saida.date_field, 'created_on');
  assert.equal(saida.event, 'opened');
});

test('"ontem" sem evento nem date_field: assume abertura e completa o campo (era o 422)', () => {
  const saida = rodar('quantos chamados foram abertos ontem?', consulta({}));
  assert.equal(saida.event, 'opened');
  assert.equal(saida.date_field, 'created_on');
  assert.equal(saida.start_date, '2026-12-07');
});

test('"concluídos ontem" usa a data de conclusão', () => {
  const saida = rodar('quantos chamados foram concluidos ontem?', consulta({}));
  assert.equal(saida.event, 'completed');
  assert.equal(saida.date_field, 'completion_date');
});

test('"últimos 7 dias" substitui as datas de março que o modelo inventou', () => {
  const saida = rodar(
    'chamados abertos nos ultimos 7 dias',
    consulta({ event: 'opened', date_field: 'created_on', start_date: '2026-03-01', end_date: '2026-03-07' }, { query_shape: 'list' }),
  );
  assert.equal(saida.start_date, '2026-12-02');
  assert.equal(saida.end_date, '2026-12-08');
});

test('"últimos 7 dias" não vira "7 chamados": o limite do modelo é descartado', () => {
  const saida = rodar(
    'chamados abertos nos ultimos 7 dias',
    consulta({ event: 'opened', list_limit: 7, sort_by: 'created_on', sort_order: 'desc' }, { query_shape: 'list' }),
  );
  assert.equal(saida.list_limit, null);
  const explicito = rodar(
    'os 5 ultimos chamados abertos hoje',
    consulta({ event: 'opened', list_limit: 5 }, { query_shape: 'list' }),
  );
  assert.equal(explicito.list_limit, 5);
});

test('"mês passado" vira novembro de 2026 e limpa as datas', () => {
  const saida = rodar(
    'quantos chamados abertos no mes passado?',
    consulta({ event: 'opened', date_field: 'created_on', year: 2026, month: 3 }),
  );
  assert.equal(saida.year, 2026);
  assert.equal(saida.month, 11);
  assert.equal(saida.start_date, null);
  assert.equal(saida.end_date, null);
});

test('"e no ano passado?" troca o ano e descarta o mês herdado', () => {
  const saida = rodar(
    'e no ano passado?',
    consulta({}),
    { event: 'opened', date_field: 'created_on', year: 2026, month: 3, query_shape: 'count' },
  );
  assert.equal(saida.year, 2025);
  assert.equal(saida.month, null);
});

test('primeiro semestre vira um intervalo e mantém o agrupamento', () => {
  const saida = rodar(
    'chamados do primeiro semestre de 2026 por praca',
    consulta({ group_by: 'praca' }, { query_shape: 'group' }),
  );
  assert.equal(saida.start_date, '2026-01-01');
  assert.equal(saida.end_date, '2026-06-30');
  assert.equal(saida.group_by, 'praca');
  assert.equal(saida.date_field, 'created_on');
});

test('situação atual com status continua coorte: o evento não é trocado', () => {
  const saida = rodar(
    'dos chamados criados ontem, quais estao em aberto?',
    consulta({ event: 'current_status', statuses: ['Em Aberto'], date_field: 'created_on' }, { query_shape: 'list' }),
  );
  assert.equal(saida.event, 'current_status');
  assert.deepEqual(saida.statuses, ['Em Aberto']);
  assert.equal(saida.start_date, '2026-12-07');
});

test('comparação não é reescrita pelo período relativo', () => {
  const saida = rodar(
    'compare 2025 e 2026',
    consulta(
      { event: 'opened' },
      {
        query_shape: 'comparison',
        comparison: {
          dimension: 'period',
          items: [{ label: '2025', year: 2025 }, { label: '2026', year: 2026 }],
        },
      },
    ),
  );
  assert.equal(saida.query_shape, 'comparison');
  assert.equal(saida.start_date, null);
});

test('data fora do formato é descartada em qualquer pergunta', () => {
  const saida = rodar(
    'quantos chamados abertos em marco',
    consulta({ event: 'opened', date_field: 'created_on', month: 3, start_date: 'hoje', end_date: '2026-03-31' }),
  );
  assert.equal(saida.start_date, null);
  assert.equal(saida.end_date, '2026-03-31');
});

test('filtro de data sem date_field recebe o campo do evento', () => {
  const concluidos = rodar('concluidos em 2026', consulta({ event: 'completed', year: 2026 }));
  assert.equal(concluidos.date_field, 'completion_date');
  const sem = rodar('abertos em 2026', consulta({ year: 2026 }));
  assert.equal(sem.date_field, 'created_on');
});

test('sem filtro de data, date_field continua vazio', () => {
  const saida = rodar('quantos chamados em aberto em natal', consulta({ event: 'current_status', statuses: ['Em Aberto'], praca: 'Natal' }));
  assert.equal(saida.date_field, null);
});
