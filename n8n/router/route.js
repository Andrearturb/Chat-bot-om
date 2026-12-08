'use strict';

// Fonte única do roteador. O nó "Roteamento da Consulta" do n8n é artefato
// gerado: add_asset_query_branch.py injeta este arquivo e acrescenta o invólucro
// que lê a entrada do nó e devolve o item de saída. Editar o nó na interface do
// n8n faz o teste de contrato falhar — edite aqui.
//
// Nada acima do marcador de fim da lógica pura pode mencionar as globais do n8n,
// nem como exemplo em comentário: o teste de contrato procura o texto literal.

const ENTIDADES = {
  // Substantivo e verbo: a lista original tinha "custo" e "gastou" mas nao
  // "custou", e "Quanto custou o ar-condicionado?" caia no inventario.
  custo: /\b(custos?|cust(?:a|am|ou|aram|ar|ando)|gastos?|gast(?:a|am|ou|aram|ar|ando|amos)|despesas?)\b/,
  // "ordens?" casava o plural e o radical mas nao "ordem", e "solicitacoes?"
  // nao casava "solicitacao" — os dois singulares que o spec lista.
  chamado: /\b(chamados?|tickets?|ord(?:em|ens) de servico|solicitac(?:ao|oes)|atendimentos?)\b/,
  ativo: /\b(ativos?|equipamentos?|inventario|climatizacao|climatizadores?|ar(?:es)?[ -]?condicionad[oa]s?|maquinas?|splits?|extintores?|incendio|purificadores?|gelagua|bebedouros?|filtros? de agua|btus?)\b/,
};

// Sinais fracos de chamado: palavras que só existem nesse assunto, mas não o nomeiam. Só valem
// quando nenhuma entidade (custo, chamado, ativo) apareceu — "quantos tão abertos agora?" e
// "quantas visitas foram feitas em novembro?" não dizem "chamado" e caíam em "não identifiquei".
const CHAMADO_FRACO = new RegExp(
  '\\b(?:em aberto|abert[oa]s|visitas?|visitad[oa]s?|concluid[oa]s?|' +
  'pendentes? de aprovacao|nao aprovad[oa]s?|' +
  '(?:tempo|prazo)s? medios?|tempo de (?:conclusao|resolucao|atendimento)|' +
  'fornecedor(?:es)?|analistas?|requisitantes?|solicitantes?)\\b',
);

const QUALIFICADORES = {
  preventivo: /\b(preventivas?|preventivos?)\b/,
  corretivo: /\b(corretivas?|corretivos?)\b/,
};

const CONTA_RAZAO = { corretivo: '41140014', preventivo: '41140026' };

// Salvaguarda determinística de continuidade, herdada do roteador antigo: uma
// pergunta curta de acompanhamento ("e na praça Natal?", "quantos desses...")
// deve herdar os filtros do turno anterior mesmo que o modelo esqueça de marcar
// follow_up. Sem isso, a pergunta de acompanhamento vira consulta nova e perde
// os filtros, que era o defeito que o hint de ativos já corrigia.
// Os padroes tem de ser marcadores de continuidade, nao aberturas comuns de
// pergunta. "quais as..." e "quantos sao..." abrem perguntas completas: ligavam
// a dica em "Quais as lojas com maior gasto?" e o turno herdava praca e mes do
// anterior, devolvendo um ranking de um mes como se fosse o ranking geral.
const ACOMPANHAMENTO = [
  // "E na praça Natal?" — o "e" inicial retoma o turno anterior.
  /^e\b/,
  // Deiticos que so significam algo em relacao ao que ja foi perguntado.
  /\b(desses?|dessas?|dos ativos|das maquinas|mesma loja|nesse local|la)\b/,
];

