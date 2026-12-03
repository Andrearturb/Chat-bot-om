"""Acrescenta exclusões ("exceto os de ...") ao fluxo de chamados do workflow exportado.

Uso: python n8n/add_exclusions.py workflow-atual.json workflow-novo.json

Idempotente: rodar sobre a própria saída não altera nada. Toca cinco nós do fluxo de
chamados corretivos (os demais domínios não usam exclusões):

- Structured Output Parser: campo changes.exclusions e "exclusions" em clear_fields.
- Interpretar Estado da Consulta: bloco EXCLUSÕES no prompt e uma regra na checagem final.
- Mesclar Estado da Consulta: restaura, acrescenta e limpa as exclusões do estado.
- Salvar Estado da Conversa: persiste a coluna `exclusions`.
- Montar Resposta Final: cita a exceção na frase de resposta ("(exceto: ...)") e no
  resumo dos filtros ("Exceto: ...").

A coluna `exclusions` (String/Text) precisa existir na Data Table `chat_query_state`
ANTES de importar o workflow resultante; sem ela o nó de salvar estado falha.
O envio ao backend não muda: o nó "Consultar Query Estruturada" já repassa todo o estado.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

MARCADOR = "normalizarExclusions"

PROMPT_ANCHOR = (
    "==================================================\n"
    "PRIORIDADE PARA DEFINIR QUERY_SHAPE"
)

PROMPT_INICIO = "==================================================\nEXCLUSÕES — "

PROMPT_BLOCK = """==================================================
EXCLUSÕES — "EXCETO", "MENOS", "SEM OS DE", "TIRE OS DE"
==================================================

Use changes.exclusions quando o usuário pedir para RETIRAR do resultado os chamados que casem uma condição: "exceto os de…", "com exceção dos de…", "menos os de…", "sem os de…", "tire os de…", "não quero os de…".

changes.exclusions é uma LISTA de grupos. Cada grupo usa as mesmas dimensões de multi_filters (praca, store_name, location_term, analyst_responsible, supplier, requester, category, subcategory), cada uma com uma lista de valores.

ATENÇÃO: a exceção NÃO substitui o resto da pergunta. Primeiro extraia, como filtros normais, tudo o que a mensagem pede além da exceção (status, praça, período, fornecedor, analista…) e SÓ DEPOIS acrescente changes.exclusions. Se a mensagem diz "em aberto", "em atendimento", "concluídos" etc., statuses (e event) continuam obrigatórios. Uma saída com SÓ exclusions, sem os filtros positivos que a mensagem enuncia, está ERRADA.

Lógica: um chamado SAI do resultado quando casa TODAS as dimensões de ALGUM grupo.

- Dimensões dentro do mesmo grupo: E. "os de ar condicionado DA praça Oeste do Maranhão" é UM grupo com subcategory e praca.
- Vários grupos: OU. "exceto os de Elétrica e os da praça Trairi" são DOIS grupos.
- Valores da mesma dimensão dentro de um grupo: OU.

Exemplos:

"quero os chamados em aberto exceto os de limpeza de fachada"

changes = {
  "event": "current_status",
  "statuses": ["Em Aberto"],
  "exclusions": [ { "subcategory": ["Limpeza de Fachada / Porta"] } ]
}

"quero os chamados em aberto exceto os de ar condicionado"

changes = {
  "event": "current_status",
  "statuses": ["Em Aberto"],
  "exclusions": [ { "subcategory": ["Ar Condicionado"] } ]
}

(Sem a exceção, "em aberto" já seria o filtro de status; a exceção só ACRESCENTA exclusions.)

"todos os chamados em aberto, menos os de ar condicionado da praça Oeste do Maranhão"

changes = {
  "event": "current_status",
  "statuses": ["Em Aberto"],
  "exclusions": [ { "subcategory": ["Ar Condicionado"], "praca": ["Oeste do Maranhão"] } ]
}

