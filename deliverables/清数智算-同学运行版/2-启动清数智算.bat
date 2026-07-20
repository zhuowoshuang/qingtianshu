@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

if not exist "backend\.venv\Scripts\python.exe" (
  echo [错误] 尚未安装后端依赖，请先运行 1-安装依赖.bat
  pause
  exit /b 1
)
if not exist "frontend\node_modules" (
  echo [错误] 尚未安装前端依赖，请先运行 1-安装依赖.bat
  pause
  exit /b 1
)

start "清数智算后端" cmd /k "cd /d ""%~dp0backend"" && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001"
start "清数智算前端" cmd /k "cd /d ""%~dp0frontend"" && npm run dev"

timeout /t 4 /nobreak >nul
start "" "http://127.0.0.1:4101/login"
echo 前端和后端已在两个独立窗口启动。关闭对应窗口即可停止服务。
exit /b 0