// Pergunta nova: o usuário recomeça o assunto com um pedido completo. O estado da
// conversa é cumulativo, e o modelo deixava a praça da pergunta anterior ativa em
// "quero os chamados em aberto do fornecedor X", devolvendo lista vazia. Pedir ao
// modelo que decida isso não funcionou (ele respondia "continuação" mesmo com o
// exemplo quase idêntico no prompt), então a decisão é determinística e
// conservadora: só recomeça quando a mensagem ABRE como pedido, NOMEIA os chamados
// e não traz nenhum marcador de continuidade. Na dúvida, continua como antes.
const ABERTURA_PEDIDO = new RegExp(
  '^(?:(?:oi|ola|bom dia|boa tarde|boa noite|por favor|pf)[,!. ]+)*' +
  '(?:quero|queria|gostaria|preciso|liste|lista|listar|' +
  'me (?:mostre|mostra|traga|traz|de|passe|envie|diga|encaminhe|encaminha|mande|manda|' +
  'reencaminhe|reenvie)|' +
  // Quem escreve "me encaminhe os chamados do fornecedor X" está pedindo uma lista nova.
  'encaminhe|encaminhar|encaminha|mande|mandar|envie|enviar|' +
  'mostre|mostrar|traga|exiba|exibir|' +
  'quais|quantos|quantas)\\b',
);

// Palavras que só fazem sentido em relação ao resultado que está na tela, ou que
// pedem para mexer na apresentação em vez de fazer outra pergunta.
const CONTINUIDADE = new RegExp(
  '\\b(?:agora|tambem|alem disso|dentro d(?:isso|esses|essas)|' +
  'nele?s|nela?s|dele?s|dela?s|' +
  'd?ess[ae]s?|d?aquel[ae]s?|d?isso|nesse?s?|nessa?s?|' +
  'mesm[oa]s?|novamente|de novo|anterior|acima|' +
  'adicione|acrescente|inclua|tire|retire|remova|mantenha|troque|mude|' +
  'colunas?|tabela|' +
  '(?:so|apenas|somente) (?:os|as|de|do|da))\\b',
);

const DOMINIOS_VALIDOS = new Set([
  'chamados_corretiva', 'chamados_preventiva', 'ativos', 'custos',
]);

// Dimensões que fazem sentido nos quatro domínios e por isso sobrevivem à troca
// de assunto: é o que mantém "e na praça Natal?" funcionando. Tudo que não está
// aqui é específico de um domínio e é descartado ao trocar, para que um
// fornecedor de chamado não contamine um ranking de custo.
const CAMPOS_COMPARTILHADOS = new Set([
  'praca', 'store_name', 'start_date', 'end_date', 'year', 'month',
  'date_field', 'group_by', 'limit', 'list_limit', 'sort_by', 'sort_order',
  'query_shape', 'response_format',
]);

function normalizar(valor) {
  return String(valor == null ? '' : valor)
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase();
}

function detectar(texto) {
  const v = normalizar(texto);
  // Precedência de entidade: custo, chamado, ativo. "Chamados de ar
  // condicionado" é chamado filtrado por categoria, não inventário.
  const entidade = ENTIDADES.custo.test(v) ? 'custo'
    : ENTIDADES.chamado.test(v) ? 'chamado'
    : ENTIDADES.ativo.test(v) ? 'ativo'
    : CHAMADO_FRACO.test(v) ? 'chamado'
    : null;
  const qualificador = QUALIFICADORES.preventivo.test(v) ? 'preventivo'
    : QUALIFICADORES.corretivo.test(v) ? 'corretivo'
    : null;
  return { entidade, qualificador };
}

function dominioDeChamado(qualificador) {
  return qualificador === 'preventivo' ? 'chamados_preventiva' : 'chamados_corretiva';
}

function pareceAcompanhamento(texto) {
  const v = normalizar(texto).replace(/\s+/g, ' ').trim();
  return ACOMPANHAMENTO.some((padrao) => padrao.test(v));
}

function perguntaNova(texto) {
  const v = normalizar(texto).replace(/\s+/g, ' ').trim();
  // O substantivo tem de ser o próprio chamado: "em atendimento" é status, e "me mande o em
  // aberto e em atendimento" é continuação (mesma praça), não um pedido novo.
  return ABERTURA_PEDIDO.test(v)
    && new RegExp('\\b' + SUBSTANTIVO_CHAMADO + '\\b').test(v)
    && !CONTINUIDADE.test(v)
    && !pareceAcompanhamento(v);
}

