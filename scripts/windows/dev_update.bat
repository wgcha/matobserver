@echo off
rem matobserver developer clone update (docs/contracts/deploy.md section 1.13).
rem For a git clone on a developer PC only. Installed PCs use update.bat in the install folder.
rem ASCII only: the console code page may be cp949. activate.bat is not used.
rem Exit codes: 0 ok, 31 git pull, 32 venv, 33 pip, 34 config missing or doctor FAIL.
setlocal EnableExtensions
if /i not "%~1"=="--from-temp" (
  rem git pull may rewrite this file while it runs, so continue from a temporary copy.
  copy /y "%~f0" "%TEMP%\matobserver_dev_update.bat" >nul 2>&1 && "%TEMP%\matobserver_dev_update.bat" --from-temp "%~dp0..\.."
)
set "MO_REPO=%~dp0..\.."
if /i "%~1"=="--from-temp" set "MO_REPO=%~2"
set "MO_RC=0"
pushd "%MO_REPO%" || (
  echo FAILED: repository folder not found: %MO_REPO%
  set "MO_RC=31"
  goto :finish
)

echo [1/4] git pull --ff-only
git pull --ff-only
if errorlevel 1 (
  set "MO_RC=31"
  echo FAILED: git pull --ff-only. Commit or stash local changes, or fix a diverged branch, then run again.
  goto :end
)

echo [2/4] Python venv: .venv
if not exist ".venv\Scripts\python.exe" call :mkvenv
if not exist ".venv\Scripts\python.exe" (
  set "MO_RC=32"
  echo FAILED: could not create .venv with py -3.12, py -3.13 or py -3.11. Installed Python versions:
  py -0p
  echo Install 64-bit Python 3.12 from https://www.python.org/downloads/windows/ and run again.
  goto :end
)

echo [3/4] pip install -e .[dev]
".venv\Scripts\python.exe" -m pip install -q --upgrade pip
if errorlevel 1 goto :pipfail
".venv\Scripts\python.exe" -m pip install -q -e ".[dev]"
if errorlevel 1 goto :pipfail

echo [4/4] matobserver doctor
set "MATOBSERVER_CONFIG=%CD%\config\matobserver.yaml"
if not exist "%MATOBSERVER_CONFIG%" (
  set "MO_RC=34"
  echo FAILED: config\matobserver.yaml not found. Copy config\matobserver.example.yaml to config\matobserver.yaml and edit it.
  goto :end
)
".venv\Scripts\matobserver.exe" doctor --config "%MATOBSERVER_CONFIG%"
set "MO_DOC=%ERRORLEVEL%"
if %MO_DOC% GEQ 2 (
  set "MO_RC=34"
  echo FAILED: matobserver doctor reported FAIL, exit code %MO_DOC%. See the table above.
)
goto :end

:pipfail
set "MO_RC=33"
echo FAILED: pip install. PyPI access may be blocked on this network - use matobserver_package.zip for an offline install.
echo If a dev server is running from .venv, stop it first: .venv\Scripts\matobserver.exe stop
goto :end

:mkvenv
for %%V in (3.12 3.13 3.11) do (
  if not exist ".venv\Scripts\python.exe" (
    echo   trying py -%%V -m venv .venv
    py -%%V -m venv .venv >nul 2>&1
  )
)
exit /b 0

:end
popd
:finish
echo.
if "%MO_RC%"=="0" (echo DONE) else (echo FAILED, exit code %MO_RC%)
if not "%MATOBSERVER_NO_PAUSE%"=="1" pause
exit /b %MO_RC%
