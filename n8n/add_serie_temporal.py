"""Agrupamento por tempo nos chamados corretivos: "quantos chamados por mês em 2026?".

Uso: python n8n/add_serie_temporal.py workflow-atual.json workflow-novo.json

Antes: o modelo interpretava certo (group_by = "month", event = opened, year = 2026), mas o
backend só agrupava por campos de texto e respondia 422 "group_by inválido: month", e o
usuário via "Error in workflow". O backend agora aceita group_by = month | year (data do
evento; sem ele, a de abertura), em ordem cronológica.

Este script ajusta o workflow:

- Interpretar Estado da Consulta: ensina "por mês" / "por ano" na seção de agrupamento.
- Montar Resposta Final: rótulos "Mês" e "Ano" para o título e para a coluna da tabela.

Idempotente. Sem coluna nova na Data Table e sem campo novo no parser (group_by já é livre).
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

PROMPT_ANCHOR = '"por status"\n→ group_by = status\n'
PROMPT_NOVO = (
    PROMPT_ANCHOR
    + """
"por mês", "mensal", "mês a mês", "evolução mensal", "ao longo dos meses"
→ group_by = month

"por ano", "anual", "ano a ano"
→ group_by = year

month e year agrupam pela DATA DO EVENTO: abertos → event = opened e date_field = created_on; concluídos → event = completed e date_field = completion_date; visitados → event = visited e date_field = visit_date. Sem evento na mensagem, o sistema agrupa pela data de abertura. O período citado ("em 2026", "de janeiro a agosto") continua sendo year/month ou start_date/end_date comuns em changes.
group_by = month ou year é uma série no tempo, e não uma comparação entre dois períodos (comparison continua só para "compare X com Y").
"""
)
PROMPT_MARCADOR = '"por mês", "mensal"'

LABELS_ANCHOR = "  total: 'Total',\n};"
LABELS_NOVO = "  total: 'Total',\n\n  month: 'Mês',\n  year: 'Ano',\n};"


def _no(workflow: dict, nome: str) -> dict:
    achados = [n for n in workflow["nodes"] if n["name"] == nome]
    if len(achados) != 1:
        raise SystemExit(f"no {nome!r} ausente ou duplicado")
    return achados[0]


def _um(texto: str, ancora: str, nome: str) -> None:
    n = texto.count(ancora)
    if n != 1:
        raise SystemExit(f"ancora de {nome} encontrada {n} vezes (esperava 1)")


def patch_prompt(workflow: dict) -> None:
    parametros = _no(workflow, "Interpretar Estado da Consulta")["parameters"]
    texto = parametros["text"]
    if PROMPT_MARCADOR in texto:
        return
    _um(texto, PROMPT_ANCHOR, "prompt/agrupamento")
    parametros["text"] = texto.replace(PROMPT_ANCHOR, PROMPT_NOVO, 1)


def patch_resposta(workflow: dict) -> None:
    parametros = _no(workflow, "Montar Resposta Final")["parameters"]
    codigo = parametros["jsCode"]
    if "month: 'Mês'" in codigo:
        return
    _um(codigo, LABELS_ANCHOR, "resposta/rotulos")
    parametros["jsCode"] = codigo.replace(LABELS_ANCHOR, LABELS_NOVO, 1)


def add_serie_temporal(workflows: list[dict]) -> list[dict]:
    resultado = copy.deepcopy(workflows)
    if len(resultado) != 1:
        raise SystemExit("a exportacao deve conter exatamente um workflow")
    patch_prompt(resultado[0])
    patch_resposta(resultado[0])
    return resultado


def main() -> None:
    origem, destino = map(Path, sys.argv[1:3])
    bruto = json.loads(origem.read_text(encoding="utf-8"))
    resultado = add_serie_temporal(bruto)
    destino.write_text(
        json.dumps(resultado, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