// Fora de escopo: o chat só CONSULTA, e só conhece o que já está registrado. Sem esta
// checagem, "feche todos os chamados do fornecedor X" virava a listagem dos concluídos
// ("Foram concluídos 175 chamados", que parece que fechou) e "quais estão atrasados?"
// virava a listagem dos abertos, como se houvesse prazo. A resposta é fixa e traz
// exemplos do que dá para perguntar; o modelo nem é chamado.
//
// Conservador de propósito: verbos de alteração só valem no IMPERATIVO/INFINITIVO logo no
// começo da mensagem e perto de "chamado", para não confundir com "concluídos",
// "cancelados", "quero os chamados para aprovar" ou "crie uma tabela dos chamados".
const PREFIXO_PEDIDO =
  '(?:(?:oi|ola|bom dia|boa tarde|boa noite|por favor|pf)[,!. ]+)*' +
  '(?:(?:voce )?(?:pode|poderia|consegue|conseguiria) |quero que (?:voce )?|quero |queria |' +
  'preciso |gostaria de |favor )?';
const SUBSTANTIVO_CHAMADO = '(?:chamados?|tickets?|solicitac(?:ao|oes)|ordens?)';
const ESCRITA = [
  new RegExp(
    '^' + PREFIXO_PEDIDO +
    '(?:fech|encerr|conclu|finaliz|cancel|aprov|reprov|reabr|cri|cadastr|edit|alter|atualiz|' +
    'apag|delet|atribu|reatribu|transfir)(?:e|a|ue|ar|ir|er)\\b' +
    '(?: [\\w-]+){0,2} ' + SUBSTANTIVO_CHAMADO + '\\b',
  ),
  new RegExp(
    '^' + PREFIXO_PEDIDO + 'abr(?:a|ir) (?:um|uma|novo|nova)(?: [\\w-]+)? ' +
    SUBSTANTIVO_CHAMADO + '\\b',
  ),
  new RegExp(
    '^' + PREFIXO_PEDIDO +
    '(?:mud|alter|atualiz)(?:e|ar) (?:o |a )?' +
    '(?:status|responsavel|analista|fornecedor|prioridade)\\b.*\\b' + SUBSTANTIVO_CHAMADO + '\\b',
  ),
];
// Não existe prazo/SLA nem previsão nos dados: só o que já aconteceu.
const FUTURO = new RegExp(
  '\\b(?:' +
  '(?:vao|vai|vamos) (?:atrasar|estourar|vencer|ficar atrasad\\w+|ter|abrir|chegar|aumentar|diminuir)|' +
  'previs(?:ao|oes|to|tos)|prever|preveja|projec(?:ao|oes)|proje(?:te|tar)|' +
  '(?:semana|mes|ano) que vem|proxim[oa]s? (?:semana|mes|ano|dias?|trimestre)|amanha' +
  ')\\b',
);
// Atraso e prazo só valem como "sem dado" nos chamados corretivos. Preventivas têm
// o próprio conceito de atraso e ativos têm validade ("extintores vencidos"): ali a
// pergunta segue para o interpretador do domínio.
const PRAZO = new RegExp(
  '\\b(?:sla|prazos?|atrasad[oa]s?|atrasos?|vencid[oa]s?|vencem|vence|estourad[oa]s?)\\b',
);

function foraDeEscopo(texto) {
  const v = normalizar(texto).replace(/\s+/g, ' ').trim();
  if (ESCRITA.some((padrao) => padrao.test(v))) return 'escrita';
  if (FUTURO.test(v)) return 'previsao';
  if (
    PRAZO.test(v) && ENTIDADES.chamado.test(v)
    && !QUALIFICADORES.preventivo.test(v) && !ENTIDADES.ativo.test(v)
  ) return 'previsao';
  return null;
}

