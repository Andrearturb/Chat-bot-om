'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { mesclar } = require('./mescla-helper');

// Testa, no nó "Mesclar Estado da Consulta" do export canônico, a consulta por número do
// chamado ("me fala do chamado 4566"): vira listagem detalhada de UM chamado e não herda
// nada da conversa.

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

const ANTERIOR = {
  event: 'current_status',
  statuses: JSON.stringify(['Em Aberto']),
  praca: 'Natal',
  category: 'Elétrica',
  query_shape: 'count',
  exclusions: JSON.stringify([{ praca: ['Trairi'] }]),
};

test('"me fala do chamado 4566" filtra pelo número e descarta o que o modelo inventou', () => {
  const saida = mesclar({
    mensagem: 'me fala do chamado 4566',
    interpretacao: consulta({ praca: 'Natal', statuses: ['Em Aberto'], event: 'current_status' }),
  });
  assert.equal(saida.ticket, '4566');
  assert.equal(saida.query_shape, 'list');
  assert.equal(saida.response_format, 'detailed_list');
  assert.equal(saida.praca, null);
  assert.equal(saida.statuses, null);
  assert.equal(saida.event, null);
});

test('não herda praça, status nem exceções da conversa', () => {
  const saida = mesclar({
    mensagem: 'e o chamado 5100?',
    anterior: ANTERIOR,
    interpretacao: consulta({}),
  });
  assert.equal(saida.ticket, '5100');
  assert.equal(saida.praca, null);
  assert.equal(saida.category, null);
  assert.equal(saida.statuses, null);
  assert.equal(saida.exclusions, null);
});

test('mostra os campos extras do chamado (fornecedor, analista, datas)', () => {
  const saida = mesclar({ mensagem: 'detalhes do chamado 4566', interpretacao: consulta({}) });
  assert.ok(saida.display_fields.includes('supplier'));
  assert.ok(saida.display_fields.includes('completion_date'));
});

test('variações de escrita do número', () => {
  for (const mensagem of [
    'qual o status do ticket 4566?',
    'chamado nº 4566',
    'chamado numero 4566',
    'chamado de número 4566',
    'chamado #4566',
    'chamado: 4566',
    'protocolo 4566',
  ]) {
    const saida = mesclar({ mensagem, interpretacao: consulta({}) });
    assert.equal(saida.ticket, '4566', mensagem);
  }
});

test('número inexistente também vira consulta por número', () => {
  const saida = mesclar({ mensagem: 'chamado 99999999', interpretacao: consulta({}) });
  assert.equal(saida.ticket, '99999999');
});

test('perguntas comuns não viram consulta por número', () => {
  for (const mensagem of [
    'quantos chamados em aberto em natal',
    'chamados abertos em 2026',
    'quantos chamados 2026 por praca',
    'chamados com mais de 30 dias',
    'chamado aberto ha 30 dias',
    'chamado 30 dias atras',
    'os 10 chamados mais recentes',
  ]) {
    const saida = mesclar({ mensagem, interpretacao: consulta({ event: 'opened' }) });
    assert.equal(saida.ticket, undefined, mensagem);
  }
});

test('esclarecimento (intent diferente de consulta) não vira consulta por número', () => {
  const saida = mesclar({
    mensagem: 'o que significa o chamado 4566?',
    interpretacao: consulta({}, { intent: 'explain_source' }),
  });
  assert.equal(saida.ticket, undefined);
});
