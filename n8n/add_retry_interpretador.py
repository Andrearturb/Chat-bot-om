"""Nova tentativa automática no interpretador: o modelo grátis às vezes devolve fora do formato.

Uso: python n8n/add_retry_interpretador.py workflow-atual.json workflow-novo.json

Sintoma: de vez em quando o Gemini devolve uma saída que o Structured Output Parser rejeita
("Model output doesn't fit required format") ou responde com limite de uso, e o webhook cai com
"Error in workflow" — o usuário vê um erro para uma pergunta perfeitamente válida, que funciona
se repetida. A causa é a variação do modelo, não a pergunta; a correção é tentar de novo.

Este script liga "Retry On Fail" (3 tentativas, 1,5 s entre elas) no nó "Interpretar Estado da
Consulta". Idempotente. Custo: só há token extra quando uma tentativa falha.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

NO = "Interpretar Estado da Consulta"
TENTATIVAS = 3
ESPERA_MS = 1500


def add_retry(workflows: list[dict]) -> list[dict]:
    resultado = copy.deepcopy(workflows)
    if len(resultado) != 1:
        raise SystemExit("a exportacao deve conter exatamente um workflow")
    achados = [n for n in resultado[0]["nodes"] if n["name"] == NO]
    if len(achados) != 1:
        raise SystemExit(f"no {NO!r} ausente ou duplicado")
    no = achados[0]
    no["retryOnFail"] = True
    no["maxTries"] = TENTATIVAS
    no["waitBetweenTries"] = ESPERA_MS
    return resultado


def main() -> None:
    origem, destino = map(Path, sys.argv[1:3])
    bruto = json.loads(origem.read_text(encoding="utf-8"))
    destino.write_text(
        json.dumps(add_retry(bruto), ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
