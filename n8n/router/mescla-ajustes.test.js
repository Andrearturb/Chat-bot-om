'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { mesclar } = require('./mescla-helper');

// Ajustes determinísticos do nó "Mesclar Estado da Consulta": idade do chamado, "quantos X
// diferentes", ranking do fim para o começo, "o segundo" e "hoje" com situação atual.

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

const ABERTOS = { event: 'current_status', statuses: ['Em Aberto'] };

// --- idade do chamado -----------------------------------------------------------------

test('"em aberto há mais de 30 dias" vira data limite de abertura e mantém o status', () => {
  const saida = rodar(
    'chamados em aberto ha mais de 30 dias',
    consulta(ABERTOS, { query_shape: 'list' }),
  );
  assert.equal(saida.end_date, '2026-11-08');
  assert.equal(saida.start_date, null);
  assert.equal(saida.date_field, 'created_on');
  assert.equal(saida.event, 'current_status');
  assert.deepEqual(saida.statuses, ['Em Aberto']);
});

test('"menos de 7 dias" limita o começo', () => {
  const saida = rodar('chamados abertos ha menos de 7 dias', consulta({ event: 'opened' }, { query_shape: 'list' }));
  assert.equal(saida.start_date, '2026-12-01');
  assert.equal(saida.end_date, null);
});

test('"mais de 10 chamados" não é idade', () => {
  const saida = rodar('lojas com mais de 10 chamados em aberto', consulta(ABERTOS, { query_shape: 'group' }));
  assert.equal(saida.end_date, null);
  assert.equal(saida.date_field, null);
});

// --- quantos X diferentes -------------------------------------------------------------

test('"quantos fornecedores diferentes" vira agrupamento por fornecedor, sem o filtro de vazio', () => {
  const saida = rodar(
    'quantos fornecedores diferentes atenderam chamados em 2026?',
    consulta({ event: 'opened', year: 2026, missing_field: 'supplier' }),
  );
  assert.equal(saida.query_shape, 'group');
  assert.equal(saida.group_by, 'supplier');
  assert.equal(saida.missing_field, null);
  assert.equal(saida.year, 2026);
});

test('"quantas lojas distintas" e "quantas praças diferentes"', () => {
  assert.equal(rodar('quantas lojas distintas tiveram chamado?', consulta({})).group_by, 'store_name');
  assert.equal(rodar('quantas pracas diferentes tem chamado em aberto', consulta(ABERTOS)).group_by, 'praca');
});

test('pergunta comum de contagem não vira agrupamento', () => {
  const saida = rodar('quantos fornecedores atenderam em 2026', consulta({ event: 'opened', year: 2026 }));
  assert.equal(saida.query_shape, 'count');
});

// --- ranking do fim para o começo -----------------------------------------------------

test('"as 5 com menos chamados" inverte a ordem do ranking', () => {
  const saida = rodar(
    'e as 5 lojas com menos chamados?',
    consulta({ ...ABERTOS, group_by: 'store_name', limit: 5 }, { query_shape: 'ranking' }),
  );
  assert.equal(saida.ranking_order, 'asc');
});

test('ranking comum não tem ordem invertida', () => {
  const saida = rodar(
    'as 5 lojas com mais chamados',
    consulta({ ...ABERTOS, group_by: 'store_name', limit: 5 }, { query_shape: 'ranking' }),
  );
  assert.equal(saida.ranking_order, undefined);
});

test('"menos" em exceção ("todas as praças menos Natal") não inverte', () => {
  const saida = rodar(
    'ranking de lojas, em todas as pracas menos natal',
    consulta({ ...ABERTOS, group_by: 'store_name', limit: 5 }, { query_shape: 'ranking' }),
  );
  assert.equal(saida.ranking_order, undefined);
});

// --- "detalhe o segundo" --------------------------------------------------------------

const LISTA_ANTERIOR = {
  ...ABERTOS,
  query_shape: 'list',
  list_limit: 5,
  sort_by: 'created_on',
  sort_order: 'desc',
};

test('"detalhe o segundo" pede a 2ª linha da mesma ordenação', () => {
  const saida = rodar('detalhe o segundo', consulta({}, { query_shape: 'list' }), LISTA_ANTERIOR);
  assert.equal(saida.list_limit, 1);
  assert.equal(saida.list_offset, 1);
  assert.equal(saida.sort_by, 'created_on');
  assert.equal(saida.sort_order, 'desc');
  assert.equal(saida.query_shape, 'list');
  assert.ok(saida.display_fields.includes('supplier'));
});