(A praça aqui NÃO é filtro positivo: ela só delimita o que sai.)

Regras:

- O que vem depois de "exceto/menos/sem os de" NUNCA vira filtro positivo: não coloque esse valor em changes.<dimensão> nem em multi_filters.
- O resto da mensagem continua sendo filtro normal (status, praça fora da exceção, período etc.).
- Acompanhamento ("agora tire também os de X"): changes.exclusions contém só os grupos NOVOS; o Merge acrescenta aos que já existem. Não repita grupos que já estão no estado anterior.
- Para voltar a incluir ("inclua também os de X", "volte a considerar os de X", "sem a exceção"): clear_fields = ["exclusions"]. Se ainda restarem outras exceções, repita só essas em changes.exclusions na mesma resposta.
- Pergunta nova (não é acompanhamento): se o estado anterior tiver exclusions, inclua "exclusions" em clear_fields, como faz com os demais filtros que a pergunta não enuncia.
- Incluir e excluir o mesmo valor não é erro: o resultado simplesmente fica vazio.

"""

RULE_ANCHOR = (
    "77. lista vazia em changes.multi_filters.<dimensão> significa remover "
    "o filtro múltiplo daquela dimensão;\n"
)
RULE_TEXT = (
    "77-A. \"exceto/menos/sem os de …\" usa changes.exclusions (lista de grupos; E dentro do "
    "grupo, OU entre grupos), nunca um filtro positivo, e nunca apaga os filtros positivos da "
    "mesma mensagem (status, praça…); \"exclusions\" em clear_fields remove todas as exceções;\n"
)

MESCLA_FUNCAO = """// Exclusões ("exceto os de ..."): lista de grupos, cada grupo no formato de
// multi_filters. Um chamado sai quando casa todas as dimensões de algum grupo.
function normalizarExclusions(valor) {
  let lista = valor;

  if (typeof lista === 'string') {
    try {
      lista = JSON.parse(lista);
    } catch (erro) {
      return null;
    }
  }

  if (!Array.isArray(lista)) {
    return null;
  }

  const grupos = [];
  const vistos = new Set();

  for (const item of lista) {
    const grupo = normalizarMultiFilters(item);

    if (!grupo) {
      continue;
    }

    const chave = JSON.stringify(grupo);

    if (vistos.has(chave)) {
      continue;
    }

    vistos.add(chave);
    grupos.push(grupo);
  }

  return grupos.length > 0
    ? grupos.slice(0, 10)
    : null;
}

"""

MESCLA_FUNCAO_ANCHOR = "function normalizarMultiFilters(valor, preservarVazios = false) {"

MESCLA_RESTAURA_ANCHOR = """estado.multi_filters =
  normalizarMultiFilters(
    anterior.multi_filters
  );
"""
MESCLA_RESTAURA_NOVO = MESCLA_RESTAURA_ANCHOR + """
// Exclusões também são persistidas como JSON em texto.
estado.exclusions =
  normalizarExclusions(
    anterior.exclusions
  );
"""

MESCLA_APLICA_ANCHOR = """  estado.multi_filters =
    Object.keys(atuais).length > 0
      ? atuais
      : null;
}
"""
MESCLA_APLICA_NOVO = MESCLA_APLICA_ANCHOR + """
// Exclusões: clear_fields remove todas as exceções ANTES de acrescentar as
// novas, para que "limpe e passe a excluir X" funcione na mesma resposta.
if (clearFields.includes('exclusions')) {
  estado.exclusions = null;
}

const exclusionsChanges =
  normalizarExclusions(changes.exclusions);

