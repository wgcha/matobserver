@echo off
rem matobserver G3 LS-DYNA tests (docs/lsdyna-checklist.md section 2, step 4).
rem Runs "pytest -m lsdyna -v -rA" with the clone's .venv, shows the output, and writes a masked copy for posting:
rem   data\g3\pytest_lsdyna_raw.txt   raw output (contains local paths - do NOT post)
rem   data\g3\pytest_lsdyna.txt       masked copy (post this one)
rem Extra arguments are passed to pytest, e.g. -k s16.
rem ASCII only: the console code page may be cp949. activate.bat is not used.
rem No path is echoed inside a ( ) block: a folder name with ( ) would break the block.
rem The previous masked copy is deleted first, so a failed run never leaves an old file to post by mistake.
rem Exit codes: pytest exit code (0 all passed, 1 failures, 5 nothing ran), 3 masking failed (the masking step
rem exited with 1 unexpected error, 2 bad arguments or 3 residue found), 32 .venv missing.
setlocal EnableExtensions
set "MO_RC=0"
pushd "%~dp0..\.." || (
  echo FAILED: repository folder not found. Run this file from scripts\windows of a git clone.
  set "MO_RC=32"
  goto :finish
)
if not exist ".venv\Scripts\python.exe" goto :novenv
if not defined MATOBSERVER_CONFIG if exist "config\matobserver.yaml" set "MATOBSERVER_CONFIG=%CD%\config\matobserver.yaml"
if not exist "data\g3" mkdir "data\g3"
if exist "data\g3\pytest_lsdyna.txt" del "data\g3\pytest_lsdyna.txt"

echo [1/2] pytest -m lsdyna -v -rA  (output is shown when the run ends; this can take a long time)
".venv\Scripts\python.exe" -m pytest -m lsdyna -v -rA --basetemp "data\g3\pytest_tmp" %* > "data\g3\pytest_lsdyna_raw.txt" 2>&1
set "MO_RC=%ERRORLEVEL%"
type "data\g3\pytest_lsdyna_raw.txt"

echo.
echo [2/2] masking the output for posting
".venv\Scripts\python.exe" scripts\g3_collect.py --mask-file "data\g3\pytest_lsdyna_raw.txt" --out "data\g3\pytest_lsdyna.txt" --overwrite
if errorlevel 1 (
  set "MO_RC=3"
  if exist "data\g3\pytest_lsdyna.txt" del "data\g3\pytest_lsdyna.txt"
  echo FAILED: masking did not succeed. There is no file to post; do NOT post pytest_lsdyna_raw.txt.
)
goto :end

:novenv
set "MO_RC=32"
echo FAILED: .venv not found. Run scripts\windows\dev_update.bat first.

:end
popd
:finish
echo.
if "%MO_RC%"=="0" (echo DONE) else (echo FINISHED with exit code %MO_RC%)
if not "%MATOBSERVER_NO_PAUSE%"=="1" pause
exit /b %MO_RC%
