$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Virtual environment setup failed.' }
}
& ./.venv/Scripts/python.exe -m pip install -r requirements.lock
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check network access before continuing.' }
New-Item -ItemType Directory -Force -Path var | Out-Null
& ./.venv/Scripts/python.exe scripts/init_local_env.py
if ($LASTEXITCODE -ne 0) { throw 'Local environment initialization failed.' }
& ./.venv/Scripts/python.exe manage.py check
if ($LASTEXITCODE -ne 0) { throw 'Django checks failed.' }
& ./.venv/Scripts/python.exe manage.py makemigrations --check --dry-run
if ($LASTEXITCODE -ne 0) { throw 'Migration drift detected; review before applying.' }
& ./.venv/Scripts/python.exe manage.py migrate
if ($LASTEXITCODE -ne 0) { throw 'Migration failed.' }
& ./.venv/Scripts/python.exe manage.py test tests.integration
if ($LASTEXITCODE -ne 0) { throw 'Integration tests failed.' }
Write-Output 'Setup checks passed. Run manage.py bootstrap_admin, then manage.py runserver --insecure (local development only).'
