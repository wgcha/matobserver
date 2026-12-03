@echo off
rem matobserver G3 collect (docs/lsdyna-checklist.md section 2, step 3).
rem For a git clone on the LS-DYNA PC. Runs scripts\g3_collect.py with the clone's .venv and writes one masked
rem JSON report to data\g3\g3_report_<UTC>.json. Arguments are passed through, e.g. --skip-dense, --only bending,
rem --timeout 600, --label no-license, --mask WORD, --log-excerpts.
rem (1.8) G3-18 friction grid: --elastic-friction (42 short elastic runs; --only elastic_friction runs only that).
rem (1.8) G3-17 joint gate: --joint-result FILE (repeatable; result JSON of the noise-free virtual test jobs,
rem default run and engine.elastic_direct.joint on run per configuration), --joint-noisy FILE (record only).
rem Only numbers, booleans and fixed words are taken from those files; keep them outside data\g3\work.
rem ASCII only: the console code page may be cp949. activate.bat is not used.
rem No path is echoed inside a ( ) block: a folder name with ( ) would break the block.
rem Exit codes: 0 report written (also when LS-DYNA is not configured), 1 unexpected error (only the
rem exception kind and the stage are shown; a half-written output file is deleted), 2 bad arguments or config,
rem 3 the pre-write check stopped the report (nothing written; the screen lists fields and kinds,
rem never values), 32 .venv missing.
setlocal EnableExtensions
set "MO_RC=0"
pushd "%~dp0..\.." || (
  echo FAILED: repository folder not found. Run this file from scripts\windows of a git clone.
  set "MO_RC=32"
  goto :finish
)
if not exist ".venv\Scripts\python.exe" goto :novenv
if not defined MATOBSERVER_CONFIG if exist "config\matobserver.yaml" set "MATOBSERVER_CONFIG=%CD%\config\matobserver.yaml"
".venv\Scripts\python.exe" scripts\g3_collect.py %*
set "MO_RC=%ERRORLEVEL%"
goto :end

:novenv
set "MO_RC=32"
echo FAILED: .venv not found. Run scripts\windows\dev_update.bat first.

:end
popd
:finish
echo.
if "%MO_RC%"=="0" (echo DONE) else (echo FAILED, exit code %MO_RC%)
if not "%MATOBSERVER_NO_PAUSE%"=="1" pause
exit /b %MO_RC%
