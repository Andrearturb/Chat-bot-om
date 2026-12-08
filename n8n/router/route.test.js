'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');

const { route, preservarEstado, normalizar, perguntaNova, foraDeEscopo, DOMINIOS_VALIDOS } = require('./route.js');

const TODOS = ['chamados_corretiva', 'chamados_preventiva', 'ativos', 'custos'];

const rotear = (chatInput, extra = {}) =>
  route({ chatInput, lastDomain: null, allowedDomains: TODOS, ...extra });

test('custo vence ativo e o qualificador vira filtro de conta razão', () => {
  assert.equal(rotear('quanto gastamos com ar condicionado').domain, 'custos');
  const corretiva = rotear('qual o custo de manutenção corretiva em agosto?');
  assert.equal(corretiva.domain, 'custos');
  assert.equal(corretiva.contaRazao, '41140014');
  const preventiva = rotear('custo de manutenção preventiva');
  assert.equal(preventiva.domain, 'custos');
  assert.equal(preventiva.contaRazao, '41140026');
  assert.equal(rotear('qual loja teve o maior custo de manutenção?').contaRazao, null);
});

test('verbo custar conta como entidade de custo', () => {
  // "Quanto custou o ar-condicionado?" respondia "180 ativos de climatização":
  // a lista tinha o substantivo custo e o verbo gastar, mas nao custar, e o
  // marcador de ativo vencia. Pergunta de dinheiro nao se responde com
  // contagem de inventario.
  assert.equal(rotear('Quanto custou o ar-condicionado?').domain, 'custos');
  assert.equal(rotear('quanto custa a manutenção da loja 4006?').domain, 'custos');
  assert.equal(rotear('quanto custaram os extintores?').domain, 'custos');
  assert.equal(rotear('quanto vai custar trocar os filtros?').domain, 'custos');
});

test('chamado vence ativo', () => {
  // Pergunta de chamado filtrada por categoria, não consulta de inventário.
  assert.equal(rotear('quantos chamados de ar condicionado?').domain, 'chamados_corretiva');
  assert.equal(rotear('quantos chamados estão abertos?').domain, 'chamados_corretiva');
});

test('ordem de serviço e solicitação no singular contam como chamado', () => {
  // A lista tinha "ordens?" e "solicitacoes?", que casam o plural e o radical,
  // mas nao "ordem" nem "solicitacao" — os dois singulares que o spec lista.
  assert.equal(rotear('qual o status da ordem de serviço 4412?').domain, 'chamados_corretiva');
  assert.equal(rotear('quantas solicitação de manutenção estão abertas?').domain, 'chamados_corretiva');
  assert.equal(rotear('liste as ordens de serviço de agosto').domain, 'chamados_corretiva');
  assert.equal(rotear('quantas solicitações foram concluídas?').domain, 'chamados_corretiva');
});

test('pergunta completa nao liga a dica, mesmo comecando por quais ou quantos', () => {
  // "Quais as lojas com maior gasto?" e pergunta propria, nao acompanhamento.
  // Ligar a dica aqui herdava praça e mês do turno anterior e devolvia um
  // ranking restrito a um mês como se fosse o ranking geral.
  assert.equal(rotear('Quais as lojas com maior gasto de manutenção?', { lastDomain: 'custos' }).followUpHint, false);
  assert.equal(rotear('Quantos são os extintores vencidos na loja 4006?', { lastDomain: 'ativos' }).followUpHint, false);
  assert.equal(rotear('Quais as lojas com mais chamados abertos?', { lastDomain: 'chamados_corretiva' }).followUpHint, false);
});

test('qualificador decide o subtipo do chamado', () => {
  assert.equal(rotear('quantos chamados preventivos foram concluídos?').domain, 'chamados_preventiva');
  assert.equal(rotear('quantos chamados corretivos?').domain, 'chamados_corretiva');
});

test('qualificador sozinho implica chamado e vence marcador de ativo', () => {
  assert.equal(rotear('liste as preventivas atrasadas da praça Natal').domain, 'chamados_preventiva');
  // Tem "climatizacao" (ativo) e "preventivas" (qualificador): é chamado preventivo.
  assert.equal(rotear('qual a periodicidade das preventivas de climatização?').domain, 'chamados_preventiva');
});

test('ativo sem outro marcador vai para o inventário', () => {
  assert.equal(rotear('quantos extintores existem na loja 4006?').domain, 'ativos');
  assert.equal(rotear('liste os purificadores da praça Natal').domain, 'ativos');
});

