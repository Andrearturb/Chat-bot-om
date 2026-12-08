"""Datas relativas e datas válidas nos chamados corretivos: "ontem", "mês passado", "últimos 7 dias".

Uso: python n8n/add_datas_relativas.py workflow-atual.json workflow-novo.json

Antes: o interpretador (LLM) não sabe que dia é hoje. "Últimos 7 dias" virava março, "mês
passado" virava março, e "ontem" virava a palavra "yesterday" no lugar da data (ou datas sem
date_field), que o backend rejeitava com 422 — o usuário via "Error in workflow" e nenhuma
resposta. Datas são conta, não interpretação.

Este script ajusta o nó "Mesclar Estado da Consulta":

- injeta resolverPeriodo (fonte única: n8n/router/periodo.js) no início do nó;
- quando a mensagem traz uma expressão relativa (ontem, hoje, últimos N dias/semanas/meses,
  semana/mês/ano/trimestre passado ou atual, 1º/2º semestre, N-ésimo trimestre) o período
  calculado SUBSTITUI o que o modelo devolveu (year, month, start_date, end_date), e o evento
  e o date_field são completados quando faltam;
- rede de segurança para qualquer pergunta: data que não esteja em AAAA-MM-DD é descartada, e
  filtro de data sem date_field recebe o campo do evento.

Idempotente. Sem coluna nova na Data Table.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

PERIODO_JS = Path(__file__).resolve().parent / "router" / "periodo.js"
FIM_LOGICA = "// --- fim da lógica pura"
MARCADOR = "function resolverPeriodo("

ANCORA = "// Atualiza a memória somente quando a mensagem atual informou"

BLOCO = """// ==================================================
// PERÍODO RELATIVO E DATAS VÁLIDAS
// ==================================================
//
// O Interpretador não sabe a data de hoje. Expressões como "ontem" ou "mês passado"
// são resolvidas aqui, por conta, e substituem o que ele devolveu.

// "Quantos em aberto temos hoje?" pergunta pela situação de agora, não por chamados criados
// hoje: com situação atual, "hoje" sozinho não é um período (e o recorte que o modelo
// inventou sai). "Criados hoje" e "abertos hoje" continuam sendo período.
const hojeEhAgora =
  /\\bhoje\\b/.test(mensagemAtualNormalizada) &&
  !/\\b(?:ontem|anteontem|ultim\\w*|passad\\w*|esta|essa|nesta|nessa|semestre|trimestre|mes|ano|semana|criad\\w*|cadastrad\\w*)\\b/.test(
    mensagemAtualNormalizada
  ) &&
  estado.event === 'current_status';

if (hojeEhAgora) {
  estado.date_field = null;
  estado.year = null;
  estado.month = null;
  estado.start_date = null;
  estado.end_date = null;
}

const periodoRelativo =
  intent === 'analytical_query' && queryShape !== 'comparison' && !hojeEhAgora
    ? resolverPeriodo(mensagemAtualNormalizada, new Date())
    : null;

if (periodoRelativo) {
  estado.year = periodoRelativo.year ?? null;
  estado.month = periodoRelativo.month ?? null;
  estado.start_date = periodoRelativo.start_date ?? null;
  estado.end_date = periodoRelativo.end_date ?? null;

  // Situação atual com status é coorte ("dos criados ontem, quais estão em aberto"): fica.
  // Sem evento, ou com situação atual sem status, o período pede um evento de data.
  if (!estado.event || (estado.event === 'current_status' && !estado.statuses)) {
    estado.event = /\\bvisit/.test(mensagemAtualNormalizada)
      ? 'visited'
      : /\\bconclu|\\bfinaliz|\\bfechad/.test(mensagemAtualNormalizada)
        ? 'completed'
        : 'opened';
  }

  // "últimos 7 dias" é um período, e não "7 chamados": sem número de chamados na frase, o
  // limite que o modelo tirou do "7" cortaria a listagem.
  if (
    /\\bultim[oa]s \\d{1,3} (?:dias?|semanas?|mes(?:es)?)\\b/.test(mensagemAtualNormalizada) &&
    !/\\b\\d{1,3}\\s+(?:chamados?|tickets?)\\b/.test(mensagemAtualNormalizada)
  ) {
    estado.list_limit = null;
  }

  recentPeriods = adicionarPeriodoRecente(recentPeriods, {
    year: estado.year,
    month: estado.month,
    start_date: estado.start_date,
    end_date: estado.end_date,
  });
}

