$ErrorActionPreference = "Stop"
$BackendDir = Join-Path (Split-Path -Parent $PSScriptRoot) "backend"
Set-Location $BackendDir
$env:PYTHONPATH = $BackendDir
$env:APP_ENV = "development"
$env:MOCK_DATA = "false"
$env:ADATA_USE_FIXTURES = "false"
alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "Database migration failed" }
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
