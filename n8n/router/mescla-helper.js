'use strict';

// Executa o nó "Mesclar Estado da Consulta" do export canônico, com um shim mínimo
// de $input e $(), no mesmo padrão de domains.test.js. Não refatora o nó: se ele
// passar a ler outra referência do n8n, o shim lança e o teste acusa.
const fs = require('node:fs');

const caminho = process.env.MESCLA_WORKFLOW || '/n8n/workflows/chat-om-publicado.json';
const workflow = JSON.parse(fs.readFileSync(caminho, 'utf8'))[0];
const no = workflow.nodes.find((n) => n.name === 'Mesclar Estado da Consulta');
if (!no) {
  throw new Error(`nó "Mesclar Estado da Consulta" ausente em ${caminho}`);
}
const compilado = new Function('$input', '$', no.parameters.jsCode);

function mesclar({ anterior = {}, interpretacao, mensagem, sessionId = 'sessao-teste' }) {
  const referencias = {
    'Roteamento da Consulta': { estadoPreservado: anterior },
    'When chat message received': { chatInput: mensagem, sessionId },
  };
  const consulta = (nome) => {
    if (!(nome in referencias)) {
      throw new Error(`o nó de mescla leu uma referência nova do n8n: ${nome}`);
    }
    return { first: () => ({ json: referencias[nome] }) };
  };
  const entrada = { first: () => ({ json: { output: interpretacao } }) };
  return compilado(entrada, consulta)[0].json;
}

module.exports = { mesclar };
