@echo off
setlocal
cd /d "%~dp0"
set "HOST=%~1"
if not defined HOST set "HOST=zt-lu7dz"
set "PORT=%~2"
if not defined PORT set "PORT=9000"
if not defined PYTHON set "PYTHON=python"
"%PYTHON%" com2tcp.py --config com2tcp.json --ip "%HOST%" --port "%PORT%" %3 %4 %5 %6 %7 %8 %9
exit /b %errorlevel%
