@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "PY=py -3.8"
%PY% -c "import sys; sys.exit(sys.version_info < (3,8))" >nul 2>&1
if errorlevel 1 set "PY=python"
%PY% -c "import sys; sys.exit(sys.version_info < (3,8))" >nul 2>&1
if errorlevel 1 goto failed
%PY% -c "import tkinter, serial" >nul 2>&1
if errorlevel 1 goto failed
set "PYW="
for /f "delims=" %%I in ('%PY% -c "import os,sys; print(os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'))"') do set "PYW=%%I"
if not exist "%PYW%" goto failed
start "" "%PYW%" -m studio.launcher
if errorlevel 1 goto failed
popd
exit /b 0
:failed
if /i "%~1"=="/quiet" (
    popd
    exit /b 1
)
echo Unable to start Studio. Install Python 3.8 or newer with Tcl/Tk, then run setup_studio.cmd.
echo Windows 7 requires Python 3.8.
pause
popd
exit /b 1
