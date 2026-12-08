r"""Métricas no chat: média por período, percentual e tempo médio.

Uso: python n8n/add_metricas.py workflow-atual.json workflow-novo.json

O que o usuário pode perguntar (o número sai do SQL do backend, nunca do modelo):

- Média: "qual a média de chamados abertos na praça do RN?" (padrão: por mês), "média por semana",
  "média diária", "média anual", "média por mês de cada praça".
- Percentual: "qual o percentual de chamados concluídos?", "% dos chamados de Natal em relação
  ao total", "participação de cada praça", "porcentagem por categoria".
- Tempo médio: "tempo médio de conclusão", "quanto tempo leva até a visita?", "tempo médio por
  praça" (dias entre a abertura e a conclusão, ou a visita).

Palavras de variação (aumento, queda, comparar…) continuam sendo comparação: o percentual de
variação já vem dela.

Mesclar Estado da Consulta: detecta a métrica na mensagem e acerta a forma da consulta (média e
tempo médio nunca são listagem nem agrupamento por mês). Montar Resposta Final: frase própria para
contagem e coluna extra nas tabelas de agrupamento/ranking.

Idempotente. A métrica vale só para a pergunta em que foi pedida (não vai para a Data Table).
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

MESCLA_CABECALHO = "// ==================================================\n// MÉTRICAS: MÉDIA, PERCENTUAL E TEMPO MÉDIO"
MESCLA_ANCORA = "// ==================================================\n// RETORNO"

BLOCO_MESCLA = r"""// ==================================================
// MÉTRICAS: MÉDIA, PERCENTUAL E TEMPO MÉDIO
// ==================================================
//
// "Qual a média de chamados por semana em Natal?", "qual o percentual de concluídos?", "tempo
// médio de conclusão por praça". O número é calculado no backend (SQL); aqui só se decide que a
// pergunta é uma métrica e qual. Palavras de variação (aumento, queda, comparar…) continuam
// sendo comparação, que já traz o percentual de variação.

const textoMetrica = mensagemAtualNormalizada;

const pedeVariacao =
  /\b(?:variacao|variou|aumento|aumentou|queda|caiu|cresceu|crescimento|reducao|diferenca|comparad[oa]s?|comparar|compare|comparacao|vs|versus)\b/
    .test(textoMetrica);

const pedeTempoMedio =
  /\b(?:tempo|prazo)s? medios?\b|\b(?:tempo|prazo)s? (?:de|para|ate) (?:a |o )?(?:conclusao|conclusoes|resolucao|resolver|concluir|solucao|fechamento|fechar|visita|visitar)\b|\bem quanto tempo\b|\bquanto tempo (?:em media )?(?:leva|levam|demora|demoram|levou)\b|\bquanto tempo em media\b|\bmedia de dias\b|\bdias? em media\b/
    .test(textoMetrica);

const pedePercentual =
  /\bpercentual\b|\bpercentuais\b|\bporcentage(?:m|ns)\b|\bproporcao\b|\bproporcoes\b|\bparticipacao\b|\bpor cento\b|%/
    .test(textoMetrica);

const pedeMedia = /\bmedias?\b/.test(textoMetrica);

let metricaPedida = null;
if (pedeTempoMedio) {
  metricaPedida = 'avg_days';
} else if (pedePercentual) {
  metricaPedida = 'percent';
} else if (pedeMedia) {
  metricaPedida = 'average';
}

