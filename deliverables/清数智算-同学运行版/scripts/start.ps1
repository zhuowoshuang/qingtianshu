# 清数智算 - 一键启动脚本
# 用法: powershell -ExecutionPolicy Bypass -File scripts/start.ps1

$ErrorActionPreference = "Continue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BackendPort = 8010
$FrontendPort = 4101

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  清数智算 - 智能投研工作台启动脚本" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Step 1: Clear .next cache
Write-Host "[1/5] 清除前端构建缓存..." -ForegroundColor Yellow
$nextDir = Join-Path $ProjectRoot "frontend\.next"
if (Test-Path $nextDir) {
    Remove-Item -Recurse -Force $nextDir
    Write-Host "  已清除 .next 缓存" -ForegroundColor Green
} else {
    Write-Host "  无需清除" -ForegroundColor Gray
}

# Step 2: Check Python
Write-Host "[2/5] 检查 Python..." -ForegroundColor Yellow
$python = "python"
try {
    $pyVer = & $python --version 2>&1
    Write-Host "  $pyVer" -ForegroundColor Green
} catch {
    Write-Host "  Python 未找到，请安装 Python 3.11+" -ForegroundColor Red
    exit 1
}

# Step 3: Check Node
Write-Host "[3/5] 检查 Node.js..." -ForegroundColor Yellow
$node = "node"
try {
    $nodeVer = & $node --version 2>&1
    Write-Host "  $nodeVer" -ForegroundColor Green
} catch {
    Write-Host "  Node.js 未找到，请安装 Node.js 18+" -ForegroundColor Red
    exit 1
}

# Step 4: Start backend
Write-Host "[4/5] 启动后端 (port $BackendPort)..." -ForegroundColor Yellow
$backendDir = Join-Path $ProjectRoot "backend"
$env:PYTHONPATH = $backendDir
$env:MOCK_DATA = "true"
$backendJob = Start-Job -ScriptBlock {
    param($dir, $port, $pythonPath, $mockData)
    Set-Location $dir
    $env:PYTHONPATH = $pythonPath
    $env:MOCK_DATA = $mockData
    & python -m uvicorn app.main:app --host 127.0.0.1 --port $port --log-level warning
} -ArgumentList $backendDir, $BackendPort, $backendDir, "true"

Start-Sleep -Seconds 5
$backendOk = $false
for ($i = 0; $i -lt 10; $i++) {
    try {
        $health = Invoke-WebRequest -Uri "http://127.0.0.1:$BackendPort/api/health" -UseBasicParsing -TimeoutSec 2
        if ($health.StatusCode -eq 200) {
            $backendOk = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 2
    }
}
if ($backendOk) {
    Write-Host "  后端启动成功" -ForegroundColor Green
} else {
    Write-Host "  后端启动失败，请检查日志" -ForegroundColor Red
    exit 1
}

# Step 5: Start frontend
Write-Host "[5/5] 启动前端 (port $FrontendPort)..." -ForegroundColor Yellow
$frontendDir = Join-Path $ProjectRoot "frontend"
$env:NEXT_PUBLIC_API_URL = "http://127.0.0.1:$BackendPort"
$frontendJob = Start-Job -ScriptBlock {
    param($dir, $port, $apiUrl)
    Set-Location $dir
    $env:NEXT_PUBLIC_API_URL = $apiUrl
    & node node_modules/next/dist/bin/next dev -p $port
} -ArgumentList $frontendDir, $FrontendPort, "http://127.0.0.1:$BackendPort"

Start-Sleep -Seconds 8
$frontendOk = $false
for ($i = 0; $i -lt 10; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$FrontendPort" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) {
            $frontendOk = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 2
    }
}
if ($frontendOk) {
    Write-Host "  前端启动成功" -ForegroundColor Green
} else {
    Write-Host "  前端启动失败，请检查日志" -ForegroundColor Red
    exit 1
}

# Summary
Write-Host ""
Write-Host "========================================" -ForegroundColor Green
Write-Host "  启动完成！" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Green
Write-Host ""
Write-Host "  前端: http://localhost:$FrontendPort" -ForegroundColor Cyan
Write-Host "  后端: http://localhost:$BackendPort" -ForegroundColor Cyan
Write-Host ""
Write-Host "  开发账号请查看本地环境变量配置" -ForegroundColor Yellow
Write-Host ""
Write-Host "  按 Ctrl+C 停止服务" -ForegroundColor Gray
Write-Host ""

# Keep running
try {
    while ($true) {
        Start-Sleep -Seconds 1
    }
} finally {
    Write-Host "正在停止服务..." -ForegroundColor Yellow
    Stop-Job -Job $backendJob, $frontendJob -ErrorAction SilentlyContinue
    Remove-Job -Job $backendJob, $frontendJob -Force -ErrorAction SilentlyContinue
}
