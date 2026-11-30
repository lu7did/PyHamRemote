@Rem *---------------------------------------------------------------------------------------*
@Rem *                          LU7DZ/LT7D DX/Contest Station setup                          *
@Rem *---------------------------------------------------------------------------------------*
@Cls
@set pgmPATH="C:\Program Files (x86)"
@set myPATH="E:\Users\Public\LU7HZ\Personal\Contest"
@set CWSKIMMERPATH="%pgmPATH%\Afreet\CwSkimmer"
@set N1MMPATH=%pgmPATH%"\N1MM Logger+"
@set DXPROXY="H:\Mi unidad\MyGoogle\Personal\Contest\PyHamRemote\dx_proxy"
@set PYSPLIT="H:\Mi unidad\MyGoogle\Personal\Contest\PyHamRemote\PySplit"
@Rem *---------------------------------------------------------------------------*
@Rem * Configuración correcta WinTelnetX
@Rem * Configurar sources de Cluster stream
@Rem * (RBN) telnet.reversebeacon.net:7000
@Rem * (LU9DA) lu9da.no-ip.org:9000
@Rem * (LU9DA-RBN) lu9da.no-ip.org:7300
@Rem * (PROXY) localhost:9000
@Rem *
@Rem * Conectar todos los sources a RXTEL mediante una Route
@Rem * 
@Rem * N1MM debe estar configurado para recibir solo spots regionales (SA)
@Rem *---------------------------------------------------------------------------*
@set WINTELNETXPATH="E:\Users\Public\LU7HZ\Personal\Contest\WinTelnetX"
@Set WINTELNETXINI=".\ini\\LU7HZ_RBN_plus_LU9DA_to_N1MM.ini"
@Set DXATLASPATH=%pgmPATH%"\Afreet\DX Atlas"
@Set WTPATH="C:\Program Files (x86)\Win-Test"
@Set AA3PATH="C:\AALog3"
@Set BMPATH="C:\Program Files (x86)\Afreet\BandMaster"
@Set WSJTXPATH="C:\WSJT\wsjtx"
@Set N1MMWORK="C:\Program Files (x86)\N1MM Logger+\SkinsAndLayouts"
@Set N1MMPROGRAM="C:\Program Files (x86)\N1MM Logger+\N1MM logger.net"
@Set MRPATH=
@Rem *---------------------------------------------------------------------------------------*
@Rem *                                  Station Data                                         *
@Rem *---------------------------------------------------------------------------------------*
@Set CALLSIGN=LT7D
@Set CONTEST=ARRLDX
@Set RIG=FT2K
@type %myPATH%\LU7DZ.txt
@ECHO off
@Echo .
@Echo Select station configuration to operate:
@Echo .
@Echo [1] Win-Test Logger
@Echo [2] N1MM Logger contest
@Echo [3] DX HF (AALog3)
@Echo [4] DX 50 MHz (AALog3)
@Echo [5] Digital (WSJTX)
@Echo [6] Morse Runner Trainer
@Echo [7] Pileup Runner Trainer
@Echo [8] Launch DX Proxy
@Echo [9] Launch WinTelnetX/DXProxy
@Echo [0] Exit Script

@ECHO off
@Echo .
@CHOICE /C:1234567890

@Rem *---------------------------------------------------------------------------*
@Rem *                            Station configuration options                  *
@Rem *---------------------------------------------------------------------------*
@IF %ERRORLEVEL% EQU 9 GOTO WTELNETX
@IF %ERRORLEVEL% EQU 8 GOTO GoPROXY
@IF %ERRORLEVEL% EQU 7 GOTO PUR
@IF %ERRORLEVEL% EQU 6 GOTO MORSERUNNER
@IF %ERRORLEVEL% EQU 5 GOTO WSJTX
@IF %ERRORLEVEL% EQU 4 GOTO DX_50MHz
@IF %ERRORLEVEL% EQU 3 GOTO DX_HF
@IF %ERRORLEVEL% EQU 2 GOTO N1MM
@IF %ERRORLEVEL% EQU 1 GOTO WTELNETX
@IF %ERRORLEVEL% EQU 0 GOTO End
@GoTo End

:WTELNETX
@Call :LoadPROXY

@Rem *---------------------------------------------------------------------------*
@Rem *                                Launch WinTelnetX                          *
@Rem *---------------------------------------------------------------------------*

