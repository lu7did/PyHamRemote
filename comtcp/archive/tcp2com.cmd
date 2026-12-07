@echo off
setlocal
cd /d "%~dp0.."
set "PORT=%~1"
if not defined PORT set "PORT=9000"
set "CONFIG=%~2"
if not defined CONFIG set "CONFIG=examples\tcp2com.windows.json"
if not defined PYTHON set "PYTHON=.venv\Scripts\python.exe"
python ../tcp2com.py --port 9000 --config etc/tcp2com.json %3 %4 %5 %6 %7 %8 %9
