param(
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $ProjectRoot "backend"
$FrontendDir = Join-Path $ProjectRoot "frontend"
$RuntimeDir = Join-Path $ProjectRoot "tmp\runtime"
$LogDir = Join-Path $ProjectRoot "logs"
$BackendPort = 8001
$FrontendPort = 4101

New-Item -ItemType Directory -Force -Path $RuntimeDir, $LogDir | Out-Null

function Stop-ManagedProcess([string]$PidFile) {
    if (-not (Test-Path -LiteralPath $PidFile)) { return }
    $savedPid = (Get-Content -LiteralPath $PidFile -Raw).Trim()
    if ($savedPid -match '^\d+$') {
        $process = Get-Process -Id ([int]$savedPid) -ErrorAction SilentlyContinue
        if ($process) {
            Stop-Process -Id $process.Id -Force
            $process.WaitForExit(5000)
        }
    }
    Remove-Item -LiteralPath $PidFile -Force -ErrorAction SilentlyContinue
}

function Assert-PortAvailable([int]$Port) {
    $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($listener) {
        throw "Port $Port is already used by unmanaged PID(s): $($listener.OwningProcess -join ',')."
    }
}

function Wait-Http([string]$Url, [int]$Attempts = 40) {
    for ($attempt = 1; $attempt -le $Attempts; $attempt++) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500) { return }
        } catch {
            Start-Sleep -Milliseconds 750
        }
    }
    throw "Service did not become ready: $Url"
}

Write-Host "Qingshu: starting real-data local preview" -ForegroundColor Cyan

$pythonVersion = & python --version 2>&1
$nodeVersion = & node --version 2>&1
Write-Host "Python: $pythonVersion"
Write-Host "Node: $nodeVersion"

$backendPidFile = Join-Path $RuntimeDir "backend.pid"
$frontendPidFile = Join-Path $RuntimeDir "frontend.pid"
Stop-ManagedProcess $backendPidFile
Stop-ManagedProcess $frontendPidFile
Start-Sleep -Milliseconds 500
Assert-PortAvailable $BackendPort
Assert-PortAvailable $FrontendPort

Push-Location $BackendDir
try {
    $env:PYTHONPATH = $BackendDir
    $env:APP_ENV = "development"
    $env:MOCK_DATA = "false"
    $env:ADATA_USE_FIXTURES = "false"
    alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Database migration failed" }
} finally {
    Pop-Location
}

$env:BACKEND_URL = "http://127.0.0.1:$BackendPort"
$env:NEXT_PUBLIC_API_BASE_URL = $env:BACKEND_URL
$env:APP_ENV = "production"
$env:NEXT_DIST_DIR = ".next-prod"
$env:NEXT_TELEMETRY_DISABLED = "1"
if (-not $SkipBuild) {
    Push-Location $FrontendDir
    try {
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
    } finally {
        Pop-Location
    }
}

$standaloneDir = Join-Path $FrontendDir ".next-prod\standalone"
$standaloneServer = Join-Path $standaloneDir "server.js"
if (-not (Test-Path -LiteralPath $standaloneServer)) {
    throw "Standalone frontend build is missing. Run without -SkipBuild first."
}
$standaloneDistDir = Join-Path $standaloneDir ".next-prod"
New-Item -ItemType Directory -Force -Path $standaloneDistDir | Out-Null
Copy-Item -LiteralPath (Join-Path $FrontendDir ".next-prod\static") -Destination $standaloneDistDir -Recurse -Force
Copy-Item -LiteralPath (Join-Path $FrontendDir "public") -Destination $standaloneDir -Recurse -Force

$env:PYTHONPATH = $BackendDir
$env:APP_ENV = "development"
$env:MOCK_DATA = "false"
$env:ADATA_USE_FIXTURES = "false"
$backend = Start-Process -FilePath "python" `
    -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort", "--log-level", "info") `
    -WorkingDirectory $BackendDir -PassThru -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $LogDir "backend.out.log") `
    -RedirectStandardError (Join-Path $LogDir "backend.err.log")
$backend.Id | Set-Content -LiteralPath $backendPidFile -Encoding ascii

try {
    Wait-Http "http://127.0.0.1:$BackendPort/api/health"

    $env:APP_ENV = "production"
    $env:BACKEND_URL = "http://127.0.0.1:$BackendPort"
    $env:NEXT_PUBLIC_API_BASE_URL = $env:BACKEND_URL
    $env:NEXT_DIST_DIR = ".next-prod"
    $env:PORT = "$FrontendPort"
    $env:HOSTNAME = "127.0.0.1"
    $frontend = Start-Process -FilePath "node" `
        -ArgumentList @(".next-prod/standalone/server.js") `
        -WorkingDirectory $FrontendDir -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $LogDir "frontend.out.log") `
        -RedirectStandardError (Join-Path $LogDir "frontend.err.log")
    $frontend.Id | Set-Content -LiteralPath $frontendPidFile -Encoding ascii
    Wait-Http "http://127.0.0.1:$FrontendPort/login"
} catch {
    Stop-ManagedProcess $backendPidFile
    Stop-ManagedProcess $frontendPidFile
    throw
}

Write-Host "Backend: http://127.0.0.1:$BackendPort" -ForegroundColor Green
Write-Host "Frontend: http://127.0.0.1:$FrontendPort" -ForegroundColor Green
Write-Host "Logs: $LogDir"
Write-Host "Real database mode. Provider gaps stay explicit; no fixture data is injected." -ForegroundColor Yellow
