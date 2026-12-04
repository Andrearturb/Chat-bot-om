# Pedidos fora de escopo

O chat só **consulta** e só conhece o que já está registrado. Antes desta mudança, dois tipos
de pedido eram tratados como consulta e davam resposta enganosa:

| Pergunta | Resposta antes | Resposta agora |
|---|---|---|
| "feche todos os chamados do fornecedor Jaefson" | "Foram concluídos 175 chamados" (parece que fechou) | aviso: só consulta; alterar é no Tape |
| "cancele o chamado 5387" | erro do workflow | aviso: só consulta |
| "quais chamados vão atrasar na semana que vem?" | listagem de 5462 chamados | aviso: sem previsão nem prazo/SLA |
| "quais chamados estão atrasados?" | 192 chamados em aberto, como se houvesse prazo | aviso: sem previsão nem prazo/SLA |

Cada aviso vem com 6 exemplos do que o chat faz. Todos foram executados contra o chat real
antes de entrarem no texto (`add_fora_escopo.py`). Se um deles deixar de funcionar, troque o
exemplo, não o aviso.

## Como decide

`foraDeEscopo()` em `n8n/router/route.js`, determinístico, antes de qualquer modelo (o modelo
não é chamado e nada é gravado no estado, então o contexto da conversa sobrevive).

- **escrita:** verbo de alteração (fechar, encerrar, cancelar, aprovar, criar, atribuir,
  atualizar…) no imperativo ou infinitivo, **logo no começo** da mensagem e perto de "chamado".
  Não pega "concluídos", "cancelados", "quero os chamados para aprovar" nem "crie uma tabela
  dos chamados".
- **previsao:** futuro ("vão atrasar", "previsão", "semana que vem", "amanhã", "projete") em
  qualquer domínio; atraso/prazo/SLA/vencido **somente** em chamados corretivos. Preventivas
  têm o próprio "atrasadas" e ativos têm validade ("extintores vencidos"): seguem normalmente.

Na dúvida a mensagem segue como consulta. Os casos aceitos e recusados estão em
`n8n/router/route.test.js`.

## Como aplicar

```
python n8n/add_fora_escopo.py workflow-atual.json workflow-novo.json
```

Idempotente; regera o nó de roteamento de `route.js` e troca a resposta de "Responder Assunto
Desconhecido". Depois, procedimento de publicação de `docs/integracao-ativos-chat.md`.
