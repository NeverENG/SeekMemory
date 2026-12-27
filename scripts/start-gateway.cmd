@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "entry=%~dp0scripts\start_gateway.py"
if not exist "%entry%" set "entry=%~dp0start_gateway.py"
if not exist "%entry%" goto missing
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYLAUNCHER_ALWAYS_INSTALL="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=0"
set "interpreter=python.exe"
%interpreter% -IBS -X utf8 -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>nul
if not errorlevel 1 goto run
set "interpreter=py.exe -3"
%interpreter% -IBS -X utf8 -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>nul
if not errorlevel 1 goto run
echo SeekMemory Gateway needs Python 3.10 or later on PATH. 1>&2
goto failed
:missing
echo Missing Gateway files. Verify the checksum and extract the entire ZIP. 1>&2
:failed
if "%~1"=="" pause
exit /b 1
:run
if "%~1"=="" goto panel
%interpreter% -IBS -X utf8 "%entry%" %*
exit /b %errorlevel%
:panel
%interpreter% -IBS -X utf8 "%entry%" --panel
set "status=%errorlevel%"
if not "%status%"=="0" pause
exit /b %status%