if (exclusionsChanges) {
  estado.exclusions =
    normalizarExclusions([
      ...(estado.exclusions ?? []),
      ...exclusionsChanges,
    ]);
}
"""

RESPOSTA_ANCHOR = """  if (state.missing_field) {
    filtros.push(
      `Sem preenchimento em: **${labelCampo("""
RESPOSTA_NOVO = """  if (
    Array.isArray(state.exclusions) &&
    state.exclusions.length > 0
  ) {
    const rotulosExclusao = {
      praca: 'Praça',
      store_name: 'Loja',
      location_term: 'Local',
      analyst_responsible: 'Analista',
      supplier: 'Fornecedor',
      requester: 'Requisitante',
      category: 'Categoria',
      subcategory: 'Subcategoria',
    };

    const gruposExcluidos = state.exclusions
      .map((grupo) =>
        Object.entries(grupo ?? {})
          .filter(
            ([, valores]) =>
              Array.isArray(valores) &&
              valores.length > 0
          )
          .map(
            ([dimension, valores]) =>
              `${rotulosExclusao[dimension] ?? labelCampo(dimension)}: ${valores.join(', ')}`
          )
          .join(' e ')
      )
      .filter(Boolean);

    if (gruposExcluidos.length > 0) {
      filtros.push(
        `Exceto: **${gruposExcluidos.join('; ')}**`
      );
    }
  }

""" + RESPOSTA_ANCHOR


FRASE_ANCHOR = """  return texto;
}

// ==================================================
// FRASE HUMANA DE RESUMO"""
FRASE_NOVO = """  // Exclusões: a frase de resposta precisa dizer o que ficou de fora.
  if (
    Array.isArray(state.exclusions) &&
    state.exclusions.length > 0
  ) {
    const rotulosFrase = {
      praca: 'praça',
      store_name: 'loja',
      location_term: 'local',
      analyst_responsible: 'analista',
      supplier: 'fornecedor',
      requester: 'requisitante',
      category: 'categoria',
      subcategory: 'subcategoria',
    };

    const gruposFrase = state.exclusions
      .map((grupo) =>
        Object.entries(grupo ?? {})
          .filter(
            ([, valores]) =>
              Array.isArray(valores) &&
              valores.length > 0
          )
          .map(
            ([dimension, valores]) =>
              `${rotulosFrase[dimension] ?? dimension} **${valores.map(textoLimpo).join(', ')}**`
          )
          .join(' e ')
      )
      .filter(Boolean);

    if (gruposFrase.length > 0) {
      texto += ` (exceto: ${gruposFrase.join('; ')})`;
    }
  }

""" + FRASE_ANCHOR


def _um(texto: str, ancora: str, nome: str) -> None:
    n = texto.count(ancora)
    if n != 1:
        raise SystemExit(f"ancora de {nome} encontrada {n} vezes (esperava 1)")


def _no(workflow: dict, nome: str) -> dict:
    achados = [n for n in workflow["nodes"] if n["name"] == nome]
    if len(achados) != 1:
        raise SystemExit(f"no {nome!r} ausente ou duplicado")
    return achados[0]


def patch_parser(workflow: dict) -> None:
    parametros = _no(workflow, "Structured Output Parser")["parameters"]
    schema = json.loads(parametros["inputSchema"])
    changes = schema["properties"]["changes"]["properties"]
    if "exclusions" not in changes:
        grupo = copy.deepcopy(changes["multi_filters"]["anyOf"][0])
        changes["exclusions"] = {
            "anyOf": [
                {"type": "array", "items": grupo, "maxItems": 10},
                {"type": "null"},
            ]
        }
    enum = schema["properties"]["clear_fields"]["items"]["enum"]
    if "exclusions" not in enum:
        enum.append("exclusions")
    parametros["inputSchema"] = json.dumps(schema, ensure_ascii=False, indent=2)


def patch_prompt(workflow: dict) -> None:
    parametros = _no(workflow, "Interpretar Estado da Consulta")["parameters"]
    texto = parametros["text"]
    inicio = texto.find(PROMPT_INICIO)
    if inicio == -1:
        _um(texto, PROMPT_ANCHOR, "bloco do prompt")
        texto = texto.replace(PROMPT_ANCHOR, PROMPT_BLOCK + PROMPT_ANCHOR, 1)
    else:
        # Já existe: reescreve o bloco inteiro (do cabeçalho até a âncora seguinte),
        # para que ajustes de texto neste script cheguem ao workflow.
        fim = texto.index(PROMPT_ANCHOR, inicio)
        texto = texto[:inicio] + PROMPT_BLOCK + texto[fim:]
    inicio = texto.find("77-A.")
    if inicio == -1:
        _um(texto, RULE_ANCHOR, "regra 77")
        texto = texto.replace(RULE_ANCHOR, RULE_ANCHOR + "\n" + RULE_TEXT, 1)
    else:
        fim = texto.index("\n", inicio) + 1
        texto = texto[:inicio] + RULE_TEXT + texto[fim:]
    parametros["text"] = texto


def patch_mescla(workflow: dict) -> None:
    parametros = _no(workflow, "Mesclar Estado da Consulta")["parameters"]
    codigo = parametros["jsCode"]
    if MARCADOR in codigo:
        return
    for ancora, nome in (
        (MESCLA_FUNCAO_ANCHOR, "funcao"),
        (MESCLA_RESTAURA_ANCHOR, "restauracao"),
        (MESCLA_APLICA_ANCHOR, "aplicacao"),
    ):
        _um(codigo, ancora, f"mescla/{nome}")
    codigo = codigo.replace(MESCLA_FUNCAO_ANCHOR, MESCLA_FUNCAO + MESCLA_FUNCAO_ANCHOR, 1)
    codigo = codigo.replace(MESCLA_RESTAURA_ANCHOR, MESCLA_RESTAURA_NOVO, 1)
    codigo = codigo.replace(MESCLA_APLICA_ANCHOR, MESCLA_APLICA_NOVO, 1)
    parametros["jsCode"] = codigo


def patch_salvar(workflow: dict) -> None:
    colunas = _no(workflow, "Salvar Estado da Conversa")["parameters"]["columns"]
    colunas["value"].setdefault(
        "exclusions",
        "={{ Array.isArray($json.exclusions) ? JSON.stringify($json.exclusions) : $json.exclusions }}",
    )
    if not any(c["id"] == "exclusions" for c in colunas["schema"]):
        modelo = next(c for c in colunas["schema"] if c["id"] == "recent_periods")
        coluna = copy.deepcopy(modelo)
        coluna["id"] = coluna["displayName"] = "exclusions"
        colunas["schema"].append(coluna)


def patch_resposta(workflow: dict) -> None:
    parametros = _no(workflow, "Montar Resposta Final")["parameters"]
    codigo = parametros["jsCode"]
    if "Exceto: **" not in codigo:
        _um(codigo, RESPOSTA_ANCHOR, "resposta/resumo dos filtros")
        codigo = codigo.replace(RESPOSTA_ANCHOR, RESPOSTA_NOVO, 1)
    if "(exceto: " not in codigo:
        _um(codigo, FRASE_ANCHOR, "resposta/frase")
        codigo = codigo.replace(FRASE_ANCHOR, FRASE_NOVO, 1)
    parametros["jsCode"] = codigo


def add_exclusions(workflows: list[dict]) -> list[dict]:
    resultado = copy.deepcopy(workflows)
    if len(resultado) != 1:
        raise SystemExit("a exportacao deve conter exatamente um workflow")
    workflow = resultado[0]
    patch_parser(workflow)
    patch_prompt(workflow)
    patch_mescla(workflow)
    patch_salvar(workflow)
    patch_resposta(workflow)
    return resultado


def main() -> None:
    origem, destino = map(Path, sys.argv[1:3])
    bruto = json.loads(origem.read_text(encoding="utf-8"))
    resultado = add_exclusions(bruto)
    destino.write_text(
        json.dumps(resultado, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