if (
  intent === 'analytical_query' &&
  metricaPedida &&
  !estado.ticket &&
  !pedeVariacao
) {
  // "Em relação ao total" o modelo lê como comparação (e monta um item inválido: 422). Sem
  // palavra de variação ou "comparar", a pergunta é de métrica e a comparação é descartada.
  // Só count, group e ranking carregam métrica. Média e tempo médio não combinam com agrupar por
  // mês/ano ("média por mês" é a unidade da média, não um agrupamento).
  // "Por semana" / "por dia" o modelo devolve como group_by (week, day), que o backend não
  // agrupa (422). Numa média isso é a unidade; fora dela, sem dimensão válida não há grupo.
  const DIMENSOES_AGRUPAVEIS = [
    'praca', 'store_name', 'analyst_responsible', 'supplier', 'requester',
    'category', 'subcategory', 'status', 'month', 'year',
  ];
  if (estado.group_by && !DIMENSOES_AGRUPAVEIS.includes(estado.group_by)) {
    estado.group_by = null;
  }

  const agrupamentoTemporal = ['month', 'year'].includes(estado.group_by);
  const agrupada =
    ['group', 'ranking'].includes(queryShape) &&
    estado.group_by &&
    !(metricaPedida !== 'percent' && agrupamentoTemporal);

  if (!agrupada) {
    queryShape = 'count';
    estado.group_by = null;
    estado.limit = null;
  }

  // O alvo que o modelo pôs num item da comparação ("Natal" de "Natal em relação ao total") é o
  // filtro da pergunta; sem isto a comparação some e a métrica sai sobre tudo.
  if (queryShape === 'comparison' || (comparison && Array.isArray(comparison.items))) {
    const alvo = (comparison?.items ?? []).find((item) => item && item.value);
    const CAMPOS_ESCOPO = [
      'praca', 'store_name', 'location_term', 'analyst_responsible',
      'supplier', 'requester', 'category', 'subcategory',
    ];
    if (alvo && CAMPOS_ESCOPO.includes(comparison.dimension) && !estado[comparison.dimension]) {
      estado[comparison.dimension] = alvo.value;
    }
  }

  estado.list_limit = null;
  estado.list_offset = null;
  estado.sort_by = null;
  estado.sort_order = null;
  responseFormat = null;
  comparison = null;
  selectionContext = null;

  estado.metric = metricaPedida;
  estado.metric_unit = null;
  estado.percent_of = null;
  estado.days_to = null;

  if (metricaPedida === 'average') {
    const UNIDADES_METRICA = {
      dia: 'day', diaria: 'day', diario: 'day',
      semana: 'week', semanal: 'week',
      mes: 'month', mensal: 'month',
      ano: 'year', anual: 'year',
    };
    const unidade =
      textoMetrica.match(/\b(?:por|ao|a cada|cada)\s+(dia|semana|mes|ano)\b/) ||
      textoMetrica.match(/\b(diari[ao]|semanal|mensal|anual)\b/);
    estado.metric_unit = unidade ? UNIDADES_METRICA[unidade[1]] ?? null : null;

    // "Chamados abertos" ou "concluídos" por período é o evento, não a situação de hoje: a média é
    // dos que abriram (ou concluíram) em cada período, não dos que estão em aberto agora.
    if (!estado.event || estado.event === 'current_status') {
      const atuais = Array.isArray(estado.statuses) && estado.statuses.length
        ? estado.statuses
        : estado.status ? [estado.status] : [];
      const soConcluido = atuais.length === 1 && atuais[0] === 'Concluído';
      const soAberto = atuais.length === 0 || (atuais.length === 1 && atuais[0] === 'Em Aberto');
      if (soConcluido || soAberto) {
        estado.event = soConcluido ? 'completed' : 'opened';
        estado.date_field = soConcluido ? 'completion_date' : 'created_on';
        estado.statuses = null;
        estado.status = null;
      }
    }
  }

  if (metricaPedida === 'percent' && queryShape === 'count') {
    // "Qual o percentual de concluídos?": o modelo marca o evento "concluído", e a base ficaria
    // igual ao numerador (100%). A pergunta é a fatia dos chamados que está concluída hoje; com
    // período ("em 2026"), dos abertos nele.
    const temPeriodo = Boolean(estado.year || estado.month || estado.start_date || estado.end_date);
    if (estado.event === 'completed') {
      estado.event = 'current_status';
      estado.date_field = temPeriodo ? 'created_on' : null;
      estado.statuses = ['Concluído'];
      estado.status = null;
    } else if (estado.event === 'opened' && !temPeriodo) {
      // Sem período, "abertos" é só o conjunto todo ("há 1.118 chamados em Natal").
      estado.event = 'current_status';
      estado.date_field = null;
    }

    const DIMENSAO_PERCENTUAL = {
      praca: 'praca', pracas: 'praca', loja: 'store_name', lojas: 'store_name',
      categoria: 'category', categorias: 'category',
      subcategoria: 'subcategory', subcategorias: 'subcategory',
      fornecedor: 'supplier', fornecedores: 'supplier',
      analista: 'analyst_responsible', analistas: 'analyst_responsible',
      requisitante: 'requester', requisitantes: 'requester',
    };
    const emRelacao = textoMetrica.match(
      /\bem relacao (?:a|as|aos|ao)\s+(?:(?:todas|todos) (?:as |os )?|(?:demais|outras?|outros) (?:as |os )?)?(pracas?|lojas?|categorias?|subcategorias?|fornecedor(?:es)?|analistas?|requisitantes?)\b/
    );
    if (/\b(?:em relacao ao|sobre o|do|ao) total\b/.test(textoMetrica)) {
      estado.percent_of = 'total';
    } else if (emRelacao) {
      estado.percent_of = DIMENSAO_PERCENTUAL[emRelacao[1]] ?? null;
    }
  }

  if (metricaPedida === 'avg_days') {
    estado.days_to = /\bvisit/.test(textoMetrica) ? 'visit_date' : 'completion_date';
  }
}

