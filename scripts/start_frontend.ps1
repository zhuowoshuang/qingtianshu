$ErrorActionPreference = "Stop"
$FrontendDir = Join-Path (Split-Path -Parent $PSScriptRoot) "frontend"
Set-Location $FrontendDir
$env:APP_ENV = "development"
$env:BACKEND_URL = "http://127.0.0.1:8001"
$env:NEXT_PUBLIC_API_BASE_URL = $env:BACKEND_URL
npm run dev
