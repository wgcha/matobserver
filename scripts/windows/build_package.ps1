<#
.SYNOPSIS
  릴리스 패키지 matobserver_package.zip 생성 (deploy.md §1.9). 릴리스 워크플로·CI(Windows 러너)가 실행한다.

.DESCRIPTION
  본체 wheel + Windows x64 의존성 wheel 번들(Python 버전마다 그 버전 인터프리터로 pip download — 환경 마커가
  Windows·해당 버전으로 평가되게) + 설치·업데이트·롤백 스크립트 + BUILD_INFO.json + SHA256SUMS 를 zip 하나로 묶는다.
  -Verify 면 각 Python 으로 빈 venv 에 --no-index 설치·import 까지 확인한다.

  pwsh -File scripts/windows/build_package.ps1 -Wheel dist/matobserver-X.Y.Z-py3-none-any.whl -OutDir dist [-PythonVersions 3.12] [-Verify]
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Wheel,
    [string]$OutDir = 'dist',
    # 지원 Python = install.ps1 의 PythonMin..PythonMax (둘을 같이 바꾼다, deploy.md §1.9)
    [string[]]$PythonVersions = @('3.11', '3.12', '3.13'),
    # PythonVersions 와 같은 순서의 python.exe 경로. 비우면 `py -X.Y` 로 찾는다
    [string[]]$PythonExes = @(),
    [string]$Tag = '',
    [switch]$Verify
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

function Invoke-Py([string]$Exe, [string[]]$Arguments) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $Exe @Arguments 2>&1 | ForEach-Object { Write-Host $_.ToString() }; $code = $LASTEXITCODE }
    finally { $ErrorActionPreference = $old }
    return $code
}

function Get-PyOutput([string]$Exe, [string[]]$Arguments) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { $out = (& $Exe @Arguments 2>$null | Out-String).Trim(); $code = $LASTEXITCODE }
    finally { $ErrorActionPreference = $old }
    if ($code -ne 0) { return $null }
    return $out
}

function Resolve-Python([string]$Version, [int]$Index) {
    if ($PythonExes.Count -gt $Index -and $PythonExes[$Index]) { $exe = $PythonExes[$Index] }
    else {
        $exe = Get-PyOutput 'py' @("-$Version", '-c', 'import sys;print(sys.executable)')
        if (-not $exe) { throw "Python $Version 을 찾지 못했습니다 (py -$Version). -PythonExes 로 지정하세요." }
    }
    $actual = Get-PyOutput $exe @('-c', "import sys,struct;print('%d.%d-%d' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P')*8))")
    if ($actual -ne "$Version-64") { throw "Python $Version 64비트가 아닙니다: $exe ($actual)" }
    return $exe
}

function ConvertTo-NormalName([string]$Name) { return ([regex]::Replace($Name, '[-_.]+', '-')).ToLowerInvariant() }

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Wheel = (Resolve-Path -LiteralPath $Wheel).Path
$wheelName = [System.IO.Path]::GetFileName($Wheel)
if ($wheelName -notmatch '^matobserver-(\d+\.\d+\.\d+[^-]*)-py3-none-any\.whl$') { throw "본체 wheel 이름이 아닙니다: $wheelName" }
$version = $Matches[1]
if (-not $Tag) { $Tag = 'v' + $version }
$initPy = Get-Content -LiteralPath (Join-Path $repoRoot 'src\matobserver\__init__.py') -Raw
if ($initPy -notmatch 'CONTRACT_SCHEMA_VERSION\s*=\s*"([^"]+)"') { throw 'CONTRACT_SCHEMA_VERSION 을 읽지 못했습니다' }
$contract = $Matches[1]

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$OutDir = (Resolve-Path -LiteralPath $OutDir).Path
$stage = Join-Path $OutDir 'package'
if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
$wheels = Join-Path $stage 'wheels'
New-Item -ItemType Directory -Force -Path $wheels | Out-Null

Write-Host "패키지 $version (contract $contract) -> $stage"
Copy-Item -LiteralPath $Wheel -Destination $stage
foreach ($f in @('install.ps1', 'update.ps1', 'rollback.ps1', 'install.bat', 'update.bat', 'rollback.bat')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $f) -Destination $stage
}

