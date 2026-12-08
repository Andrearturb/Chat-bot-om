'use strict';

// Resolve períodos relativos ("ontem", "mês passado", "últimos 7 dias", "primeiro
// semestre") a partir da data de hoje. O interpretador (LLM) não sabe que dia é hoje:
// "últimos 7 dias" virava março, e "ontem" virava a palavra "yesterday" no lugar da data,
// o que o backend rejeitava e o chat respondia com erro. Datas são contas, não
// interpretação: aqui são feitas de forma determinística. Fonte única — o nó "Mesclar
// Estado da Consulta" do n8n recebe este trecho por add_datas_relativas.py.
//
// Nada acima do marcador de fim da lógica pura pode mencionar as globais do n8n.

const NUMEROS_ORDINAIS = {
  primeiro: 1, segundo: 2, terceiro: 3, quarto: 4, '1': 1, '2': 2, '3': 3, '4': 4,
};

// "1o" e "1º" (normalizado) viram "1"; "primeiro" não pode perder o "o" final.
function ordinal(token) {
  return NUMEROS_ORDINAIS[String(token).replace(/^(\d)o$/, '$1')];
}

function doisDigitos(n) {
  return String(n).padStart(2, '0');
}

function iso(ano, mes, dia) {
  return `${ano}-${doisDigitos(mes)}-${doisDigitos(dia)}`;
}

function isoDeData(d) {
  return iso(d.getFullYear(), d.getMonth() + 1, d.getDate());
}

function somarDias(d, dias) {
  const r = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  r.setDate(r.getDate() + dias);
  return r;
}

function ultimoDiaDoMes(ano, mes) {
  return new Date(ano, mes, 0).getDate();
}

function intervalo(inicio, fim) {
  return { start_date: isoDeData(inicio), end_date: isoDeData(fim) };
}

function mesRelativo(hoje, deslocamento) {
  const d = new Date(hoje.getFullYear(), hoje.getMonth() + deslocamento, 1);
  return { year: d.getFullYear(), month: d.getMonth() + 1 };
}

// Entrada: texto já sem acento e em minúsculas. Saída: null (nada a resolver) ou um dos
// formatos { start_date, end_date } | { year } | { year, month }.
function resolverPeriodo(texto, hoje) {
  const t = String(texto || '');
  const base = new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate());
  const anoTexto = (t.match(/\b(20\d{2})\b/) || [])[1];
  const anoExplicito = anoTexto ? Number(anoTexto) : null;

  // "últimos N dias/semanas/meses": N unidades terminando hoje, hoje incluído.
  let m = t.match(/\bultim[oa]s (\d{1,3}) (dias?|semanas?|meses|mes)\b/);
  if (m) {
    const n = Number(m[1]);
    if (n >= 1) {
      if (/^dia/.test(m[2])) return intervalo(somarDias(base, -(n - 1)), base);
      if (/^semana/.test(m[2])) return intervalo(somarDias(base, -(n * 7 - 1)), base);
      const inicio = new Date(base.getFullYear(), base.getMonth() - n, base.getDate() + 1);
      return intervalo(inicio, base);
    }
  }

  if (/\banteontem\b/.test(t)) return intervalo(somarDias(base, -2), somarDias(base, -2));
  if (/\bontem\b/.test(t)) return intervalo(somarDias(base, -1), somarDias(base, -1));
  if (/\bhoje\b/.test(t)) return intervalo(base, base);

  // Semana de segunda a domingo.
  const diasDesdeSegunda = (base.getDay() + 6) % 7;
  const segundaAtual = somarDias(base, -diasDesdeSegunda);
  if (/\b(?:semana passada|ultima semana|semana anterior)\b/.test(t)) {
    return intervalo(somarDias(segundaAtual, -7), somarDias(segundaAtual, -1));
  }
  if (/\b(?:esta|essa|nesta|nessa) semana\b|\bsemana atual\b/.test(t)) {
    return intervalo(segundaAtual, base);
  }

  if (/\b(?:mes passado|ultimo mes|mes anterior)\b/.test(t)) return mesRelativo(base, -1);
  if (/\b(?:este|esse|neste|nesse) mes\b|\bmes atual\b|\bmes corrente\b/.test(t)) {
    return mesRelativo(base, 0);
  }

  if (/\b(?:ano passado|ultimo ano|ano anterior)\b/.test(t)) return { year: base.getFullYear() - 1 };
  if (/\b(?:este|esse|neste|nesse) ano\b|\bano atual\b|\bano corrente\b/.test(t)) {
    return { year: base.getFullYear() };
  }

  const ano = anoExplicito || base.getFullYear();

  m = t.match(/\b(primeiro|segundo|1o|2o|1|2)\s*(?:o|º)?\s*semestre\b/);
  if (m) {
    const n = ordinal(m[1]);
    return n === 1
      ? { start_date: iso(ano, 1, 1), end_date: iso(ano, 6, 30) }
      : { start_date: iso(ano, 7, 1), end_date: iso(ano, 12, 31) };
  }

  m = t.match(/\b(primeiro|segundo|terceiro|quarto|1o|2o|3o|4o|1|2|3|4)\s*(?:o|º)?\s*trimestre\b/);
  if (m) {
    const n = ordinal(m[1]);
    const mesIni = (n - 1) * 3 + 1;
    const mesFim = mesIni + 2;
    return {
      start_date: iso(ano, mesIni, 1),
      end_date: iso(ano, mesFim, ultimoDiaDoMes(ano, mesFim)),
    };
  }
  if (/\b(?:trimestre passado|ultimo trimestre)\b/.test(t) || /\b(?:este|esse|neste|nesse) trimestre\b/.test(t)) {
    const atual = Math.floor(base.getMonth() / 3);
    const desloc = /passado|ultimo/.test(t) ? -1 : 0;
    const indice = atual + desloc;
    const anoTri = base.getFullYear() + Math.floor(indice / 4);
    const tri = ((indice % 4) + 4) % 4;
    const mesIni = tri * 3 + 1;
    const mesFim = mesIni + 2;
    return {
      start_date: iso(anoTri, mesIni, 1),
      end_date: iso(anoTri, mesFim, ultimoDiaDoMes(anoTri, mesFim)),
    };
  }

  return null;
}

// Idade do chamado: "em aberto há mais de 30 dias" = criados até 30 dias atrás;
// "menos de 7 dias" = criados de 7 dias para cá. Devolve só o lado que a frase limita.
function resolverIdade(texto, hoje) {
  const m = String(texto || '').match(/\b(mais|menos) de (\d{1,4}) (dias?|semanas?|meses|mes|anos?)\b/);
  if (!m) return null;
  const n = Number(m[2]);
  if (n < 1) return null;
  const base = new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate());
  let limite;
  if (/^dia/.test(m[3])) limite = somarDias(base, -n);
  else if (/^semana/.test(m[3])) limite = somarDias(base, -n * 7);
  else if (/^mes/.test(m[3])) limite = new Date(base.getFullYear(), base.getMonth() - n, base.getDate());
  else limite = new Date(base.getFullYear() - n, base.getMonth(), base.getDate());
  return m[1] === 'mais' ? { end_date: isoDeData(limite) } : { start_date: isoDeData(limite) };
}

// --- fim da lógica pura; nada abaixo desta linha é injetado no n8n ---
module.exports = { resolverPeriodo, resolverIdade };
