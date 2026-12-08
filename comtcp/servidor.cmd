@echo off
setlocal
cd /d "%~dp0"
set "PORT=%~1"
if not defined PORT set "PORT=9000"
if not defined PYTHON set "PYTHON=python"
echo [SERVER] TCP :%PORT% ^<--^> COM3
"%PYTHON%" -u tcp2com.py --config tcp2com.json --port "%PORT%" --verbose
exit /b %errorlevel%
