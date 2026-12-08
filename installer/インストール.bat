@echo off
rem ND287 install - double-click this file on each PC.
rem The app exe installs itself (no PowerShell: company security software blocks it).
rem On the shared server each version is in app_<version>\ (version.txt says which one).
rem A copy on a USB stick has app\ instead.
set "EXE=%~dp0app\nd287_bunkatsu.exe"
set "V="
if exist "%~dp0version.txt" for /f "usebackq tokens=1" %%v in ("%~dp0version.txt") do if not defined V set "V=%%v"
if defined V if exist "%~dp0app_%V%\nd287_bunkatsu.exe" set "EXE=%~dp0app_%V%\nd287_bunkatsu.exe"
if not exist "%EXE%" (
    echo nd287_bunkatsu.exe not found. Copy the whole folder and try again.
    pause
    exit /b 1
)
start "" /wait "%EXE%" --install %*
if errorlevel 1 (
    echo Install failed. See the message window and install.log.
    pause
    exit /b 1
)