// Data fora do formato AAAA-MM-DD (o modelo já devolveu "yesterday") derruba a consulta
// com 422; sem a data, a pergunta ao menos responde sem o recorte.
const DATA_VALIDA = /^\\d{4}-\\d{2}-\\d{2}(?:[T ].*)?$/;

for (const campoData of ['start_date', 'end_date']) {
  if (
    estado[campoData] !== null &&
    estado[campoData] !== undefined &&
    !DATA_VALIDA.test(String(estado[campoData]).trim())
  ) {
    estado[campoData] = null;
  }
}

// O backend exige date_field sempre que há filtro de data.
if (
  !estado.date_field &&
  (estado.start_date || estado.end_date || estado.year || estado.month)
) {
  estado.date_field =
    estado.event === 'completed'
      ? 'completion_date'
      : estado.event === 'visited'
        ? 'visit_date'
        : 'created_on';
}

"""


def _no(workflow: dict, nome: str) -> dict:
    achados = [n for n in workflow["nodes"] if n["name"] == nome]
    if len(achados) != 1:
        raise SystemExit(f"no {nome!r} ausente ou duplicado")
    return achados[0]


def funcao_periodo() -> str:
    """O trecho puro de periodo.js, pronto para ir dentro do nó."""
    fonte = PERIODO_JS.read_text(encoding="utf-8")
    corpo = fonte.split(FIM_LOGICA, 1)[0]
    corpo = corpo.replace("'use strict';\n", "", 1)
    return corpo.strip() + "\n\n"


def patch_mescla(workflow: dict) -> None:
    parametros = _no(workflow, "Mesclar Estado da Consulta")["parameters"]
    codigo = parametros["jsCode"]
    # Recalcula sempre: se periodo.js mudou, o nó acompanha.
    if MARCADOR in codigo:
        inicio = codigo.index("// Resolve períodos relativos")
        fim = codigo.index("const entrada = $input.first().json;")
        codigo = codigo[:inicio] + codigo[fim:]
    if codigo.count("const entrada = $input.first().json;") != 1:
        raise SystemExit("ancora do inicio do no de mescla ausente ou duplicada")
    codigo = funcao_periodo() + codigo
    # Recalcula sempre também o bloco de aplicação: se o texto mudou, o nó acompanha.
    cabecalho = "// ==================================================\n// PERÍODO RELATIVO E DATAS VÁLIDAS"
    if cabecalho in codigo:
        codigo = codigo[: codigo.index(cabecalho)] + codigo[codigo.index(ANCORA) :]
    if codigo.count(ANCORA) != 1:
        raise SystemExit(f"ancora do bloco de periodo encontrada {codigo.count(ANCORA)} vezes (esperava 1)")
    codigo = codigo.replace(ANCORA, BLOCO + ANCORA, 1)
    parametros["jsCode"] = codigo


def add_datas_relativas(workflows: list[dict]) -> list[dict]:
    resultado = copy.deepcopy(workflows)
    if len(resultado) != 1:
        raise SystemExit("a exportacao deve conter exatamente um workflow")
    patch_mescla(resultado[0])
    return resultado


def main() -> None:
    origem, destino = map(Path, sys.argv[1:3])
    bruto = json.loads(origem.read_text(encoding="utf-8"))
    resultado = add_datas_relativas(bruto)
    destino.write_text(
        json.dumps(resultado, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