// "Ar condicionado" e "climatização" são ao mesmo tempo equipamento (ativos) e categoria de
// chamado. Sozinhos, ficam com os ativos; mas dentro de uma conversa de chamados, um
// refinamento ("agora só os de ar condicionado", "e os de climatização?") é filtro do que
// já está na tela, e mandar para os ativos perdia a conversa (ou negava acesso). Só vale para
// essas palavras ambíguas: "agora quantos extintores tem?" continua sendo outro assunto.
const AMBIGUA_COM_CATEGORIA = new RegExp(
  '\\b(?:climatizacao|ar(?:es)?[ -]?condicionad[oa]s?|climatizadores?)\\b',
);

function refinaChamadoAnterior(texto, anterior) {
  if (anterior !== 'chamados_corretiva' && anterior !== 'chamados_preventiva') return false;
  const v = normalizar(texto).replace(/\s+/g, ' ').trim();
  const semAmbigua = v.replace(new RegExp(AMBIGUA_COM_CATEGORIA.source, 'g'), ' ');
  if (!AMBIGUA_COM_CATEGORIA.test(v) || ENTIDADES.ativo.test(semAmbigua)) return false;
  return CONTINUIDADE.test(v) || pareceAcompanhamento(v);
}

function route({ chatInput, lastDomain, allowedDomains } = {}) {
  // Antes de qualquer domínio ou permissão: a resposta é fixa e não revela dado algum.
  const motivo = foraDeEscopo(chatInput);
  if (motivo) {
    return {
      domain: 'desconhecido', contaRazao: null, deniedDomain: null,
      followUpHint: false, freshStart: false, motivo,
    };
  }
  const { entidade, qualificador } = detectar(chatInput);
  const anterior = typeof lastDomain === 'string' && DOMINIOS_VALIDOS.has(lastDomain.trim())
    ? lastDomain.trim()
    : null;

  let dominio = null;
  let contaRazao = null;

  if (entidade === 'custo') {
    dominio = 'custos';
    contaRazao = qualificador ? CONTA_RAZAO[qualificador] : null;
  } else if (entidade === 'chamado' || qualificador) {
    dominio = dominioDeChamado(qualificador);
  } else if (entidade === 'ativo') {
    dominio = refinaChamadoAnterior(chatInput, anterior) ? anterior : 'ativos';
  } else if (anterior) {
    dominio = anterior;
  }

  if (!dominio) {
    return { domain: 'desconhecido', contaRazao: null, deniedDomain: null, followUpHint: false, freshStart: false, motivo: null };
  }

  const permitidos = Array.isArray(allowedDomains) ? allowedDomains : [];
  if (!permitidos.includes(dominio)) {
    return { domain: 'sem_acesso', contaRazao: null, deniedDomain: dominio, followUpHint: false, freshStart: false, motivo: null };
  }
  // A dica só vale quando há estado anterior no MESMO domínio: herdar filtros de
  // outro assunto é o vazamento que preservarEstado existe para evitar.
  const followUpHint = anterior === dominio && pareceAcompanhamento(chatInput);
  // Só os chamados corretivos, e só quando há estado deles para descartar.
  const freshStart = anterior === dominio && dominio === 'chamados_corretiva'
    && perguntaNova(chatInput);
  return { domain: dominio, contaRazao, deniedDomain: null, followUpHint, freshStart, motivo: null };
}

function preservarEstado(estadoAnterior, dominioNovo) {
  const anterior = estadoAnterior && typeof estadoAnterior === 'object' ? estadoAnterior : {};
  const dominioAnterior = typeof anterior.domain === 'string' ? anterior.domain.trim() : '';
  if (dominioAnterior && dominioAnterior === dominioNovo) return { ...anterior };
  // Domínio mudou, ou o estado é antigo e não registra domínio: só o
  // compartilhado atravessa.
  const mantido = {};
  for (const campo of CAMPOS_COMPARTILHADOS) {
    if (anterior[campo] !== undefined && anterior[campo] !== null) mantido[campo] = anterior[campo];
  }
  return mantido;
}

// --- fim da lógica pura; nada abaixo desta linha é injetado no n8n ---
module.exports = {
  route, preservarEstado, detectar, normalizar, pareceAcompanhamento, perguntaNova, foraDeEscopo,
  DOMINIOS_VALIDOS, CAMPOS_COMPARTILHADOS, CONTA_RAZAO,
};
