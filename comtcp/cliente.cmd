@echo off
setlocal
cd /d "%~dp0"
set "HOST=%~1"
if not defined HOST set "HOST=zt-lu7dz"
set "PORT=%~2"
if not defined PORT set "PORT=9000"
if not defined PYTHON set "PYTHON=python"
echo [CLIENT] COM6 application ^<--^> COM7 bridge ^<--^> %HOST%:%PORT%
"%PYTHON%" -u com2tcp.py --config com2tcp.json --ip "%HOST%" --port "%PORT%" --verbose
exit /b %errorlevel%
