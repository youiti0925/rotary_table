@echo off
rem ND287 install - double-click this file on each PC.
rem The app exe installs itself (no PowerShell: company security software blocks it).
rem On the shared server each version is in app_<version>\ (version.txt says which one).
rem A copy on a USB stick has app\ instead.
rem Opened from a shared folder, cmd prints a harmless "UNC" warning first; cls removes it.
rem Saved as Shift_JIS (CP932) on purpose: with chcp 65001 and a UTF-8 file, cmd broke Japanese lines (seen 2026-12-25 on the work PC). No jumps or labels.
cls
echo ==================================================
echo   ND287 分割測定アプリ  インストール
echo ==================================================
echo.
set "EXE=%~dp0app\nd287_bunkatsu.exe"
set "V="
if exist "%~dp0version.txt" for /f "usebackq tokens=1" %%v in ("%~dp0version.txt") do if not defined V set "V=%%v"
if defined V if exist "%~dp0app_%V%\nd287_bunkatsu.exe" set "EXE=%~dp0app_%V%\nd287_bunkatsu.exe"
set "DEST=%LOCALAPPDATA%\ND287分割測定"
if not exist "%EXE%" (
    echo   止まりました。
    echo   理由: アプリの本体を入れたファイルが見つかりません。
    echo   配布セットのフォルダをまるごとコピーして、もう一度押してください。
    echo.
    pause
    exit /b 1
)
if exist "%DEST%\install_last.txt" del "%DEST%\install_last.txt" >nul 2>&1
echo アプリを入れています。この窓は閉じないで、そのまま待ってください。
echo 開始した時刻: %time:~0,8%
echo.
echo   やっている事（順番）
echo     1. 共有サーバーからアプリの本体を読み込む。ここが一番長く、1～3分かかることがあります
echo     2. このPCの設定・測定データ・マスタを守ったまま、アプリのファイルを写す
echo     3. 写したファイルが正しいか確かめる
echo     4. デスクトップとスタートメニューに「ND287分割測定」のアイコンを作る
echo.
echo   途中で窓に何も出なくても、止まっていません。終わると、ここに「終わりました」と出ます。
echo.
start "" /wait "%EXE%" --install --quiet %*
if errorlevel 1 (
    echo ==================================================
    echo   止まりました。まだ入っていません。前のアプリはそのままです。
    echo ==================================================
    echo.
    if exist "%DEST%\install_last.txt" type "%DEST%\install_last.txt"
    echo.
    echo 詳しい記録: %DEST%\install.log
    echo この窓の写真を撮って、連絡してください。
    echo.
    pause
    exit /b 1
)
echo ==================================================
echo   終わりました。
echo ==================================================
echo.
if exist "%DEST%\install_last.txt" type "%DEST%\install_last.txt"
echo.
set "OPEN="
for %%a in (%*) do if "%%a"=="--start" set "OPEN=1"
if defined OPEN echo アプリを開き直します。
if not defined OPEN echo デスクトップの「ND287分割測定」のアイコンから開いてください。
echo この窓は15秒後に自動で閉じます。
timeout /t 15 >nul
exit /b 0
