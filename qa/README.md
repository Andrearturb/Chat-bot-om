# QA do assistente

**Estado:** o harness antigo foi removido em 2026-12-02 e o QA v2 ainda não foi
implementado.

O runner anterior não enviava mensagens ao n8n nem comparava estado: só executava o
SQL do oráculo e marcava "passou". Os cenários antigos fixavam o estado interno
inteiro em cada passo. Nada disso testava o assistente.

O desenho do substituto está em
[`docs/superpowers/specs/2026-12-02-chat-chamados-qualidade-e-custo-design.md`](../docs/superpowers/specs/2026-12-02-chat-chamados-qualidade-e-custo-design.md)
(Fase 1). Em resumo: o teste compara o **conjunto de chamados devolvido** com um SQL
de referência independente, em camadas que gastam modelo só onde precisam.

## O que ficou nesta pasta

| Arquivo | Situação |
|---|---|
| `config.py`, `n8n_client.py`, `database_client.py`, `backend_trace_client.py` | Base da v2; serão reescritos nas tasks T0 a T3 (o cliente precisa enviar o comprovante de acesso). |
| `Dockerfile`, serviço `qa` do compose | Mantidos; o comando de execução volta quando a v2 existir. |
| `verify_cost_sample.py` | **Não é teste do assistente.** Verifica uma extração de custos contra o dCentros; ver `docs/integracao-bi-custos.md`. |
| `reports/` | Vazia; recebe a linha de base da v2. |

## Recuperar o harness antigo

Tudo está no histórico do git, por exemplo:

```
git show HEAD:qa/runner.py
git show HEAD:qa/scenarios/combined_filters.json
```
