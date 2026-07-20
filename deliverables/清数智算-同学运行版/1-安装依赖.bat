@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

where python >nul 2>nul || (echo [错误] 未找到 Python 3.10+ & pause & exit /b 1)
where node >nul 2>nul || (echo [错误] 未找到 Node.js 18+ & pause & exit /b 1)
where npm >nul 2>nul || (echo [错误] 未找到 npm & pause & exit /b 1)

echo [1/4] 创建 Python 虚拟环境...
if not exist "backend\.venv\Scripts\python.exe" python -m venv "backend\.venv" || goto :failed

echo [2/4] 更新 pip...
"backend\.venv\Scripts\python.exe" -m pip install --upgrade pip || goto :failed

echo [3/4] 安装后端依赖...
"backend\.venv\Scripts\python.exe" -m pip install -r "backend\requirements.txt" || goto :failed

echo [4/4] 安装前端依赖...
pushd frontend
call npm ci || (popd & goto :failed)
popd

echo.
echo 安装完成。现在运行 2-启动清数智算.bat
pause
exit /b 0

:failed
echo.
echo [失败] 依赖安装未完成，请保留窗口中的错误信息。
pause
exit /b 1