"""

RESPOSTA_ANCORA = (
    "// ==================================================\n"
    "// COUNT\n"
    "// ==================================================\n\n"
    "if (queryShape === 'count') {"
)
RESPOSTA_CABECALHO = (
    "// ==================================================\n"
    "// MÉTRICAS: MÉDIA, PERCENTUAL E TEMPO MÉDIO (RESPOSTA)"
)

BLOCO_RESPOSTA = r"""// ==================================================
// MÉTRICAS: MÉDIA, PERCENTUAL E TEMPO MÉDIO (RESPOSTA)
// ==================================================

const metrica = resultado.metric ?? null;

const UNIDADE_METRICA = {
  day: ['dia', 'dias'],
  week: ['semana', 'semanas'],
  month: ['mês', 'meses'],
  year: ['ano', 'anos'],
};

function nomeUnidade(unidade, quantidade) {
  const par = UNIDADE_METRICA[unidade] ?? UNIDADE_METRICA.month;
  return Number(quantidade) === 1 ? par[0] : par[1];
}

function umaCasa(valor) {
  return formatarNumeroPtBr(valor, 1);
}

// O denominador do percentual é o mesmo conjunto sem o que a pergunta quer comparar.
function estadoBaseDoPercentual(state, relaxados) {
  const base = { ...state };
  for (const campo of relaxados ?? []) {
    base[campo] = null;
  }
  return base;
}

// "Base de comparação: **3.643 chamados** na praça **Natal** criados em **2026**."
function descreverBasePercentual(m) {
  const base = estadoBaseDoPercentual(finalState, m.relaxed);
  const local = montarLocalNatural(base);
  const periodo = montarPeriodoNatural(base);
  const periodoTexto = periodo && base.date_field === 'created_on' ? `criados ${periodo}` : periodo;
  return [
    `**${formatarNumeroPtBr(m.denominator)} ${nomeChamados(m.denominator)}**`,
    local,
    periodoTexto,
  ].map((parte) => (parte ?? '').trim()).filter(Boolean).join(' ') + '.';
}

function destinoTempoMedio() {
  return metrica?.days_to === 'visit_date'
    ? { com: 'visita', ate: 'a visita' }
    : { com: 'conclusão', ate: 'a conclusão' };
}

