@echo off
setlocal
cd /d "%~dp0"
python -X utf8 scripts\verify.py
exit /b %ERRORLEVEL%
