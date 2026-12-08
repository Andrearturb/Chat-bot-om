'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { montar } = require('./montar-helper');

// Estado ou sigla de praça: o backend desdobra e devolve praca_resolvida; a resposta diz quais
// praças entraram na conta.

const rn = {
  nome: 'Rio Grande do Norte',
  artigo: 'do',
  pracas: ['Natal', 'RN Sul', 'Mossoró', 'Litoral Norte'],
};

const contagem = (total, praca_resolvida) => ({
  query_shape: 'count',
  rows: [{ total }],
  praca_resolvida,
});

test('estado lista as praças que entraram na conta', () => {
  const texto = montar({ estado: { event: 'current_status', praca: 'RN' }, resultado: contagem(2244, rn) });
  assert.match(texto, /2244/);
  assert.match(texto, /nas praças do \*\*Rio Grande do Norte\*\* \(Natal, RN Sul, Mossoró e Litoral Norte\)/);
  assert.doesNotMatch(texto, /\*\*RN\*\*/);
});

test('Paraíba usa o artigo feminino', () => {
  const pb = { nome: 'Paraíba', artigo: 'da', pracas: ['Campina Grande', 'Leste da Paraíba', 'Paraíba'] };
  const texto = montar({ estado: { event: 'current_status', praca: 'PB' }, resultado: contagem(453, pb) });
  assert.match(texto, /nas praças da \*\*Paraíba\*\* \(Campina Grande, Leste da Paraíba e Paraíba\)/);
});

test('sigla de uma praça só mostra o nome cadastrado', () => {
  const oce = { nome: 'Oeste do Ceará', artigo: null, pracas: ['Oeste do Ceará'] };
  const texto = montar({ estado: { event: 'current_status', praca: 'OCE' }, resultado: contagem(710, oce) });
  assert.match(texto, /na praça \*\*Oeste do Ceará\*\*/);
  assert.doesNotMatch(texto, /OCE/);
});

test('praça comum segue como antes', () => {
  const texto = montar({ estado: { event: 'current_status', praca: 'Natal' }, resultado: contagem(1118, null) });
  assert.match(texto, /na praça \*\*Natal\*\*/);
});

test('agrupamento dentro de um estado resume o filtro com as praças', () => {
  const texto = montar({
    estado: { event: 'current_status', praca: 'RN', group_by: 'praca' },
    resultado: {
      query_shape: 'group',
      columns: ['praca', 'total'],
      rows: [{ praca: 'Natal', total: 1118 }, { praca: 'RN Sul', total: 350 }],
      praca_resolvida: rn,
    },
  });
  assert.match(texto, /Praças do \*\*Rio Grande do Norte\*\*: Natal, RN Sul, Mossoró e Litoral Norte/);
});