test('sem marcador usa o domínio anterior', () => {
  assert.equal(rotear('e na praça Natal?', { lastDomain: 'ativos' }).domain, 'ativos');
  assert.equal(rotear('e quantos desses tem na loja 4006?', { lastDomain: 'custos' }).domain, 'custos');
});

test('sem marcador e sem contexto é desconhecido', () => {
  assert.equal(rotear('qual a capital da França?').domain, 'desconhecido');
});

test('acento e caixa não alteram a rota', () => {
  assert.equal(rotear('QUANTOS CHAMADOS PREVENTIVOS?').domain, 'chamados_preventiva');
  assert.equal(rotear('quantos chamados preventivos?').domain, 'chamados_preventiva');
  assert.equal(normalizar('Climatização'), 'climatizacao');
});

// --- Review Focus ---

test('domain nulo das 117 linhas existentes não vira domínio', () => {
  // A coluna domain será criada depois das linhas; todas vêm nulas.
  for (const vazio of [null, undefined, '', '   ']) {
    assert.equal(rotear('e na praça Natal?', { lastDomain: vazio }).domain, 'desconhecido');
  }
});

test('lastDomain inválido é descartado', () => {
  // "service" era o nome do roteador antigo e não é domínio válido.
  for (const invalido of ['service', 'asset', 'chamados', 'qualquer_coisa']) {
    assert.equal(rotear('e na praça Natal?', { lastDomain: invalido }).domain, 'desconhecido');
  }
});

test('sem permissão o domínio reconhecido vira sem_acesso, não desconhecido', () => {
  const negado = rotear('quantos extintores na loja 4006?', { allowedDomains: [] });
  assert.equal(negado.domain, 'sem_acesso');
  assert.equal(negado.deniedDomain, 'ativos');

  const soAtivos = rotear('quantos chamados abertos?', { allowedDomains: ['ativos'] });
  assert.equal(soAtivos.domain, 'sem_acesso');
  assert.equal(soAtivos.deniedDomain, 'chamados_corretiva');

  // Desconhecido não é negado: não há domínio a negar.
  assert.equal(rotear('qual a capital da França?', { allowedDomains: [] }).domain, 'desconhecido');
});

test('mensagem vazia, nula ou só pontuação não lança', () => {
  for (const vazio of [null, undefined, '', '   ', '???', '...']) {
    assert.equal(rotear(vazio).domain, 'desconhecido');
    assert.equal(rotear(vazio, { lastDomain: 'ativos' }).domain, 'ativos');
  }
});

test('qualificadores contraditórios resolvem de forma determinística', () => {
  // Preventivo é testado primeiro, então vence. Regra documentada, não acidente.
  assert.equal(rotear('chamados corretivos e preventivos').domain, 'chamados_preventiva');
});

test('DOMINIOS_VALIDOS não inclui os resultados de controle', () => {
  assert.equal(DOMINIOS_VALIDOS.has('ativos'), true);
  assert.equal(DOMINIOS_VALIDOS.has('desconhecido'), false);
  assert.equal(DOMINIOS_VALIDOS.has('sem_acesso'), false);
});

// --- dica determinística de acompanhamento ---

test('acompanhamento no mesmo domínio liga a dica', () => {
  assert.equal(rotear('e na praça Natal?', { lastDomain: 'ativos' }).followUpHint, true);
  // A pergunta 4 do critério de aceite do marco.
  assert.equal(
    rotear('e quantos desses tem no salão de venda?', { lastDomain: 'ativos' }).followUpHint,
    true,
  );
  assert.equal(rotear('quantos desses foram concluídos?', { lastDomain: 'chamados_corretiva' }).followUpHint, true);
});

test('pergunta completa não é acompanhamento', () => {
  assert.equal(rotear('quantos extintores na loja 4006?', { lastDomain: 'ativos' }).followUpHint, false);
  assert.equal(rotear('quantos chamados estão abertos?', { lastDomain: 'chamados_corretiva' }).followUpHint, false);
});

test('a dica não atravessa troca de domínio', () => {
  // Parece acompanhamento, mas o domínio mudou: herdar filtro seria vazamento.
  const trocou = rotear('e quantos desses extintores tem?', { lastDomain: 'chamados_corretiva' });
  assert.equal(trocou.domain, 'ativos');
  assert.equal(trocou.followUpHint, false);
});

