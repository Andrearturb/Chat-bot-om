'use strict';

// Executa o nó "Montar Resposta Final" do export canônico com um shim mínimo de $input e $(),
// no mesmo padrão de mescla-helper.js. Devolve o texto que o usuário veria.
const fs = require('node:fs');

const caminho = process.env.MESCLA_WORKFLOW || '/n8n/workflows/chat-om-publicado.json';
const workflow = JSON.parse(fs.readFileSync(caminho, 'utf8'))[0];
const no = workflow.nodes.find((n) => n.name === 'Montar Resposta Final');
if (!no) {
  throw new Error(`nó "Montar Resposta Final" ausente em ${caminho}`);
}
const compilado = new Function('$input', '$', no.parameters.jsCode);

function montar({ resultado, estado = {}, mensagem = 'pergunta de teste' }) {
  const referencias = {
    'When chat message received': { chatInput: mensagem, sessionId: 'sessao-teste' },
    'Mesclar Estado da Consulta': estado,
  };
  const consulta = (nome) => {
    if (!(nome in referencias)) {
      throw new Error(`o nó de resposta leu uma referência nova do n8n: ${nome}`);
    }
    return { first: () => ({ json: referencias[nome] }) };
  };
  const entrada = { first: () => ({ json: resultado }) };
  return compilado(entrada, consulta)[0].json.output;
}

module.exports = { montar };