@Call :WinTelnetX
@GoTo End

@Rem *---------------------------------------------------------------------------*
@Rem *                                Launch DX Proxy                            *
@Rem *---------------------------------------------------------------------------*
:GoPROXY
@Call :LoadPROXY
@GoTo End


@Rem *---------------------------------------------------------------------------*
@Rem *                           Digital Configuration Options                   *
@Rem *---------------------------------------------------------------------------*
:PUR
@Call :PileUpRunner
@GoTo KillLogger


@Rem *---------------------------------------------------------------------------*
@Rem *                           Digital Configuration Options                   *
@Rem *---------------------------------------------------------------------------*
:MORSERUNNER
@Call :CWSKIMMER
@Call :MR
@GoTo KillLogger

@Rem *---------------------------------------------------------------------------*
@Rem *                           Digital Configuration Options                   *
@Rem *---------------------------------------------------------------------------*
:WSJTX
@Call :WSJTXLOAD
@GoTo KillLogger

@Rem *---------------------------------------------------------------------------*
@Rem *                           DX  Configuration Options                       *
@Rem *---------------------------------------------------------------------------*
:DX_50MHz
@Call :CWSKIMMER_50MHz
@Call :DXATLAS
@Call :BandMaster
@Call :AA3Logger
@GoTo KillLogger

@Rem *---------------------------------------------------------------------------*
@Rem *                           DX  Configuration Options                       *
@Rem *---------------------------------------------------------------------------*
:DX_HF
@Call :CWSKIMMERA
@Call :DXATLAS
@Call :BandMaster
@Call :AA3Logger
@GoTo KillLogger

@Rem *---------------------------------------------------------------------------*
@Rem *                           N1MM Configuration Options                      *
@Rem *---------------------------------------------------------------------------*
:N1MM
@Echo Revisa lock de Audiolog
@Cd %myPath%
@IF EXIST .\AudioLog.LCK (
  @Echo Lock detected, already working then jump into loading N1MM
  @GoTo LoadModules
) ELSE (
  @Echo Ready to start audio support
)

@Echo .
@Echo Load Audio Support? (S/N)
@Echo .
@CHOICE /C:SN

@IF ERRORLEVEL 2 GOTO LoadModules
@IF ERRORLEVEL 1 GOTO AUDIO

:AUDIO
@Rem -------------------------------------------------------------
@Rem Loading Audio Support
@Rem -------------------------------------------------------------
@echo off

@Cd %myPATH%

@Rem --------------------------------------------------------------------------------
@Rem Get data to create file
@Rem --------------------------------------------------------------------------------
If "%CALLSIGN%"=="" GoTo GetData
@GoTo LaunchAudio

:GetData
@set /p CALLSIGN="Enter Callsign: "
@set /p CONTEST="Enter Contest: "
@set /p RIG="Enter Rig: "

:LaunchAudio
@Echo X > .\AudioLog.LCK
@Echo "*** Starting Audio Recording Support"
@Start /MIN LoadFFMPEG %CALLSIGN% %CONTEST% %RIG%
GoTo LoadModules


:WinTest
@Echo "****************************************************"
@Echo "*         Win-Test N1MM Contest Configuration      *"
@Echo "****************************************************"
@Call :CWSKIMMERA
@Call :WinTelnetX
@Call :DXATLAS
@Call :WTLogger
@GoTo KillLogger



:LoadModules
@Echo "****************************************************"
@Echo "*           N1MM Contest Configuration             *"
@Echo "****************************************************"
@Call :PYSPLIT
@Call :CWSKIMMERA
@Call :LoadPROXY
@Call :CWSKIMMERB
@Call :DXATLAS
@Call :WinTelnetX
@Call :Logger
:KillLogger

@Cd %myPATH%
@Call :KillTaskLogger
@Erase AudioLog.LCK > Nul
@GoTo End


@Rem -------------------------------------------------------------
:WTLogger
@C:
@Cd %WTPATH%
@wt.exe
@Exit /B 0


@Rem -------------------------------------------------------------
:AA3Logger

@C:
@Cd %AA3PATH%
@AALog.exe
@Exit /B 0


@Rem -------------------------------------------------------------
:PileUpRunner
@Cd "C:\Program Files (x86)\Afreet\PileupRunner"
@PileupRunner.exe
@Exit /B 0

