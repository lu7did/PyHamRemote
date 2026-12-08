@echo off
setlocal
rem Administrator; use NEW unused COM names.
if "%~2"=="" (echo Uso: %~nx0 COM20 COM21 [ruta-a-setupc.exe] & exit /b 2)
set "SETUPC=%~3"
if not defined SETUPC set "SETUPC=%ProgramFiles(x86)%\com0com\setupc.exe"
if not exist "%SETUPC%" (echo No se encontro setupc.exe & exit /b 1)
"%SETUPC%" install PortName=%~1,cts=rrts,dsr=rdtr,dcd=rout1,ri=rout2 PortName=%~2,cts=rrts,dsr=rdtr,dcd=rout1,ri=rout2 || exit /b 1
"%SETUPC%" list
