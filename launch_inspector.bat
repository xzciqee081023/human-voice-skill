@echo off
setlocal
cd /d "%~dp0"

set "PY_EXE=C:\Python314\python.exe"
if not exist "%PY_EXE%" (
    set "PY_EXE=python"
)

echo Starting Human-Voice Inspector at http://127.0.0.1:8765 ...
"%PY_EXE%" hv.py serve --port 8765
pause
