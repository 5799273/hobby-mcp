@echo off
chcp 65001 >nul
title Hobby
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%USERPROFILE%\.venvs\hobby-mcp\Scripts\python.exe"
if not exist "%PY%" (
  echo Python not found. See README.md
  pause
  exit /b 1
)
"%PY%" -X utf8 mcp_client\web.py
if errorlevel 1 pause
