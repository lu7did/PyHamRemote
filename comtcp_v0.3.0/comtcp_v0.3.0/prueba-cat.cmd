@echo off
setlocal
cd /d "%~dp0"
set "PORT=%~1"
if not defined PORT set "PORT=COM6"
if not defined PYTHON set "PYTHON=python"
"%PYTHON%" cat_test.py --port "%PORT%" %2 %3 %4 %5 %6 %7 %8 %9
exit /b %errorlevel%
