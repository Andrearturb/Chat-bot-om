r"""Ajustes determinísticos da consulta, achados em teste exploratório com perguntas variadas.

Uso: python n8n/add_ajustes_consulta.py workflow-atual.json workflow-novo.json

O interpretador (Gemini grátis, prompt de ~88 mil caracteres) ignora instruções novas e erra o
que é conta ou regra fixa. Cada item abaixo respondia ERRADO ou com ERRO e agora é decidido no
nó "Mesclar Estado da Consulta", depois do que o modelo devolveu:

1. Idade do chamado — "em aberto há mais de 30 dias" respondia todos os abertos (o filtro era
   ignorado em silêncio). Agora vira data limite de abertura (periodo.js: resolverIdade).
2. "Quantos fornecedores diferentes…" — virava "chamados sem fornecedor" (540, errado). Agora é
   um agrupamento pela dimensão citada: a tabela mostra os distintos.
3. "As 5 com menos chamados" — devolvia o mesmo ranking das 5 com mais. Agora inverte a ordem.
4. "Detalhe o segundo" — devolvia o primeiro. Agora pula as linhas anteriores da mesma lista.

No Montar Resposta Final: "sem visita"/"sem conclusão" ganham frase própria (o backend passou a
aceitar missing_field = visit_date | completion_date; antes era 422 e o usuário via erro).

Idempotente. Sem coluna nova na Data Table: nada aqui precisa ser lembrado entre turnos.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

MARCADOR = "// AJUSTES DETERMINÍSTICOS DA CONSULTA"
ANCORA = "// ==================================================\n// COERÊNCIA FINAL DO RESPONSE FORMAT"

BLOCO = r"""// ==================================================
// AJUSTES DETERMINÍSTICOS DA CONSULTA
// ==================================================
//
// O modelo ignora instruções novas e erra o que é conta ou regra fixa. Aqui, depois do que ele
// devolveu: idade do chamado, "quantos X diferentes", ranking do fim para o começo e "o N-ésimo".

const consultaAnalitica = intent === 'analytical_query' && queryShape !== 'comparison';

// 1. Idade: "em aberto há mais de 30 dias" => criados até 30 dias atrás.
const idadeChamado = consultaAnalitica && !periodoRelativo
  ? resolverIdade(mensagemAtualNormalizada, new Date())
  : null;

if (idadeChamado) {
  estado.year = null;
  estado.month = null;
  estado.start_date = idadeChamado.start_date ?? null;
  estado.end_date = idadeChamado.end_date ?? null;
  // Sem evento de data, o recorte é por abertura (situação atual com status vira coorte).
  estado.date_field = estado.date_field ?? (
    estado.event === 'completed' ? 'completion_date' : estado.event === 'visited' ? 'visit_date' : 'created_on'
  );
}

// 2. "Quantos fornecedores diferentes?": a pergunta é sobre os distintos, não sobre o vazio.
const DIMENSAO_DISTINTA = {
  fornecedor: 'supplier', fornecedores: 'supplier',
  praca: 'praca', pracas: 'praca',
  loja: 'store_name', lojas: 'store_name',
  categoria: 'category', categorias: 'category',
  subcategoria: 'subcategory', subcategorias: 'subcategory',
  analista: 'analyst_responsible', analistas: 'analyst_responsible',
  requisitante: 'requester', requisitantes: 'requester',
  solicitante: 'requester', solicitantes: 'requester',
  status: 'status',
};

const pedidoDistinto = consultaAnalitica
  ? mensagemAtualNormalizada.match(
      /\bquant[oa]s (\w+)(?: \w+)? (?:diferentes|distint[oa]s)\b/
    )
  : null;
const dimensaoDistinta = pedidoDistinto
  ? DIMENSAO_DISTINTA[pedidoDistinto[1]] ?? null
  : null;

if (dimensaoDistinta) {
  queryShape = 'group';
  estado.group_by = dimensaoDistinta;
  estado.missing_field = null;
  estado.limit = null;
  estado.list_limit = null;
  estado.sort_by = null;
  estado.sort_order = null;
  responseFormat = null;
}

// 3. "As 5 com menos chamados": ranking do fim para o começo. Não é guardado no estado.
if (
  queryShape === 'ranking' &&
  /\bcom menos\b|\bmenos chamados\b|\bque menos\b|\bmenor(?:es)? (?:numero|quantidade|volume)\b|\bmenores\b|\bpiores?\b/.test(
    mensagemAtualNormalizada
  )
) {
  estado.ranking_order = 'asc';
}

