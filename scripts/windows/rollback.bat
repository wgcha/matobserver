@echo off
rem matobserver rollback launcher (docs/contracts/deploy.md). ASCII only: the console code page may be cp949.
rem The whole body is one parenthesized block: cmd parses it before running, so it is safe even if
rem this file is replaced while it runs (update copies new launchers into the install folder).
setlocal EnableExtensions EnableDelayedExpansion
(
  "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0rollback.ps1" %*
  set "MO_RC=!ERRORLEVEL!"
  echo.
  if "!MO_RC!"=="0" echo matobserver rollback: DONE
  if not "!MO_RC!"=="0" echo matobserver rollback: FAILED ^(exit code !MO_RC!^) - read the messages above. Logs: %~dp0logs
  if not "%MATOBSERVER_NO_PAUSE%"=="1" pause
  exit /b !MO_RC!
)
