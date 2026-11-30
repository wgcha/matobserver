<#
.SYNOPSIS
  matobserver 직전 버전으로 되돌리기 (deploy.md §1.12). rollback.bat 더블클릭이 이 스크립트를 실행한다.

.DESCRIPTION
  설치 루트의 install.ps1 -Rollback 을 실행한다: 정지 → 백업 → app ↔ app_prev 교환 → venv 동기화 → DB 맞춤
  (DB 가 더 새 버전이면 업데이트 직전 백업 DB 로 복원) → 재시작 → doctor → 요약. 다시 실행하면 앞 버전으로 돌아간다.
  종료 코드는 install.ps1 과 같다 (deploy.md §1.7).
#>
[CmdletBinding()]
param(
    [string]$InstallRoot = '',
    [switch]$Force
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$here = $PSScriptRoot
if (-not $InstallRoot) {
    if (Test-Path -LiteralPath (Join-Path $here 'install.json')) { $InstallRoot = $here }
    else {
        $base = $env:LOCALAPPDATA
        if (-not $base) { $base = [Environment]::GetFolderPath('LocalApplicationData') }
        $InstallRoot = Join-Path $base 'matobserver'
    }
}
$installer = Join-Path $InstallRoot 'install.ps1'
if (-not (Test-Path -LiteralPath $installer)) { $installer = Join-Path $here 'install.ps1' }
if (-not (Test-Path -LiteralPath $installer)) { Write-Host ('[오류 21] install.ps1 을 찾지 못했습니다: ' + $InstallRoot); exit 21 }
if (-not (Test-Path -LiteralPath (Join-Path $InstallRoot 'app_prev'))) {
    Write-Host ('[오류 21] 되돌릴 직전 버전(app_prev)이 없습니다: ' + $InstallRoot)
    exit 21
}

Write-Host ('matobserver 롤백 — 설치 루트 ' + $InstallRoot)
$psExe = (Get-Process -Id $PID).Path
$childArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $installer, '-Rollback', '-InstallRoot', $InstallRoot, '-NonInteractive')
if ($Force) { $childArgs += '-Force' }
& $psExe @childArgs
$code = $LASTEXITCODE
if ($null -eq $code) { $code = 1 }
Write-Host ('rollback 종료 코드 ' + $code + ' (로그: ' + (Join-Path $InstallRoot 'logs') + ')')
exit $code
