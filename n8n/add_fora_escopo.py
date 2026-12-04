"""Pedidos fora de escopo: o chat avisa o que não faz e dá exemplos do que faz.

Uso: python n8n/add_fora_escopo.py workflow-atual.json workflow-novo.json

Antes: "feche todos os chamados do fornecedor X" virava a listagem dos concluídos ("Foram
concluídos 175 chamados", que parece que fechou) e "quais estão atrasados?" virava a
listagem dos abertos, como se houvesse prazo.

Agora `foraDeEscopo()` (n8n/router/route.js) classifica a mensagem antes de qualquer
modelo: `escrita` (fechar, cancelar, aprovar, criar, alterar…) ou `previsao` (previsão,
semana que vem, SLA, prazo, atrasados…). O roteamento devolve `domain: desconhecido` com
`motivo`, e o nó "Responder Assunto Desconhecido" responde com texto fixo + exemplos.
Nenhuma chamada ao modelo e nada gravado no estado da conversa (o contexto sobrevive).

Idempotente. Toca dois nós: Roteamento da Consulta (regerado de route.js) e Responder
Assunto Desconhecido. Sem coluna nova e sem texto novo nos prompts.

Os exemplos citados na resposta foram executados contra o chat real antes de entrarem aqui.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from add_asset_query_branch import router_code  # noqa: E402

RESPOSTA_JS = r"""// Texto fixo para o que o chat não faz. `motivo` vem do nó de roteamento
// (escrita | previsao); sem motivo é o caso antigo: assunto não identificado.
const motivo = $json.motivo ?? null;

const exemplos = [
  'Por exemplo, posso:',
  '• contar — "quantos chamados estão em aberto na praça Natal?"',
  '• listar — "quero os chamados em atendimento do fornecedor Jaefson"',
  '• tirar uma parte — "todos os chamados em aberto, exceto os de ar condicionado"',
  '• ranking — "quais as 5 lojas com mais chamados em aberto?"',
  '• comparar — "compare os chamados abertos em julho e agosto de 2026"',
  '• depois de uma lista — "adicione a coluna fornecedor"',
];

let linhas;
if (motivo === 'escrita') {
  linhas = [
    'Eu só consulto dados: não consigo fechar, cancelar, aprovar, criar nem alterar chamados. Para isso, faça a alteração direto no Tape.',
    '',
    ...exemplos,
  ];
} else if (motivo === 'previsao') {
  linhas = [
    'Não faço previsões e não tenho prazo nem SLA dos chamados: trabalho só com o que já está registrado (abertura, atendimento e conclusão).',
    '',
    ...exemplos,
  ];
} else {
  linhas = [
    'Não identifiquei sobre qual assunto você está perguntando.',
    '',
    'Posso consultar:',
    '• chamados corretivos — "quantos chamados estão abertos?"',
    '• chamados preventivos — "quantas preventivas estão em atendimento?"',
    '• ativos — "quantos extintores há na loja 4006?"',
    '• custos de manutenção — "quanto foi gasto em agosto?"',
    '',
    'Reformule citando o assunto e eu busco.',
  ];
}

return [{ json: { output: linhas.join('\n') } }];"""


def _no(workflow: dict, nome: str) -> dict:
    achados = [n for n in workflow["nodes"] if n["name"] == nome]
    if len(achados) != 1:
        raise SystemExit(f"no {nome!r} ausente ou duplicado")
    return achados[0]


def add_fora_escopo(workflows: list[dict]) -> list[dict]:
    resultado = copy.deepcopy(workflows)
    if len(resultado) != 1:
        raise SystemExit("a exportacao deve conter exatamente um workflow")
    workflow = resultado[0]
    _no(workflow, "Roteamento da Consulta")["parameters"]["jsCode"] = router_code()
    _no(workflow, "Responder Assunto Desconhecido")["parameters"]["jsCode"] = RESPOSTA_JS
    return resultado


def main() -> None:
    origem, destino = map(Path, sys.argv[1:3])
    bruto = json.loads(origem.read_text(encoding="utf-8"))
    resultado = add_fora_escopo(bruto)
    destino.write_text(
        json.dumps(resultado, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
