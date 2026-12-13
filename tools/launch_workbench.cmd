@echo off
chcp 65001 >nul
setlocal
title Human-Voice Workbench (PC & LAN)
cd /d "%~dp0.."

set "PY_EXE=C:\Python314\python.exe"
if not exist "%PY_EXE%" (
    set "PY_EXE=python"
)

"%PY_EXE%" -c "import socket, sys; s = socket.socket(); s.settimeout(0.35); sys.exit(0 if s.connect_ex(('127.0.0.1', 8765)) == 0 else 1)"
if %errorlevel% equ 0 (
    start "" "http://127.0.0.1:8765/"
    exit /b 0
)

"%PY_EXE%" hv.py serve --port 8765 --lan
pause