function respostaMetricaContagem() {
  const m = metrica;

  if (m.kind === 'average') {
    const frase = montarFraseResumo(Number(m.total ?? 0), finalState);
    if (m.average === null || m.average === undefined) {
      return `${frase}\n\nNão foi possível calcular a média: não há período com chamados.`;
    }
    const unidade = m.unit ?? 'month';
    const periodo = m.period_start && m.period_end
      ? `, de ${formatarData(m.period_start)} a ${formatarData(m.period_end)}`
      : '';
    return (
      `${frase}\n\n` +
      `Isso dá uma **média de ${umaCasa(m.average)} ${nomeChamados(m.average)} por ${nomeUnidade(unidade, 1)}** ` +
      `(${umaCasa(m.units)} ${nomeUnidade(unidade, m.units)}${periodo}).`
    );
  }

  if (m.kind === 'percent') {
    const frase = montarFraseResumo(Number(m.numerator ?? 0), finalState);
    if (m.percent === null || m.percent === undefined) {
      return `${frase}\n\nNão foi possível calcular o percentual: a base de comparação não tem chamados.`;
    }
    return (
      `${frase}\n\n` +
      `Isso representa **${umaCasa(m.percent)}%** (${formatarNumeroPtBr(m.numerator)} de ${formatarNumeroPtBr(m.denominator)} ${nomeChamados(m.denominator)}).\n\n` +
      `Base de comparação: ${descreverBasePercentual(m)}`
    );
  }

  const destino = destinoTempoMedio();
  const filtros = resumoFiltros ? `\n\n${resumoFiltros}` : '';
  if (m.average === null || m.average === undefined) {
    return `Não há chamados com ${destino.com} registrada para calcular o tempo médio.${filtros}`;
  }
  return (
    `O tempo médio entre a abertura e ${destino.ate} é de **${umaCasa(m.average)} ${Number(m.average) === 1 ? 'dia' : 'dias'}** ` +
    `(base: ${m.sample} ${nomeChamados(m.sample)} com ${destino.com} registrada).${filtros}`
  );
}

function colunasTabela(groupBy) {
  if (!metrica) {
    return [groupBy, 'total'];
  }
  if (metrica.kind === 'average') {
    LABELS.average = `Média por ${nomeUnidade(metrica.unit ?? 'month', 1)}`;
    return [groupBy, 'total', 'average'];
  }
  if (metrica.kind === 'percent') {
    LABELS.percent = '% do total';
    return [groupBy, 'total', 'percent'];
  }
  LABELS.avg_days = 'Tempo médio (dias)';
  LABELS.total = 'Chamados';
  return [groupBy, 'avg_days', 'total'];
}

function notaMetricaTabela() {
  if (!metrica) {
    return '';
  }
  if (metrica.kind === 'average') {
    const unidade = metrica.unit ?? 'month';
    if (!metrica.units) {
      return '';
    }
    return `\n\nMédia calculada sobre ${umaCasa(metrica.units)} ${nomeUnidade(unidade, metrica.units)} ` +
      `(de ${formatarData(metrica.period_start)} a ${formatarData(metrica.period_end)}).`;
  }
  if (metrica.kind === 'percent') {
    return `\n\nPercentual sobre o total de ${metrica.denominator} ${nomeChamados(metrica.denominator)}.`;
  }
  return `\n\nTempo médio em dias entre a abertura e ${destinoTempoMedio().ate}; ` +
    'só entram chamados com essa data registrada.';
}

