$ErrorActionPreference = 'Stop'

$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

& "$repo\.venv\Scripts\python.exe" -m pytest backend/tests -q
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Push-Location frontend
npm run lint
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

npm run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Pop-Location

# O QA ponta a ponta do assistente foi removido e será reescrito (QA v2).
# Ver docs/superpowers/specs/2026-12-02-chat-chamados-qualidade-e-custo-design.md.
# Quando a v2 existir, o passo de execução volta aqui.
exit 0