test('ordinais: primeiro, terceiro, quinto, décimo', () => {
  const casos = { 'mostre o primeiro': 0, 'abra o terceiro': 2, 'e o quinto?': 4, 'detalhe o decimo': 9 };
  for (const [mensagem, offset] of Object.entries(casos)) {
    const saida = rodar(mensagem, consulta({}, { query_shape: 'list' }), LISTA_ANTERIOR);
    assert.equal(saida.list_offset, offset, mensagem);
  }
});

test('ordinal sem listagem anterior não faz nada', () => {
  const saida = rodar('detalhe o segundo', consulta({}, { query_shape: 'list' }), { ...ABERTOS, query_shape: 'count' });
  assert.equal(saida.list_offset, undefined);
});

test('"primeiro semestre" não é ordinal de lista', () => {
  const saida = rodar('e no primeiro semestre?', consulta({ event: 'opened' }, { query_shape: 'list' }), LISTA_ANTERIOR);
  assert.equal(saida.list_offset, undefined);
});

// --- "hoje" com situação atual --------------------------------------------------------

test('"em aberto temos hoje" é a situação de agora, não os criados hoje', () => {
  const saida = rodar(
    'quantos chamados em aberto temos hoje?',
    consulta({ ...ABERTOS, date_field: 'created_on', start_date: '2026-12-08', end_date: '2026-12-08' }),
  );
  assert.equal(saida.start_date, null);
  assert.equal(saida.end_date, null);
  assert.equal(saida.date_field, null);
  assert.deepEqual(saida.statuses, ['Em Aberto']);
});

test('"abertos hoje" e "criados hoje" continuam sendo período', () => {
  const abertos = rodar('chamados abertos hoje', consulta({ event: 'opened' }));
  assert.equal(abertos.start_date, '2026-12-08');
  const criados = rodar(
    'dos criados hoje, quais estao em aberto?',
    consulta({ ...ABERTOS, date_field: 'created_on' }, { query_shape: 'list' }),
  );
  assert.equal(criados.start_date, '2026-12-08');
  assert.deepEqual(criados.statuses, ['Em Aberto']);
});

// --- corretivo/preventivo não é categoria ---------------------------------------------

test('"quantos chamados são corretivos?" não vira categoria "Corretivo"', () => {
  const saida = rodar('quantos chamados sao corretivos?', consulta({ category: 'Corretivo' }));
  assert.equal(saida.category, null);
  const sub = rodar('quantos sao preventivos?', consulta({ subcategory: 'Preventivo' }));
  assert.equal(sub.subcategory, null);
});

test('categoria de verdade não é apagada', () => {
  const saida = rodar('chamados de eletrica', consulta({ category: 'Instalações Elétricas' }));
  assert.equal(saida.category, 'Instalações Elétricas');
});

// --- "com os fornecedores" ---------------------------------------------------------------

const NATAL = { event: 'current_status', statuses: ['Em Aberto', 'Em atendimento'], praca: 'Natal' };

test('"e com fornecedores atribuídos" filtra os que têm fornecedor, não os sem', () => {
  const saida = rodar(
    'e com fornecedores atribuidos',
    consulta({ missing_field: 'supplier' }, { query_shape: 'list' }),
    NATAL,
  );
  assert.equal(saida.present_field, 'supplier');
  assert.equal(saida.missing_field, null);
  assert.equal(saida.praca, 'Natal');
});

test('"com os fornecedores" no fim da frase pede a coluna, e apaga o "sem" que o modelo pôs', () => {
  const saida = rodar(
    'com os fornecedores',
    consulta({ missing_field: 'supplier' }, { query_shape: 'list' }),
    { ...NATAL, query_shape: 'list' },
  );
  assert.equal(saida.missing_field, null);
  assert.equal(saida.present_field, undefined);
  assert.ok(saida.display_fields.includes('supplier'));
});

test('"sem fornecedor" continua sendo o filtro de vazio', () => {
  const saida = rodar('chamados sem fornecedor', consulta({ missing_field: 'supplier' }, { query_shape: 'list' }));
  assert.equal(saida.missing_field, 'supplier');
  assert.equal(saida.present_field, undefined);
});

test('"com o fornecedor Alessandro" é filtro por nome, não por preenchimento', () => {
  const saida = rodar(
    'chamados com o fornecedor alessandro',
    consulta({ supplier: 'alessandro' }, { query_shape: 'list' }),
  );
  assert.equal(saida.supplier, 'alessandro');
  assert.equal(saida.present_field, undefined);
});

test('depois de uma listagem, "com os fornecedores" continua sendo listagem (o modelo agrupava)', () => {
  const saida = rodar(
    'com os fornecedores',
    consulta({ group_by: 'supplier' }, { query_shape: 'group' }),
    { ...NATAL, query_shape: 'list' },
  );
  assert.equal(saida.query_shape, 'list');
  assert.equal(saida.group_by, null);
  assert.ok(saida.display_fields.includes('supplier'));
});
