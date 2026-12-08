'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { resolverPeriodo } = require('./periodo');

// Terça-feira, 8 de dezembro de 2026.
const HOJE = new Date(2026, 11, 8);
const r = (texto, hoje = HOJE) => resolverPeriodo(texto, hoje);

test('ontem, anteontem e hoje', () => {
  assert.deepEqual(r('quantos chamados foram abertos ontem?'), { start_date: '2026-12-07', end_date: '2026-12-07' });
  assert.deepEqual(r('abertos anteontem'), { start_date: '2026-12-06', end_date: '2026-12-06' });
  assert.deepEqual(r('chamados abertos hoje'), { start_date: '2026-12-08', end_date: '2026-12-08' });
});

test('ultimos N dias/semanas/meses terminam hoje, hoje incluido', () => {
  assert.deepEqual(r('chamados abertos nos ultimos 7 dias'), { start_date: '2026-12-02', end_date: '2026-12-08' });
  assert.deepEqual(r('ultimos 30 dias'), { start_date: '2026-11-09', end_date: '2026-12-08' });
  assert.deepEqual(r('ultimas 2 semanas'), { start_date: '2026-11-25', end_date: '2026-12-08' });
  assert.deepEqual(r('ultimos 3 meses'), { start_date: '2026-09-09', end_date: '2026-12-08' });
});

test('semana atual e passada, de segunda a domingo', () => {
  assert.deepEqual(r('chamados desta semana'.replace('desta', 'nesta')), { start_date: '2026-12-07', end_date: '2026-12-08' });
  assert.deepEqual(r('semana passada'), { start_date: '2026-11-30', end_date: '2026-12-06' });
});

test('domingo pertence a semana que termina nele', () => {
  const domingo = new Date(2026, 11, 6);
  assert.deepEqual(r('esta semana', domingo), { start_date: '2026-11-30', end_date: '2026-12-06' });
});

test('mes passado e mes atual, com virada de ano', () => {
  assert.deepEqual(r('quantos abertos no mes passado?'), { year: 2026, month: 11 });
  assert.deepEqual(r('neste mes'), { year: 2026, month: 12 });
  assert.deepEqual(r('mes passado', new Date(2027, 0, 15)), { year: 2026, month: 12 });
});

test('ano passado e ano atual', () => {
  assert.deepEqual(r('e no ano passado?'), { year: 2025 });
  assert.deepEqual(r('este ano'), { year: 2026 });
});

test('semestres usam o ano citado ou o corrente', () => {
  assert.deepEqual(r('chamados do primeiro semestre de 2026 por praca'), { start_date: '2026-01-01', end_date: '2026-06-30' });
  assert.deepEqual(r('2o semestre de 2025'), { start_date: '2025-07-01', end_date: '2025-12-31' });
  assert.deepEqual(r('segundo semestre'), { start_date: '2026-07-01', end_date: '2026-12-31' });
});

test('trimestres: numerados, atual e passado', () => {
  assert.deepEqual(r('primeiro trimestre de 2026'), { start_date: '2026-01-01', end_date: '2026-03-31' });
  assert.deepEqual(r('quarto trimestre'), { start_date: '2026-10-01', end_date: '2026-12-31' });
  assert.deepEqual(r('trimestre passado'), { start_date: '2026-07-01', end_date: '2026-09-30' });
  assert.deepEqual(r('este trimestre'), { start_date: '2026-10-01', end_date: '2026-12-31' });
  assert.deepEqual(r('trimestre passado', new Date(2027, 1, 10)), { start_date: '2026-10-01', end_date: '2026-12-31' });
});

test('sem expressao relativa, nada a resolver', () => {
  assert.equal(r('quantos chamados em aberto em natal'), null);
  assert.equal(r('chamados abertos em marco de 2026'), null);
  assert.equal(r('segundo o fornecedor, quantos chamados'), null);
  assert.equal(r(''), null);
  assert.equal(r(undefined), null);
});

const { resolverIdade } = require('./periodo');

test('idade do chamado: "mais de N dias" limita o fim, "menos de N" limita o começo', () => {
  assert.deepEqual(resolverIdade('em aberto ha mais de 30 dias', HOJE), { end_date: '2026-11-08' });
  assert.deepEqual(resolverIdade('chamados com mais de 2 semanas', HOJE), { end_date: '2026-11-24' });
  assert.deepEqual(resolverIdade('mais de 3 meses', HOJE), { end_date: '2026-09-08' });
  assert.deepEqual(resolverIdade('abertos ha menos de 7 dias', HOJE), { start_date: '2026-12-01' });
  assert.deepEqual(resolverIdade('mais de 1 ano', HOJE), { end_date: '2025-12-08' });
});

test('idade: outras frases com "mais de" não são idade', () => {
  assert.equal(resolverIdade('lojas com mais de 10 chamados', HOJE), null);
  assert.equal(resolverIdade('quantos chamados', HOJE), null);
});