@Rem -------------------------------------------------------------
:MR
@Cd "C:\Program Files (x86)\Afreet\MorseRunner"
@MorseRunner.exe
@Exit /B 0


@Rem -------------------------------------------------------------
:WSJTXLOAD

@C:
@Cd %WSJTXPATH%
@C:\WSJT\wsjtx\bin\wsjtx.exe
@Exit /B 0

@Rem -------------------------------------------------------------
:Logger
@C:
@Cd %N1MMWORK%
@..\N1MMLogger.net
@Exit /B 0

@Rem -------------------------------------------------------------
:BANDMASTER
@Echo "Loading Band Master"
@C:
@CD %BMPATH%
@Start /MIN BandMaster.exe
@Timeout /t 2
@Exit /B 0

@Rem -------------------------------------------------------------
:PYSPLIT
@Echo Loading Py-Split (Splitter)
@Cd %PYSPLIT%
@H:
@Start PySplit.cmd
@Timeout /t 5
@Exit /B 0

@Rem -------------------------------------------------------------
:CWSKIMMERA
@Echo Loading CW Filters (CW-Skimmer Window)
@Set myPATH="E:\Users\Public\LU7HZ\Personal\Contest"
@C:
@cd "C:\Program Files (x86)\Afreet\CwSkimmer"
@Start CwSkimmer.exe ini=%myPATH%\CwSkimmerA.ini
@Timeout /t 2
@Exit /B 0

@Rem -------------------------------------------------------------
:CWSKIMMERB
@Echo Loading CW Filters (CW-Skimmer Window)
@Set myPATH="E:\Users\Public\LU7HZ\Personal\Contest"
@C:
@cd "C:\Program Files (x86)\Afreet\CwSkimmer"
@Start CwSkimmer.exe ini=%myPATH%\CwSkimmerB.ini
@Timeout /t 2
@Exit /B 0

@Rem -------------------------------------------------------------
:CWSKIMMER_50MHz
@Echo Loading CW Filters (CW-Skimmer Window)
@Set myPATH="E:\Users\Public\LU7HZ\Personal\Contest"
@C:
@cd "C:\Program Files (x86)\Afreet\CwSkimmer"
@Start CwSkimmer.exe ini=%myPATH%\CwSkimmer_50MHz.ini
@Timeout /t 2
@Exit /B 0

@Rem -------------------------------------------------------------
:DXATLAS
@Echo Loading DXAtlas
@C:
@CD %DXATLASPATH%
@Start /MIN DxAtlas.exe
@Timeout /t 2
@Exit /B 0

@Rem --------------------DX Proxy-------------------------------
:LoadPROXY
@Echo Loading DX-PROXY
@H:
@cd %DXPROXY%
@Start /MIN cmd.exe /C dx_proxy.cmd
@Timeout /t 3
@Exit /B 0


@Rem --------------------WinTelNetX-------------------------------
:WinTelnetX

@Echo Loading WinTelnetX
@E:
@cd "E:\Users\Public\LU7HZ\Personal\Contest\WinTelnetX"
@Start /MIN WinTelnetX.exe  .\ini\\LU7HZ_RBN_plus_LU9DA_to_N1MM.ini -start
@Timeout /t 2
@Exit /B 0


@Rem --------------------------------------------------------------
@Rem TaskList
:KillTaskLogger
@Echo "****************************************************"
@Echo "*                Clean up tasks                    *"
@Echo "****************************************************"
@TaskKill /IM "CwSkimmer.exe" /F
@TaskKill /IM "OmniRig.exe" /F
@TaskKill /IM "wintelnetx.exe" /F
@TaskKill /IM "DxAtlas.exe" /F
@TaskKill /IM "N1MMLogger.net.exe" /F
@TaskKill /IM "AALog.exe" /F
@Erase %myPATH%\AudioLog.LCK
@TaskKill /IM "ffmpeg.exe" /F
@TaskKill /IM "CWTYPE.EXE" /F
@TaskKill /IM "BandMaster.exe" /F
@TaskKill /IM "python3.13.exe" /F


@Exit /B 0

:End
@Echo "****************************************************"
@Echo "*              Script Terminated                   *"
@Echo "****************************************************"
@Cd %myPATH%
@Echo .
