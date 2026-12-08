@echo off
setlocal
cd /d "%~dp0.."
if "%~1"=="" (echo Uso: %~nx0 host [puerto] [config.json] [--verbose] & exit /b 2)
set "PORT=%~2"
if not defined PORT set "PORT=9000"
set "CONFIG=%~3"
if not defined CONFIG set "CONFIG=examples\com2tcp.windows.json"
if not defined PYTHON set "PYTHON=.venv\Scripts\python.exe"
"%PYTHON%" com2tcp.py --ip "%~1" --port "%PORT%" --config "%CONFIG%" %4 %5 %6 %7 %8 %9