test('sem domínio anterior não há acompanhamento', () => {
  assert.equal(rotear('e quantos extintores tem?').followUpHint, false);
});

test('desconhecido e sem_acesso nunca ligam a dica', () => {
  assert.equal(rotear('qual a capital da França?').followUpHint, false);
  assert.equal(
    rotear('e na praça Natal?', { lastDomain: 'ativos', allowedDomains: [] }).followUpHint,
    false,
  );
});

// --- preservação de estado na troca de domínio ---

test('mesmo domínio preserva o estado inteiro', () => {
  const anterior = {
    domain: 'chamados_corretiva', praca: 'Natal', supplier: 'ONFLY',
    category: 'Climatização', year: 2026,
  };
  const mantido = preservarEstado(anterior, 'chamados_corretiva');

  assert.equal(mantido.praca, 'Natal');
  assert.equal(mantido.supplier, 'ONFLY');
  assert.equal(mantido.category, 'Climatização');
  assert.equal(mantido.year, 2026);
});

test('trocar de domínio preserva só os campos compartilhados', () => {
  const anterior = {
    domain: 'chamados_corretiva', praca: 'Natal', year: 2026, month: 8,
    supplier: 'ONFLY', category: 'Climatização', status: 'Concluído',
    analyst_responsible: 'Ana', selection_context: '{"lojas":["x"]}',
  };
  const mantido = preservarEstado(anterior, 'ativos');

  // Compartilhados sobrevivem: "e na praça Natal?" continua funcionando.
  assert.equal(mantido.praca, 'Natal');
  assert.equal(mantido.year, 2026);
  assert.equal(mantido.month, 8);
  // Específicos do domínio anterior não contaminam o novo.
  for (const vazou of ['supplier', 'category', 'status', 'analyst_responsible', 'selection_context']) {
    assert.equal(mantido[vazou], undefined, `${vazou} vazou para o domínio novo`);
  }
});

test('conta_razao de custos não vaza para ativos', () => {
  const anterior = { domain: 'custos', conta_razao: '41140014', praca: 'Natal' };
  const mantido = preservarEstado(anterior, 'ativos');

  assert.equal(mantido.conta_razao, undefined);
  assert.equal(mantido.praca, 'Natal');
});

test('estado anterior ausente ou sem domínio não lança', () => {
  for (const vazio of [null, undefined, {}]) {
    const mantido = preservarEstado(vazio, 'ativos');
    assert.equal(typeof mantido, 'object');
    assert.equal(mantido.praca, undefined);
  }
});

test('as 117 linhas sem domain são tratadas como troca de domínio', () => {
  // domain nulo: não há como saber de que domínio o estado é, então só o
  // compartilhado sobrevive.
  const anterior = { domain: null, praca: 'Natal', supplier: 'ONFLY' };
  const mantido = preservarEstado(anterior, 'ativos');

  assert.equal(mantido.praca, 'Natal');
  assert.equal(mantido.supplier, undefined);
});


// --- pergunta nova: descarta o estado anterior dos chamados corretivos ---

test('pedido completo e independente é pergunta nova', () => {
  for (const frase of [
    'quero os chamados em aberto e em atendimento do fornecedor Jaefson',
    'Liste os chamados da praça Natal',
    'me mostre os chamados do analista André Brito',
    'quantos chamados em aberto temos na praça Natal?',
    'quais chamados estão abertos há mais de 30 dias?',
    'Oi, quero todos os chamados em aberto e em atendimento com exceção dos de ar condicionado da praça do oeste do maranhão',
  ]) {
    assert.equal(perguntaNova(frase), true, frase);
  }
});

test('acompanhamento, ajuste de apresentação ou referência ao resultado não é pergunta nova', () => {
  for (const frase of [
    'agora só os do fornecedor Jaefson',
    'e na praça Natal?',
    'quantos desses foram concluídos?',
    'quero os chamados também da praça Trairi',
    'quero uma tabela com esses chamados',
    'quero os chamados da mesma praça',
    'quero ver os mesmos chamados com a coluna loja',
    'liste os chamados dessa praça',
    'mostre os chamados novamente',
    'quero os chamados de antes, os do resultado anterior',
    'adicione a coluna fornecedor',
    'tire os de ar condicionado',
    'quero a coluna fornecedor',
    'oi',
    '',
    null,
  ]) {
    assert.equal(perguntaNova(frase), false, String(frase));
  }
});

