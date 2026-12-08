"""Patch de estado/sigla de praça: resposta que explica o desdobramento e "por praça" no filtro.

O backend desdobra "RN", "Maranhão", "OCE" nas praças cadastradas e devolve `praca_resolvida`
({nome, artigo, pracas}). Sem este patch a resposta diria "na praça **RN**"; com ele diz
"nas praças do **Rio Grande do Norte** (Natal, RN Sul, Mossoró e Litoral Norte)", e quem lê vê
exatamente o que entrou na conta.

Idempotente: aplicar de novo não muda nada. Uso (da raiz do repositório):
    PYTHONUTF8=1 python -I n8n/add_regioes.py entrada.json saida.json
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

MARCADOR = "// ESTADO OU SIGLA DE PRAÇA"
MARCADOR_MESCLA = "// POR PRAÇA COM FILTRO DE PRAÇA"
ANCORA_MESCLA = "// ==================================================\n// RETORNO"

BLOCO_MESCLA = r"""// ==================================================
// POR PRAÇA COM FILTRO DE PRAÇA
// ==================================================
//
// "Chamados por praça no RN": com a praça já filtrada o modelo costuma agrupar por loja. Quando a
// mensagem diz "por praça" / "cada praça" e não diz "por loja", o agrupamento é por praça.

if (
  ['group', 'ranking'].includes(queryShape) &&
  estado.group_by === 'store_name' &&
  /\b(?:por|cada|de cada|em cada)\s+pracas?\b/.test(mensagemAtualNormalizada) &&
  !/\b(?:por|cada|de cada|em cada)\s+(?:lojas?|unidades?)\b/.test(mensagemAtualNormalizada)
) {
  estado.group_by = 'praca';
}

"""

BLOCO_AJUDANTE = """// ==================================================
// ESTADO OU SIGLA DE PRAÇA
// ==================================================

function listaComE(itens) {
  if (itens.length <= 1) {
    return itens.join('');
  }
  return `${itens.slice(0, -1).join(', ')} e ${itens[itens.length - 1]}`;
}

// Só vale quando o filtro é um estado ou sigla: o backend devolve praca_resolvida nesse caso.
function pracaResolvida() {
  const r = resultado.praca_resolvida;
  return r && Array.isArray(r.pracas) && r.pracas.length > 0 ? r : null;
}

"""

ANCORA_BLOCO = (
    "// ==================================================\n"
    "// LOCAL EM LINGUAGEM NATURAL\n"
)

LOCAL_ANTIGO = """function montarLocalNatural(state) {
  if (state.praca) {
    return ("""

LOCAL_NOVO = """function montarLocalNatural(state) {
  const resolvida = pracaResolvida();

  if ((state.praca || state.location_term) && resolvida) {
    return resolvida.pracas.length > 1
      ? ` nas praças ${resolvida.artigo} **${resolvida.nome}** (${listaComE(resolvida.pracas)})`
      : ` na praça **${resolvida.nome}**`;
  }

  if (state.praca) {
    return ("""

FILTRO_ANTIGO = """  if (state.praca) {
    filtros.push(
      `Praça: **${state.praca}**`
    );
  }
"""

FILTRO_NOVO = """  const resolvida = pracaResolvida();

  if ((state.praca || state.location_term) && resolvida) {
    filtros.push(
      resolvida.pracas.length > 1
        ? `Praças ${resolvida.artigo} **${resolvida.nome}**: ${listaComE(resolvida.pracas)}`
        : `Praça: **${resolvida.nome}**`
    );
  } else if (state.praca) {
    filtros.push(
      `Praça: **${state.praca}**`
    );
  }
"""

# O Local só aparece uma vez no resumo quando já foi explicado pela praça resolvida.
LOCAL_FILTRO_ANTIGO = """  if (state.location_term) {
    filtros.push(
      `Local: **${state.location_term}**`
    );
  }
"""

LOCAL_FILTRO_NOVO = """  if (state.location_term && !resolvida) {
    filtros.push(
      `Local: **${state.location_term}**`
    );
  }
"""


def _vezes(texto: str, ancora: str, nome: str) -> None:
    n = texto.count(ancora)
    if n != 1:
        raise SystemExit(f"ancora de {nome} encontrada {n} vezes (esperava 1)")


def patch_resposta(workflow: dict) -> None:
    nos = [n for n in workflow["nodes"] if n["name"] == "Montar Resposta Final"]
    if len(nos) != 1:
        raise SystemExit("no 'Montar Resposta Final' ausente ou duplicado")
    parametros = nos[0]["parameters"]
    codigo = parametros["jsCode"]
    if MARCADOR in codigo:
        return

    for trecho, nome in (
        (ANCORA_BLOCO, "bloco"),
        (LOCAL_ANTIGO, "local-natural"),
        (FILTRO_ANTIGO, "resumo-filtros-praca"),
        (LOCAL_FILTRO_ANTIGO, "resumo-filtros-local"),
    ):
        _vezes(codigo, trecho, nome)

    codigo = codigo.replace(ANCORA_BLOCO, BLOCO_AJUDANTE + ANCORA_BLOCO, 1)
    codigo = codigo.replace(LOCAL_ANTIGO, LOCAL_NOVO, 1)
    codigo = codigo.replace(FILTRO_ANTIGO, FILTRO_NOVO, 1)
    codigo = codigo.replace(LOCAL_FILTRO_ANTIGO, LOCAL_FILTRO_NOVO, 1)
    parametros["jsCode"] = codigo


def patch_mescla(workflow: dict) -> None:
    nos = [n for n in workflow["nodes"] if n["name"] == "Mesclar Estado da Consulta"]
    if len(nos) != 1:
        raise SystemExit("no 'Mesclar Estado da Consulta' ausente ou duplicado")
    parametros = nos[0]["parameters"]
    codigo = parametros["jsCode"]
    if MARCADOR_MESCLA in codigo:
        return
    _vezes(codigo, ANCORA_MESCLA, "mescla/retorno")
    parametros["jsCode"] = codigo.replace(ANCORA_MESCLA, BLOCO_MESCLA + ANCORA_MESCLA, 1)


def add_regioes(workflows: list[dict]) -> list[dict]:
    resultado = copy.deepcopy(workflows)
    if len(resultado) != 1:
        raise SystemExit("a exportacao deve conter exatamente um workflow")
    patch_resposta(resultado[0])
    patch_mescla(resultado[0])
    return resultado


def main() -> None:
    origem, destino = map(Path, sys.argv[1:3])
    bruto = json.loads(origem.read_text(encoding="utf-8"))
    destino.write_text(
        json.dumps(add_regioes(bruto), ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
