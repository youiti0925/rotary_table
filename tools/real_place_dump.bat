@echo off
rem Dump the real %LOCALAPPDATA%\ND287* folder (not visible from Claude's shell) to Documents. Read only.
set OUT=%USERPROFILE%\Documents\nd287_real_place.txt
for /d %%D in ("%LOCALAPPDATA%\ND287*") do (
  dir "%%D" > "%OUT%" 2>&1
  echo ===== install.log >> "%OUT%"
  type "%%D\install.log" >> "%OUT%" 2>&1
  echo ===== registry >> "%OUT%"
  for %%F in ("%%D\*") do rem
  for /d %%M in ("%%D\*") do if exist "%%M\FOCAS*.csv" type "%%M\FOCAS*.csv" >> "%OUT%" 2>&1
  echo ===== settings >> "%OUT%"
  findstr /c:"param_basic_dir" /c:"basic_from_machine_dir" /c:"controller_master_csv" "%%D\settings.json" >> "%OUT%" 2>&1
)
