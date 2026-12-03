FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y gcc curl && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /tmp/backend-requirements.txt
RUN pip install --no-cache-dir -r /tmp/backend-requirements.txt

COPY . /app

# QA v2 em construção: o runner antigo foi removido. O comando de execução
# volta aqui quando a v2 existir (ver o spec de 2026-12-02 em docs/superpowers/specs/).
CMD ["python", "-c", "print('QA v2 ainda nao implementado: ver docs/superpowers/specs/2026-12-02-chat-chamados-qualidade-e-custo-design.md')"]