// 4. "Detalhe o segundo": a posição na lista que está na tela, pela mesma ordenação.
const ORDINAIS = {
  primeir: 1, segund: 2, terceir: 3, quart: 4, quint: 5, sext: 6, setim: 7, oitav: 8, non: 9, decim: 10,
};
const pedidoOrdinal = consultaAnalitica && queryShapeAnterior === 'list'
  ? mensagemAtualNormalizada.match(
      /\b(?:o|a|do|da|no|na)\s+(primeir|segund|terceir|quart|quint|sext|setim|oitav|non|decim)[oa]\b(?!\s+(?:semestre|trimestre|mes|dia|ano|lugar|colocad))/
    )
  : null;

if (pedidoOrdinal) {
  queryShape = 'list';
  responseFormat = 'detailed_list';
  estado.group_by = null;
  estado.limit = null;
  estado.list_limit = 1;
  estado.list_offset = ORDINAIS[pedidoOrdinal[1]] - 1;
  displayFields = [
    'praca',
    'analyst_responsible',
    'supplier',
    'requester',
    'completion_date',
    'visit_date',
  ];
}

// 5. "Quantos chamados são corretivos?": corretivo/preventivo é o ASSUNTO, não uma categoria do
// cadastro. O modelo transformava em categoria = "Corretivo" e a resposta era "0 chamados".
for (const campoCategoria of ['category', 'subcategory']) {
  const valor = estado[campoCategoria];
  if (
    typeof valor === 'string' &&
    /^(?:corretiv|preventiv)[oa]s?$/.test(
      valor.normalize('NFD').replace(/[̀-ͯ]/g, '').trim().toLowerCase()
    )
  ) {
    estado[campoCategoria] = null;
  }
}

// 6. "Com os fornecedores" / "com fornecedores atribuídos": o modelo lia como "SEM fornecedor"
// (o oposto) e devolvia os chamados sem preenchimento. "Atribuídos" ou "que têm" é filtro (campo
// preenchido); "com os fornecedores" no fim da frase é pedir a coluna na listagem.
const CAMPO_PESSOA = {
  fornecedor: 'supplier', fornecedores: 'supplier',
  analista: 'analyst_responsible', analistas: 'analyst_responsible',
  requisitante: 'requester', requisitantes: 'requester',
};
const pedidoCom = consultaAnalitica
  ? mensagemAtualNormalizada.match(
      /\b(?:com|que (?:tenham|tem|possuem)|ja (?:tem|possui)) (?:o |os |a |as )?(fornecedor(?:es)?|analistas?|requisitantes?)( atribuid[oa]s?)?\s*[?.!]?$/
    )
  : null;

if (pedidoCom && !/\bsem\b/.test(mensagemAtualNormalizada)) {
  const campoPessoa = CAMPO_PESSOA[pedidoCom[1]];
  if (estado.missing_field === campoPessoa) {
    estado.missing_field = null;
  }
  // Depois de uma listagem, "com os fornecedores" quer a MESMA lista, não uma distribuição.
  if (queryShapeAnterior === 'list' && queryShape !== 'list') {
    queryShape = 'list';
    responseFormat = responseFormatAnterior ?? 'detailed_list';
    estado.group_by = null;
    estado.limit = null;
  }
  if (pedidoCom[2] || /\bque (?:tenham|tem|possuem)\b|\bja (?:tem|possui)\b/.test(mensagemAtualNormalizada)) {
    estado.present_field = campoPessoa;
  } else if (Array.isArray(displayFields) && !displayFields.includes(campoPessoa)) {
    displayFields = [...displayFields, campoPessoa];
  }
}