test('só chamados corretivos com estado no mesmo domínio recomeçam', () => {
  const frase = 'quero os chamados em aberto do fornecedor Jaefson';
  assert.equal(rotear(frase, { lastDomain: 'chamados_corretiva' }).freshStart, true);
  // Sem estado anterior não há o que descartar.
  assert.equal(rotear(frase, { lastDomain: null }).freshStart, false);
  // Outro domínio anterior: preservarEstado já descarta o específico.
  assert.equal(rotear(frase, { lastDomain: 'ativos' }).freshStart, false);
  // Os outros domínios têm interpretadores próprios e ficam de fora.
  assert.equal(rotear('quanto custou a manutenção de ar condicionado?', { lastDomain: 'custos' }).freshStart, false);
  assert.equal(
    rotear('quero os chamados preventivos da praça Natal', { lastDomain: 'chamados_preventiva' }).freshStart,
    false,
  );
});

test('acompanhamento no mesmo domínio nunca recomeça', () => {
  const r = rotear('agora só os do fornecedor Jaefson', { lastDomain: 'chamados_corretiva' });
  assert.equal(r.domain, 'chamados_corretiva');
  assert.equal(r.freshStart, false);
});

test('resultados sem domínio ou sem acesso não recomeçam', () => {
  assert.equal(rotear('qual a capital da França?', { lastDomain: 'chamados_corretiva' }).freshStart, false);
  assert.equal(
    rotear('quero os chamados do fornecedor X', { lastDomain: 'chamados_corretiva', allowedDomains: [] }).freshStart,
    false,
  );
});


// --- fora de escopo: o chat só consulta e só conhece o que já está registrado ---

test('pedido de alteração é fora de escopo (escrita)', () => {
  for (const frase of [
    'feche todos os chamados do fornecedor Jaefson',
    'Por favor, cancele o chamado 5387',
    'pode aprovar os chamados pendentes?',
    'quero fechar o chamado 123',
    'preciso encerrar os chamados da praça Natal',
    'abra um chamado para a loja 4006',
    'atribua os chamados da praça Natal ao André',
    'mude o status do chamado 10 para concluído',
    'apague o chamado 55',
    'crie um chamado novo de ar condicionado',
    'reabra os chamados concluídos ontem',
    'Poderia finalizar os chamados do Jaefson?',
  ]) {
    assert.equal(foraDeEscopo(frase), 'escrita', frase);
  }
});

test('previsão, prazo e atraso são fora de escopo (sem dado)', () => {
  for (const frase of [
    'quais chamados vão atrasar na semana que vem?',
    'qual a previsão de chamados para o próximo mês?',
    'quantos chamados vamos ter amanhã?',
    'quais chamados estão atrasados?',
    'chamados com SLA estourado',
    'projete os chamados do ano que vem',
    'quais chamados estão vencidos?',
    'qual o prazo dos chamados em aberto?',
  ]) {
    assert.equal(foraDeEscopo(frase), 'previsao', frase);
  }
});

test('consultas legítimas com as mesmas palavras não são fora de escopo', () => {
  for (const frase of [
    'quais chamados foram concluídos em julho?',
    'quantos chamados foram cancelados?',
    'quero os chamados aprovados',
    'quero os chamados para aprovar',
    'quantos chamados estão abertos?',
    'quero os chamados que o André fechou',
    'chamados criados em agosto',
    'liste os chamados atribuídos ao André',
    'qual analista mais fechou chamados?',
    'crie uma tabela dos chamados em aberto',
    'remova a coluna fornecedor',
    'todos os chamados em aberto, exclua os de ar condicionado',
    'quantos chamados foram abertos em julho?',
    'chamados abertos há mais de 30 dias',
    'compare os chamados do mês passado com este mês',
    '',
    null,
  ]) {
    assert.equal(foraDeEscopo(frase), null, String(frase));
  }
});

test('fora de escopo vira assunto desconhecido com o motivo, sem consultar nada', () => {
  const escrita = rotear('feche todos os chamados do fornecedor Jaefson', { lastDomain: 'chamados_corretiva' });
  assert.equal(escrita.domain, 'desconhecido');
  assert.equal(escrita.motivo, 'escrita');
  assert.equal(escrita.freshStart, false);
  const previsao = rotear('quais chamados vão atrasar na semana que vem?');
  assert.equal(previsao.domain, 'desconhecido');
  assert.equal(previsao.motivo, 'previsao');
  // Consulta comum não carrega motivo.
  assert.equal(rotear('quantos chamados estão abertos?').motivo, null);
  assert.equal(rotear('qual a capital da França?').motivo, null);
});

