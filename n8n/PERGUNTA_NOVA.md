# Pergunta nova nos chamados corretivos

## O problema

O estado da conversa é cumulativo: cada mensagem altera o estado anterior. Depois de consultar
uma praça, a pergunta completa "quero os chamados em aberto do fornecedor X" herdava a praça e
voltava vazia ("Considerei: Praça: Natal · Fornecedor: X").

## O que foi tentado e não funcionou

Um campo `fresh_start` no parser, com regra e exemplo quase idêntico no prompt: o modelo
respondeu `false` nas três tentativas. O prompt tem ~88 mil caracteres e uma instrução de
continuidade a mais não pesa nele. Não repetir.

## O que vale hoje

Decisão determinística no roteador (`n8n/router/route.js`, função `perguntaNova`). Recomeça
somente quando as três condições valem juntas:

1. a mensagem **abre como pedido**: "quero…", "liste…", "me mostre…", "quantos…", "quais…";
2. **nomeia os chamados** ("chamados", "tickets", "ordem de serviço"…);
3. **não traz marcador de continuidade**: "agora", "também", "desses", "mesma praça",
   "adicione", "tire", "coluna", "tabela", "só os…", "novamente", "anterior"…

Na dúvida, continua acumulando como antes. Só vale para `chamados_corretiva` com estado
anterior no mesmo domínio; ativos, custos e preventivos ficam de fora.

Quando recomeça, o nó "Roteamento da Consulta" devolve `freshStart` e `estadoPreservado = {}`:

- a mescla parte de estado vazio;
- o prompt do interpretador também mostra estado vazio, para o modelo emitir **todos** os
  filtros da mensagem (com estado cheio ele omitia os que coincidiam com o estado antigo).

A resposta continua mostrando "Considerei: …", então o usuário vê o que foi aplicado.

## Como aplicar

```
python n8n/add_fresh_start.py workflow-atual.json workflow-novo.json
```

Idempotente. Regera o jsCode do roteamento a partir de `route.js` e troca a expressão do
estado no prompt. Sem coluna nova na Data Table e sem texto novo no prompt. Depois siga o
procedimento de publicação de `docs/integracao-ativos-chat.md`.

`verificar_marco2.py` acusa "nó existente alterado" neste workflow, o que é esperado
(também ocorre com as exclusões).

## Ajuste junto: exceção não apaga o resto da pergunta

Em "quero os chamados em aberto exceto os de ar condicionado", o modelo omitia o status em
metade das tentativas (só `exclusions`, 4748 chamados). O bloco de exclusões do prompt agora diz
que a exceção não substitui o resto da pergunta e traz essa frase como exemplo. Medido ao vivo:
8 de 8 mantêm o status (antes, 3 de 6 falhavam). `add_exclusions.py` reescreve o bloco existente
em vez de pular.