"""

AUSENCIA_ANCORA = "    case 'praca':\n      return ' sem praça informada';\n"
AUSENCIA_NOVO = AUSENCIA_ANCORA + (
    "\n    case 'visit_date':\n      return ' sem visita registrada';\n"
    "\n    case 'completion_date':\n      return ' sem data de conclusão';\n"
)
AUSENCIA_MARCADOR = "case 'visit_date':\n      return ' sem visita registrada';"


PERIODO_ANCORA = "    filtros.push(\n      `Período: **${inicio} a ${fim}**`\n    );\n"
PERIODO_NOVO = (
    "    // Período aberto de um lado (\"há mais de 30 dias\") não pode virar \"início a 08/11\".\n"
    "    filtros.push(\n"
    "      state.end_date && !state.start_date\n"
    "        ? `Período: **até ${fim}**`\n"
    "        : state.start_date && !state.end_date\n"
    "          ? `Período: **a partir de ${inicio}**`\n"
    "          : `Período: **${inicio} a ${fim}**`\n"
    "    );\n"
)
PERIODO_MARCADOR = "? `Período: **até ${fim}**`"


PRESENTE_ANCORA = (
    "  if (state.missing_field) {\n    texto +=\n      montarAusenciaNatural(\n        state.missing_field\n      );\n  }\n"
)
PRESENTE_NOVO = PRESENTE_ANCORA + (
    "\n  if (state.present_field) {\n"
    "    texto += {\n"
    "      supplier: ' com fornecedor atribuído',\n"
    "      analyst_responsible: ' com analista responsável atribuído',\n"
    "      requester: ' com requisitante informado',\n"
    "      visit_date: ' com visita registrada',\n"
    "      completion_date: ' com data de conclusão',\n"
    "    }[state.present_field] ?? ` com ${labelCampo(state.present_field).toLowerCase()} informado`;\n"
    "  }\n"
)
PRESENTE_MARCADOR = "' com fornecedor atribuído'"
PRESENTE_RESUMO_ANCORA = "  if (state.missing_field) {\n    filtros.push(\n      `Sem preenchimento em:"
PRESENTE_RESUMO_NOVO = (
    "  if (state.present_field) {\n    filtros.push(\n      `Com preenchimento em: **${labelCampo(\n        state.present_field\n      )}**`\n    );\n  }\n\n"
    + PRESENTE_RESUMO_ANCORA
)
PRESENTE_RESUMO_MARCADOR = "`Com preenchimento em:"


def _no(workflow: dict, nome: str) -> dict:
    achados = [n for n in workflow["nodes"] if n["name"] == nome]
    if len(achados) != 1:
        raise SystemExit(f"no {nome!r} ausente ou duplicado")
    return achados[0]


def _um(texto: str, ancora: str, nome: str) -> None:
    n = texto.count(ancora)
    if n != 1:
        raise SystemExit(f"ancora de {nome} encontrada {n} vezes (esperava 1)")


def patch_mescla(workflow: dict) -> None:
    parametros = _no(workflow, "Mesclar Estado da Consulta")["parameters"]
    codigo = parametros["jsCode"]
    if MARCADOR in codigo:
        inicio = codigo.index(ANCORA.split("\n")[0] + "\n" + MARCADOR)
        codigo = codigo[:inicio] + codigo[codigo.index(ANCORA):]
    _um(codigo, ANCORA, "mescla/coerencia-final-response-format")
    if "resolverIdade(" not in codigo.split("const entrada = $input.first().json;")[0]:
        raise SystemExit("rode add_datas_relativas.py antes: resolverIdade nao esta no no de mescla")
    parametros["jsCode"] = codigo.replace(ANCORA, BLOCO + ANCORA, 1)


def patch_resposta(workflow: dict) -> None:
    parametros = _no(workflow, "Montar Resposta Final")["parameters"]
    codigo = parametros["jsCode"]
    if AUSENCIA_MARCADOR not in codigo:
        _um(codigo, AUSENCIA_ANCORA, "resposta/ausencia")
        codigo = codigo.replace(AUSENCIA_ANCORA, AUSENCIA_NOVO, 1)
    if PERIODO_MARCADOR not in codigo:
        _um(codigo, PERIODO_ANCORA, "resposta/periodo-aberto")
        codigo = codigo.replace(PERIODO_ANCORA, PERIODO_NOVO, 1)
    if PRESENTE_MARCADOR not in codigo:
        _um(codigo, PRESENTE_ANCORA, "resposta/campo-preenchido")
        codigo = codigo.replace(PRESENTE_ANCORA, PRESENTE_NOVO, 1)
    if PRESENTE_RESUMO_MARCADOR not in codigo:
        _um(codigo, PRESENTE_RESUMO_ANCORA, "resposta/resumo-campo-preenchido")
        codigo = codigo.replace(PRESENTE_RESUMO_ANCORA, PRESENTE_RESUMO_NOVO, 1)
    parametros["jsCode"] = codigo


def add_ajustes(workflows: list[dict]) -> list[dict]:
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
        json.dumps(add_ajustes(bruto), ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