test('fora de escopo vale mesmo sem permissão: a resposta não revela dado algum', () => {
  const r = rotear('cancele o chamado 5387', { allowedDomains: [] });
  assert.equal(r.domain, 'desconhecido');
  assert.equal(r.motivo, 'escrita');
});

test('refinar chamados com "ar condicionado" fica nos chamados, em vez de ir para os ativos', () => {
  for (const frase of [
    'agora só os de ar condicionado',
    'e os de climatização?',
    'dentro desses, os de ar-condicionado',
  ]) {
    const r = rotear(frase, { lastDomain: 'chamados_corretiva' });
    assert.equal(r.domain, 'chamados_corretiva', frase);
  }
});

test('"ar condicionado" sem conversa de chamados continua indo para os ativos', () => {
  assert.equal(rotear('quantos ar condicionado temos na loja 4006?').domain, 'ativos');
  assert.equal(rotear('agora só os de ar condicionado', { lastDomain: 'ativos' }).domain, 'ativos');
  assert.equal(rotear('agora só os de ar condicionado').domain, 'ativos');
});

test('equipamento inequívoco continua sendo outro assunto mesmo no meio de chamados', () => {
  assert.equal(rotear('agora quantos extintores tem na loja 4006?', { lastDomain: 'chamados_corretiva' }).domain, 'ativos');
  assert.equal(rotear('e o inventário de ar condicionado?', { lastDomain: 'chamados_corretiva' }).domain, 'ativos');
  assert.equal(rotear('quantos splits de ar condicionado tem?', { lastDomain: 'chamados_corretiva' }).domain, 'ativos');
});

test('pergunta de ar condicionado sem marcador de continuidade não é refinamento', () => {
  assert.equal(rotear('quantos ar condicionado temos?', { lastDomain: 'chamados_corretiva' }).domain, 'ativos');
});

test('sinais fracos de chamado: sem dizer "chamado", abertos/visitas/fornecedor levam aos chamados', () => {
  for (const frase of [
    'quantos tão abertos agora?',
    'quantas visitas foram realizadas em novembro?',
    'quais os concluídos de ontem?',
    'pendentes de aprovação',
    'ranking de fornecedores',
    'qual o tempo médio de conclusão em Natal?',
    'prazo médio de resolução por praça',
    'chamados', // já nomeia
  ]) {
    assert.equal(rotear(frase).domain, 'chamados_corretiva', frase);
  }
});

test('sinais fracos não roubam assuntos que já têm entidade própria', () => {
  assert.equal(rotear('quanto gastamos com o fornecedor X?').domain, 'custos');
  assert.equal(rotear('extintores abertos na loja 4006').domain, 'ativos');
  assert.equal(rotear('quantas preventivas concluídas?').domain, 'chamados_preventiva');
  assert.equal(rotear('qual a capital da França?').domain, 'desconhecido');
  assert.equal(rotear('oi').domain, 'desconhecido');
});

test('"me encaminhe", "mande" e "envie" abrem pedido novo como "me mostre"', () => {
  for (const frase of [
    'me encaminhe os chamados que tenham o fornecedor Alessandro',
    'Encaminhar todos os chamados em aberto da praça de Natal',
    'mande os chamados em atendimento do fornecedor X',
    'envie a lista de chamados em aberto',
  ]) {
    assert.equal(perguntaNova(frase), true, frase);
  }
});

test('pedido de apresentação continua sendo continuação, mesmo com "mande"', () => {
  for (const frase of ['mande em tabela', 'mande em formato de lista', 'encaminhe em tabela os chamados']) {
    assert.equal(perguntaNova(frase), false, frase);
  }
});

test('"máquina" sozinha é ativo', () => {
  assert.equal(rotear('qual o modelo da maquina da loja do cidade atacadão?').domain, 'ativos');
  assert.equal(rotear('me encaminhe a lista das maquinas', { lastDomain: 'ativos' }).domain, 'ativos');
});

test('"em atendimento" é status, não o substantivo chamado: "me mande o em aberto e em atendimento" continua', () => {
  assert.equal(perguntaNova('me mande o em aberto e em atendimento'), false);
  assert.equal(perguntaNova('me mande os chamados em aberto e em atendimento'), true);
});
