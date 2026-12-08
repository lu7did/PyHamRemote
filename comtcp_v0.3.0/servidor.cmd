@echo off
setlocal
cd /d "%~dp0"
set "PORT=%~1"
if not defined PORT set "PORT=9000"
if not defined PYTHON set "PYTHON=python"
"%PYTHON%" tcp2com.py --config tcp2com.json --port "%PORT%" %2 %3 %4 %5 %6 %7 %8 %9
exit /b %errorlevel%
