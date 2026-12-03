"""Pergunta nova nos chamados corretivos: descarta o estado da conversa anterior.

Uso: python n8n/add_fresh_start.py workflow-atual.json workflow-novo.json

Problema: o estado da conversa é cumulativo. Depois de consultar uma praça, a pergunta
completa "quero os chamados em aberto do fornecedor X" herdava a praça e voltava vazia.
Pedir ao modelo que decidisse isso (campo `fresh_start`, com exemplo quase idêntico no
prompt) não funcionou: ele respondia "continuação" nas três tentativas.

Solução determinística, a mesma família do roteador: `perguntaNova()` em
n8n/router/route.js. O nó "Roteamento da Consulta" devolve `freshStart` e, quando
verdadeiro, `estadoPreservado = {}`. Dois pontos passam a enxergar estado vazio:

- "Mesclar Estado da Consulta", que já lê `estadoPreservado` do roteamento (nada a mudar
  nele);
- "Interpretar Estado da Consulta", cujo prompt lia o estado direto de "Buscar Estado da
  Conversa": a expressão passa a usar `{}` quando `freshStart` for verdadeiro, para o
  modelo emitir TODOS os filtros da mensagem em vez de omitir os que coincidem com o
  estado antigo.

Idempotente. Não adiciona campo ao parser, coluna na Data Table nem texto ao prompt
(custo de tokens inalterado). O jsCode do roteamento é regerado de route.js.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from add_asset_query_branch import router_code  # noqa: E402

ESTADO_ANTIGO = "{{ JSON.stringify($('Buscar Estado da Conversa').first().json) }}"
ESTADO_NOVO = (
    "{{ JSON.stringify($('Roteamento da Consulta').first().json.freshStart ? {} : "
    "$('Buscar Estado da Conversa').first().json) }}"
)


def _no(workflow: dict, nome: str) -> dict:
    achados = [n for n in workflow["nodes"] if n["name"] == nome]
    if len(achados) != 1:
        raise SystemExit(f"no {nome!r} ausente ou duplicado")
    return achados[0]


def patch_roteamento(workflow: dict) -> None:
    _no(workflow, "Roteamento da Consulta")["parameters"]["jsCode"] = router_code()


def patch_prompt(workflow: dict) -> None:
    parametros = _no(workflow, "Interpretar Estado da Consulta")["parameters"]
    texto = parametros["text"]
    if ESTADO_NOVO in texto:
        return
    n = texto.count(ESTADO_ANTIGO)
    if n != 1:
        raise SystemExit(f"expressao do estado anterior encontrada {n} vezes (esperava 1)")
    parametros["text"] = texto.replace(ESTADO_ANTIGO, ESTADO_NOVO, 1)


def add_fresh_start(workflows: list[dict]) -> list[dict]:
    resultado = copy.deepcopy(workflows)
    if len(resultado) != 1:
        raise SystemExit("a exportacao deve conter exatamente um workflow")
    patch_roteamento(resultado[0])
    patch_prompt(resultado[0])
    return resultado


def main() -> None:
    origem, destino = map(Path, sys.argv[1:3])
    bruto = json.loads(origem.read_text(encoding="utf-8"))
    resultado = add_fresh_start(bruto)
    destino.write_text(
        json.dumps(resultado, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
