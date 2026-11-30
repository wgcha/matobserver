<#
.SYNOPSIS
  matobserver 업데이트 (deploy.md §1.11). update.bat 더블클릭이 이 스크립트를 실행한다.

.DESCRIPTION
  1) 설치 확인  2) 패키지 확보: -Package > 이 폴더가 패키지(zip 을 푼 폴더) > github.com 최신 릴리스(같은 버전이면 「이미 최신」)
     > 받지 못하면 이 폴더의 matobserver_package*.zip > 안내  3) 풀고 내부 SHA256SUMS 검증
  4) 새 패키지의 install.ps1 -Update 실행(서비스 중지 → 백업 → 설치 → app_prev 보관 → db migrate → 재시작 → doctor → 요약,
     실패 시 자동 롤백)  5) 정리.
  종료 코드는 install.ps1 과 같다 (deploy.md §1.7).
#>
[CmdletBinding()]
param(
    [string]$InstallRoot = '',
    [string]$Package = '',
    [string]$Tag = '',
    [string]$Repo = '',
    [switch]$Offline,
    [switch]$Force,
    [switch]$AllowMajor,
    [switch]$Reinstall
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
$lib = Join-Path $here 'install.ps1'
if (-not (Test-Path -LiteralPath $lib)) { Write-Host ('[오류 1] install.ps1 이 없습니다: ' + $lib); exit 1 }

# install.ps1 의 함수만 읽는다(설치는 실행하지 않음). 자식 프로세스가 라이브러리 모드로 뜨지 않게 곧바로 지운다.
$env:MATOBSERVER_INSTALL_LIB = '1'
try {
    . $lib -InstallRoot $InstallRoot -Package $Package -Tag $Tag -Repo $Repo -Force:$Force -AllowMajor:$AllowMajor -Reinstall:$Reinstall
} finally { Remove-Item Env:MATOBSERVER_INSTALL_LIB -ErrorAction SilentlyContinue }

$codeText = @{
    0 = '성공'; 11 = 'Python·wheel 번들 불일치'; 13 = '패키지 다운로드·검증·설치 실패'; 15 = '백업 실패(변경 없음)';
    17 = '완료, doctor FAIL 있음'; 18 = '마이그레이션 실패(자동 롤백 완료)'; 21 = '설치 상태 불일치'; 22 = '버전 규칙 위반';
    23 = '실행 중인 잡 때문에 중단(-Force 로 강제)'; 24 = '업데이트 실패(자동 롤백 완료)'; 25 = '자동 롤백 실패 — 위 안내대로 조치 필요'
}

Write-Host ('matobserver 업데이트 — 설치 루트 ' + $InstallRoot)
$info = Read-InstallJson
if (-not $info) { Stop-Install 21 ('설치 정보(install.json)가 없습니다: ' + $InstallRoot + ' — 먼저 install.bat(또는 install.ps1)으로 설치하세요.') }
$installed = [string](Get-JsonProp $info 'package_version')

$work = Join-Path $InstallRoot 'download'
New-Item -ItemType Directory -Force -Path $work | Out-Null
$pkg = Resolve-UpdatePackage -ScriptDir $here -Workdir $work -InstalledVersion $installed -Offline:$Offline
if ($pkg.Kind -eq 'uptodate') {
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
    Write-Host ('이미 최신입니다 (' + $installed + '). 같은 버전을 다시 설치하려면 update.bat -Reinstall')
    exit 0
}

# 새 패키지의 install.ps1 로 업데이트 (업데이트 로직은 항상 새 버전 것)
$staging = $pkg.Dir
$newInstaller = Join-Path $staging 'install.ps1'
if (-not (Test-Path -LiteralPath $newInstaller)) { Stop-Install 13 ('패키지에 install.ps1 이 없습니다: ' + $staging) }
$psExe = (Get-Process -Id $PID).Path
$childArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $newInstaller, '-Update', '-Package', $staging, '-InstallRoot', $InstallRoot, '-NonInteractive')
if ($Force) { $childArgs += '-Force' }
if ($AllowMajor) { $childArgs += '-AllowMajor' }
if ($Reinstall) { $childArgs += '-Reinstall' }
& $psExe @childArgs
$code = $LASTEXITCODE
if ($null -eq $code) { $code = 1 }

# 정리: 다운로드·압축 해제 폴더(설치 루트 안의 것만)
if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
$meaning = $codeText[[int]$code]
if (-not $meaning) { $meaning = '기타 오류' }
Write-Host ('update 종료 코드 ' + $code + ': ' + $meaning + ' (로그: ' + (Join-Path $InstallRoot 'logs') + ')')
exit $code
