$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed.' }
}
& ./.venv/Scripts/python.exe -m pip install -r requirements.lock
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& ./.venv/Scripts/python.exe scripts/init_local_env.py
if ($LASTEXITCODE -ne 0) { throw 'Local environment initialization failed.' }
docker info --format '{{.ServerVersion}}'
if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop, then run this script again.' }
docker build -f deploy/converter/Dockerfile -t danasand-converter:local .
if ($LASTEXITCODE -ne 0) { throw 'Converter build failed.' }
docker compose --env-file .env -f compose.yaml -f compose.test.yaml up -d --wait postgres redis
if ($LASTEXITCODE -ne 0) { throw 'Database startup failed.' }
& ./.venv/Scripts/python.exe scripts/provision_database_roles.py
if ($LASTEXITCODE -ne 0) { throw 'Database role provisioning failed.' }
docker compose --env-file .env --profile ops build
if ($LASTEXITCODE -ne 0) { throw 'Application build failed.' }
docker compose --env-file .env -f compose.yaml -f compose.test.yaml run --rm migration
if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }
& ./.venv/Scripts/python.exe scripts/provision_database_roles.py
if ($LASTEXITCODE -ne 0) { throw 'New table grants failed.' }
docker compose --env-file .env -f compose.yaml -f compose.test.yaml up -d web worker scheduler antivirus
if ($LASTEXITCODE -ne 0) { throw 'Service startup failed.' }
& (Join-Path $PSScriptRoot 'install-converter-task.ps1')
Write-Output 'Open http://127.0.0.1:8000. The converter runs as a supervised scheduled task.'
Write-Output 'First installation: run docker compose run --rm migration python manage.py bootstrap_admin.'

