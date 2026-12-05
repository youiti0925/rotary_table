@echo off
rem Run the installer of the distribution set and write the exit code to Documents (for checking from Claude).
set OUT=%USERPROFILE%\Documents\nd287_install_result.txt
for /d %%D in ("%~dp0..\*") do if exist "%%D\ND287*" for /d %%E in ("%%D\ND287*") do if exist "%%E\app\nd287_bunkatsu.exe" set APPDIR=%%E\app
echo start %date% %time% > "%OUT%"
"%APPDIR%\nd287_bunkatsu.exe" --install >> "%OUT%" 2>&1
echo exit %errorlevel% >> "%OUT%"