$tags = @()
for ($i = 0; $i -lt $PythonVersions.Count; $i++) {
    $ver = $PythonVersions[$i]
    $py = Resolve-Python $ver $i
    $ptag = 'cp' + $ver.Replace('.', '')
    $dl = Join-Path $OutDir ('dl-' + $ptag)
    if (Test-Path -LiteralPath $dl) { Remove-Item -LiteralPath $dl -Recurse -Force }
    Write-Host "== $ptag 의존성 wheel ($py)"
    $code = Invoke-Py $py @('-m', 'pip', 'download', $Wheel, '--dest', $dl, '--only-binary=:all:', '--platform', 'win_amd64',
                            '--python-version', $ver, '--implementation', 'cp', '--disable-pip-version-check', '--progress-bar', 'off')
    if ($code -ne 0) { throw "pip download 실패 ($ptag, exit $code) — 바이너리 wheel 이 없는 의존성이 있으면 릴리스할 수 없습니다" }
    $files = @(Get-ChildItem -LiteralPath $dl -Filter '*.whl' -File | Where-Object { $_.Name -notlike 'matobserver-*' })
    if ($files.Count -eq 0) { throw "$ptag 의존성 wheel 이 없습니다" }
    $bad = @(Get-ChildItem -LiteralPath $dl -File | Where-Object { $_.Extension -ne '.whl' })
    if ($bad.Count -gt 0) { throw ("wheel 이 아닌 파일: " + ($bad.Name -join ', ')) }
    $lines = @()
    foreach ($f in $files) {
        $parts = $f.Name.Split('-')
        $lines += ((ConvertTo-NormalName $parts[0]) + '==' + $parts[1])
        $dest = Join-Path $wheels $f.Name
        if (-not (Test-Path -LiteralPath $dest)) { Copy-Item -LiteralPath $f.FullName -Destination $dest }
    }
    $lines = @($lines | Sort-Object -Unique)
    $req = "# python $ptag`n" + ($lines -join "`n") + "`n"
    [System.IO.File]::WriteAllText((Join-Path $wheels "requirements-$ptag.txt"), $req, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host ("  {0}: 의존성 {1}개" -f $ptag, $lines.Count)
    Remove-Item -LiteralPath $dl -Recurse -Force
    $tags += $ptag
}

$commit = $env:GITHUB_SHA
if (-not $commit) { $commit = Get-PyOutput 'git' @('-C', $repoRoot, 'rev-parse', 'HEAD') }
$info = [ordered]@{
    package_version         = $version
    contract_schema_version = $contract
    tag                     = $Tag
    python_tags             = $tags
    commit                  = $commit
    built_at                = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
}
[System.IO.File]::WriteAllText((Join-Path $stage 'BUILD_INFO.json'), (($info | ConvertTo-Json) + "`n"), (New-Object System.Text.UTF8Encoding($false)))

# 내부 SHA256SUMS: zip 안 다른 모든 파일 ('/' 구분 상대경로, 이름순)
$sums = New-Object System.Collections.Generic.List[string]
$rels = @(Get-ChildItem -LiteralPath $stage -Recurse -File | ForEach-Object { $_.FullName.Substring($stage.Length + 1).Replace('\', '/') } | Sort-Object)
foreach ($rel in $rels) {
    $h = (Get-FileHash -LiteralPath (Join-Path $stage $rel) -Algorithm SHA256).Hash.ToLowerInvariant()
    $sums.Add("$h  $rel")
}
[System.IO.File]::WriteAllText((Join-Path $stage 'SHA256SUMS'), (($sums -join "`n") + "`n"), (New-Object System.Text.UTF8Encoding($false)))

$zip = Join-Path $OutDir 'matobserver_package.zip'
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($stage, $zip, [System.IO.Compression.CompressionLevel]::Optimal, $false)
$mb = [math]::Round((Get-Item -LiteralPath $zip).Length / 1MB, 1)
Write-Host "zip: $zip ($mb MB, Python $($tags -join ','))"

if ($Verify) {
    for ($i = 0; $i -lt $PythonVersions.Count; $i++) {
        $ver = $PythonVersions[$i]
        $py = Resolve-Python $ver $i
        $ptag = $tags[$i]
        $venv = Join-Path $OutDir ('verify-' + $ptag)
        if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force }
        Write-Host "== 검증 $ptag : 빈 venv 에 --no-index 설치"
        if ((Invoke-Py $py @('-m', 'venv', $venv)) -ne 0) { throw "venv 실패 ($ptag)" }
        $vpy = Join-Path $venv 'Scripts\python.exe'
        if ((Invoke-Py $vpy @('-m', 'pip', 'install', '--disable-pip-version-check', '--no-index', "--find-links=$wheels", '-r', (Join-Path $wheels "requirements-$ptag.txt"))) -ne 0) { throw "의존성 --no-index 설치 실패 ($ptag)" }
        if ((Invoke-Py $vpy @('-m', 'pip', 'install', '--disable-pip-version-check', '--no-index', '--no-deps', (Join-Path $stage $wheelName))) -ne 0) { throw "본체 설치 실패 ($ptag)" }
        if ((Invoke-Py $vpy @('-m', 'pip', 'check')) -ne 0) { throw "pip check 실패 ($ptag)" }
        $out = Get-PyOutput $vpy @('-c', 'import matobserver, gmsh, scipy, numpy, fastapi, lasso; print(matobserver.__version__)')
        if ($out -ne $version) { throw "import 검증 실패 ($ptag): $out" }
        Write-Host "  $ptag OK"
        Remove-Item -LiteralPath $venv -Recurse -Force
    }
}
Write-Host 'PACKAGE OK'
