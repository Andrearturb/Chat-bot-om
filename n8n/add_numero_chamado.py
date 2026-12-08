"""Consulta por número do chamado: "me fala do chamado 4566", "qual o status do ticket 5100?".

Uso: python n8n/add_numero_chamado.py workflow-atual.json workflow-novo.json

Antes: o número era ignorado e o chat respondia "Há 5496 chamados." com a lista inteira, como se
o usuário tivesse pedido todos. O backend agora filtra por `ticket` (igualdade exata).

Este script ajusta o workflow:

- Mesclar Estado da Consulta: quando a mensagem cita UM chamado pelo número (substantivo no
  singular + número: "chamado 4566", "ticket nº 4566", "chamado de número 4566"), a consulta vira
  uma listagem detalhada desse chamado, SEM herdar nenhum filtro da conversa (filtro herdado
  como praça ou status faria um chamado existente sumir). O número vale só para esta pergunta:
  não é gravado no estado da conversa, então não precisa de coluna nova na Data Table.
- Montar Resposta Final: quando o número não existe, o aviso diz qual número foi procurado.

Idempotente.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

MESCLA_ANCORA = "// ==================================================\n// RETORNO\n// =================================================="
MESCLA_MARCADOR = "// CONSULTA POR NÚMERO DO CHAMADO"
MESCLA_BLOCO = """// ==================================================
// CONSULTA POR NÚMERO DO CHAMADO
// ==================================================
//
// "me fala do chamado 4566": o número identifica UM chamado, e filtros herdados da conversa
// (praça, status, período) o fariam sumir. Só vale o substantivo no singular colado ao número;
// "chamados 2026" é ano, não ticket. O número não é gravado no estado da conversa.

const consultaPorNumero = intent === 'analytical_query'
  ? mensagemAtualNormalizada.match(
      /\\b(?:chamado|ticket|protocolo|solicitacao|ordem de servico)\\s*:?\\s*(?:de\\s+)?(?:numero|num\\.?|n[o°º]\\.?)?\\s*:?\\s*#?\\s*(\\d{2,9})\\b(?!\\s*(?:dias?|semanas?|meses|mes|anos?|horas?))/
    )
  : null;

if (consultaPorNumero) {
  for (const campo of camposEstado) {
    estado[campo] = null;
  }

  estado.multi_filters = null;
  estado.exclusions = null;
  estado.ticket = consultaPorNumero[1];

  queryShape = 'list';
  responseFormat = 'detailed_list';
  comparison = null;
  selectionContext = null;
  displayFields = [
    'praca',
    'analyst_responsible',
    'supplier',
    'requester',
    'completion_date',
    'visit_date',
  ];
}

"""

RESPOSTA_ANCORA = "function montarResumoFiltros(state) {\n  const filtros = [];\n"
RESPOSTA_NOVO = RESPOSTA_ANCORA + """
  if (state.ticket) {
    filtros.push(
      `Chamado número **${state.ticket}**`
    );
  }
"""
RESPOSTA_MARCADOR = "Chamado número **${state.ticket}**"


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
    if MESCLA_MARCADOR in codigo:
        inicio = codigo.index(MESCLA_ANCORA.split("\n")[0] + "\n" + MESCLA_MARCADOR)
        fim = codigo.index(MESCLA_ANCORA)
        codigo = codigo[:inicio] + codigo[fim:]
    _um(codigo, MESCLA_ANCORA, "mescla/retorno")
    parametros["jsCode"] = codigo.replace(MESCLA_ANCORA, MESCLA_BLOCO + MESCLA_ANCORA, 1)


def patch_resposta(workflow: dict) -> None:
    parametros = _no(workflow, "Montar Resposta Final")["parameters"]
    codigo = parametros["jsCode"]
    if RESPOSTA_MARCADOR in codigo:
        return
    _um(codigo, RESPOSTA_ANCORA, "resposta/resumo-filtros")
    parametros["jsCode"] = codigo.replace(RESPOSTA_ANCORA, RESPOSTA_NOVO, 1)


def add_numero_chamado(workflows: list[dict]) -> list[dict]:
    resultado = copy.deepcopy(workflows)
    if len(resultado) != 1:
        raise SystemExit("a exportacao deve conter exatamente um workflow")
    patch_mescla(resultado[0])
    patch_resposta(resultado[0])
    return resultado


def main() -> None:
    origem, destino = map(Path, sys.argv[1:3])
    bruto = json.loads(origem.read_text(encoding="utf-8"))
    resultado = add_numero_chamado(bruto)
    destino.write_text(
        json.dumps(resultado, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