"""

TABELA_ANCORA = (
    "          if (\n"
    "            campo === 'created_on' ||\n"
    "            campo === 'completion_date' ||\n"
    "            campo === 'visit_date'\n"
    "          ) {\n"
    "            valor =\n"
    "              formatarData(valor);\n"
    "          }\n\n"
    "          return escaparMarkdown(\n"
    "            valor\n"
    "          );\n"
)
TABELA_MARCADOR = "campo === 'avg_days'"
TABELA_NOVO = (
    "          if (\n"
    "            campo === 'created_on' ||\n"
    "            campo === 'completion_date' ||\n"
    "            campo === 'visit_date'\n"
    "          ) {\n"
    "            valor =\n"
    "              formatarData(valor);\n"
    "          }\n\n"
    "          if (campo === 'average' || campo === 'avg_days') {\n"
    "            valor = valor === null || valor === undefined ? '—' : formatarNumeroPtBr(valor, 1);\n"
    "          }\n\n"
    "          if (campo === 'percent') {\n"
    "            valor = valor === null || valor === undefined ? '—' : `${formatarNumeroPtBr(valor, 1)}%`;\n"
    "          }\n\n"
    "          return escaparMarkdown(\n"
    "            valor\n"
    "          );\n"
)

CONTAGEM_MARCADOR = "if (metrica && queryShape === 'count')"
CONTAGEM_NOVO = (
    "if (metrica && queryShape === 'count') {\n"
    "  output = respostaMetricaContagem();\n\n"
    "  if (resumoSelecaoContextual) {\n"
    "    output +=\n"
    "      `\\n\\n${resumoSelecaoContextual}`;\n"
    "  }\n"
    "}\n\n"
    "else if (queryShape === 'count') {"
)

COLUNAS_ANTIGAS = (
    "        `\\n\\n${montarTabela(\n"
    "          rows,\n"
    "          [\n"
    "            groupBy,\n"
    "            'total',\n"
    "          ]\n"
    "        )}`;"
)
COLUNAS_NOVAS = (
    "        `\\n\\n${montarTabela(\n"
    "          rows,\n"
    "          colunasTabela(groupBy)\n"
    "        )}${notaMetricaTabela()}`;"
)


def _no(workflow: dict, nome: str) -> dict:
    achados = [n for n in workflow["nodes"] if n["name"] == nome]
    if len(achados) != 1:
        raise SystemExit(f"no {nome!r} ausente ou duplicado")
    return achados[0]


def _vezes(texto: str, ancora: str, nome: str, esperado: int = 1) -> None:
    n = texto.count(ancora)
    if n != esperado:
        raise SystemExit(f"ancora de {nome} encontrada {n} vezes (esperava {esperado})")


def patch_mescla(workflow: dict) -> None:
    parametros = _no(workflow, "Mesclar Estado da Consulta")["parameters"]
    codigo = parametros["jsCode"]
    if MESCLA_CABECALHO in codigo:
        codigo = codigo[: codigo.index(MESCLA_CABECALHO)] + codigo[codigo.index(MESCLA_ANCORA):]
    _vezes(codigo, MESCLA_ANCORA, "mescla/retorno")
    parametros["jsCode"] = codigo.replace(MESCLA_ANCORA, BLOCO_MESCLA + MESCLA_ANCORA, 1)


def patch_resposta(workflow: dict) -> None:
    parametros = _no(workflow, "Montar Resposta Final")["parameters"]
    codigo = parametros["jsCode"]

    if RESPOSTA_CABECALHO in codigo:
        inicio = codigo.index(RESPOSTA_CABECALHO)
        fim = codigo.index("// ==================================================\n// COUNT")
        codigo = codigo[:inicio] + codigo[fim:]

    if TABELA_MARCADOR not in codigo:
        _vezes(codigo, TABELA_ANCORA, "resposta/tabela")
        codigo = codigo.replace(TABELA_ANCORA, TABELA_NOVO, 1)

    if CONTAGEM_MARCADOR not in codigo:
        _vezes(codigo, RESPOSTA_ANCORA, "resposta/contagem")
        codigo = codigo.replace(
            RESPOSTA_ANCORA,
            RESPOSTA_ANCORA.replace("if (queryShape === 'count') {", CONTAGEM_NOVO),
            1,
        )

    if "colunasTabela(groupBy)" not in codigo:
        _vezes(codigo, COLUNAS_ANTIGAS, "resposta/colunas-group-ranking", esperado=2)
        codigo = codigo.replace(COLUNAS_ANTIGAS, COLUNAS_NOVAS)

    _vezes(codigo, "// COUNT\n// ==================================================\n\nif (metrica", "resposta/ancora-bloco")
    ancora = "// ==================================================\n// COUNT"
    codigo = codigo.replace(ancora, BLOCO_RESPOSTA + ancora, 1)
    parametros["jsCode"] = codigo


def add_metricas(workflows: list[dict]) -> list[dict]:
    resultado = copy.deepcopy(workflows)
    if len(resultado) != 1:
        raise SystemExit("a exportacao deve conter exatamente um workflow")
    patch_mescla(resultado[0])
    patch_resposta(resultado[0])
    return resultado


def main() -> None:
    origem, destino = map(Path, sys.argv[1:3])
    bruto = json.loads(origem.read_text(encoding="utf-8"))
    destino.write_text(
        json.dumps(add_metricas(bruto), ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
