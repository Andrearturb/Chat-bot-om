'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { mesclar } = require('./mescla-helper');

// Testa o nó "Mesclar Estado da Consulta" do export canônico: como as exclusões
// ("exceto os de …") são restauradas, acrescentadas, limpas e preservadas.

const consulta = (changes = {}, extra = {}) => ({
  intent: 'analytical_query',
  query_shape: 'list',
  response_format: null,
  display_fields: [],
  changes,
  clear_fields: [],
  comparison: null,
  selection_context: null,
  ...extra,
});

const ABERTOS = { event: 'current_status', statuses: ['Em Aberto', 'Em atendimento'] };
const AC_OESTE = { subcategory: ['Ar Condicionado'], praca: ['Oeste do Maranhão'] };

test('pedido com exceção guarda o grupo e não cria filtro positivo', () => {
  const saida = mesclar({
    mensagem: 'todos em aberto e em atendimento, exceto os de ar condicionado da praça oeste do maranhão',
    interpretacao: consulta({ ...ABERTOS, exclusions: [AC_OESTE] }),
  });
  assert.deepEqual(saida.exclusions, [AC_OESTE]);
  assert.equal(saida.praca, null);
  assert.equal(saida.subcategory, null);
  assert.equal(saida.multi_filters, null);
  assert.deepEqual(saida.statuses, ['Em Aberto', 'Em atendimento']);
});

test('sem exceção, o estado não ganha o campo preenchido', () => {
  const saida = mesclar({ mensagem: 'oi', interpretacao: consulta(ABERTOS) });
  assert.equal(saida.exclusions, null);
});

test('acompanhamento acrescenta o grupo novo e mantém o anterior (estado salvo como texto)', () => {
  const saida = mesclar({
    mensagem: 'agora tire também os da praça Trairi',
    anterior: { ...ABERTOS, query_shape: 'list', exclusions: JSON.stringify([AC_OESTE]) },
    interpretacao: consulta({ exclusions: [{ praca: ['Trairi'] }] }),
  });
  assert.deepEqual(saida.exclusions, [AC_OESTE, { praca: ['Trairi'] }]);
});

test('o mesmo grupo repetido não duplica', () => {
  const saida = mesclar({
    mensagem: 'tire os de ar condicionado da praça oeste do maranhão',
    anterior: { ...ABERTOS, exclusions: JSON.stringify([AC_OESTE]) },
    interpretacao: consulta({ exclusions: [{ praca: ['Oeste do Maranhão'], subcategory: ['Ar Condicionado'] }] }),
  });
  assert.equal(saida.exclusions.length, 1);
});

test('acompanhamento que não fala de exceção preserva as exclusões', () => {
  const saida = mesclar({
    mensagem: 'adicione a coluna fornecedor',
    anterior: { ...ABERTOS, exclusions: JSON.stringify([AC_OESTE]) },
    interpretacao: consulta({}, { display_fields: ['supplier'] }),
  });
  assert.deepEqual(saida.exclusions, [AC_OESTE]);
});

test('clear_fields exclusions remove todas as exceções', () => {
  const saida = mesclar({
    mensagem: 'inclua também os de ar condicionado',
    anterior: { ...ABERTOS, exclusions: JSON.stringify([AC_OESTE, { praca: ['Trairi'] }]) },
    interpretacao: consulta({}, { clear_fields: ['exclusions'] }),
  });
  assert.equal(saida.exclusions, null);
});

test('limpar e excluir outra coisa na mesma resposta fica só com a nova', () => {
  const saida = mesclar({
    mensagem: 'volte a incluir os de ar condicionado e tire os da praça Trairi',
    anterior: { ...ABERTOS, exclusions: JSON.stringify([AC_OESTE]) },
    interpretacao: consulta({ exclusions: [{ praca: ['Trairi'] }] }, { clear_fields: ['exclusions'] }),
  });
  assert.deepEqual(saida.exclusions, [{ praca: ['Trairi'] }]);
});

test('estado salvo ilegível ou grupo sem valores não quebra e vira nulo', () => {
  const ruim = mesclar({
    mensagem: 'oi',
    anterior: { ...ABERTOS, exclusions: '{não é json' },
    interpretacao: consulta({}),
  });
  assert.equal(ruim.exclusions, null);

  const vazio = mesclar({
    mensagem: 'oi',
    interpretacao: consulta({ ...ABERTOS, exclusions: [{}, { praca: [] }, { supplier: ['  '] }] }),
  });
  assert.equal(vazio.exclusions, null);
});

test('dimensões desconhecidas são ignoradas e no máximo 10 grupos ficam', () => {
  const grupos = Array.from({ length: 12 }, (_, i) => ({ requester: [`Pessoa ${i}`] }));
  const saida = mesclar({
    mensagem: 'exceto os desses requisitantes',
    interpretacao: consulta({ ...ABERTOS, exclusions: [{ cor: ['azul'] }, ...grupos] }),
  });
  assert.equal(saida.exclusions.length, 10);
  assert.ok(saida.exclusions.every((g) => Object.keys(g).join() === 'requester'));
});
