<#
  install.ps1 패키지 함수 단위 시험 (deploy.md §1.9–§1.11, B-34). 네트워크·Windows 불필요 — pwsh(Linux)·Windows PowerShell 모두.
  pwsh -NoProfile -File scripts/windows/tests/unit_package.ps1   -> 마지막 줄 UNIT PACKAGE OK, 종료 코드 0
#>
param([string]$Installer = '')
Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
if (-not $Installer) { $Installer = Join-Path $PSScriptRoot '..\install.ps1' }
$Installer = (Resolve-Path -LiteralPath $Installer).Path
$tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ('mo-unit-pkg-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $tmpRoot | Out-Null

$env:MATOBSERVER_INSTALL_LIB = '1'
. $Installer -InstallRoot (Join-Path $tmpRoot 'root')
Remove-Item Env:MATOBSERVER_INSTALL_LIB

# 대역: 종료 대신 예외, 네트워크 없음
function Stop-Install([int]$Code, [string]$Message) { throw ("EXIT$Code " + $Message) }
$script:RedirectCalls = 0
$script:Redirect = { throw 'offline' }
function Get-RedirectLocation([string]$Url) { $script:RedirectCalls++; return (& $script:Redirect) }
function Save-ReleaseAsset([string]$RepoName, [string]$TagName, [string]$Name, [string]$OutFile) { throw 'offline' }

$fails = 0
function Check([bool]$Cond, [string]$Msg) {
    if ($Cond) { Write-Host ('ok: ' + $Msg) } else { Write-Host ('FAIL: ' + $Msg); $script:fails++ }
}
function Get-Err([scriptblock]$Block) { try { & $Block | Out-Null; return '' } catch { return $_.Exception.Message } }
function Write-Utf8([string]$Path, [string]$Text) { [System.IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding($false))) }

function New-FakePackage([string]$Dir, [string]$Version) {
    New-Item -ItemType Directory -Force -Path (Join-Path $Dir 'wheels') | Out-Null
    Write-Utf8 (Join-Path $Dir ('matobserver-' + $Version + '-py3-none-any.whl')) 'not a real wheel'
    Write-Utf8 (Join-Path $Dir 'wheels/requirements-cp312.txt') "# python cp312`nnumpy==2.0.0`n"
    Write-Utf8 (Join-Path $Dir 'wheels/numpy-2.0.0-cp312-cp312-win_amd64.whl') 'x'
    Write-Utf8 (Join-Path $Dir 'install.ps1') '# stub'
    Write-Utf8 (Join-Path $Dir 'BUILD_INFO.json') ('{"package_version": "' + $Version + '", "contract_schema_version": "1.5", "tag": "v' + $Version + '", "python_tags": ["cp312"]}')
    $root = (Resolve-Path -LiteralPath $Dir).Path
    $lines = @(Get-ChildItem -LiteralPath $root -Recurse -File | Where-Object { $_.Name -ne 'SHA256SUMS' } | ForEach-Object {
        $rel = $_.FullName.Substring($root.Length + 1).Replace('\', '/')
        (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() + '  ' + $rel } | Sort-Object)
    Write-Utf8 (Join-Path $Dir 'SHA256SUMS') (($lines -join "`n") + "`n")
}
function New-Zip([string]$Dir, [string]$Zip) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    if (Test-Path -LiteralPath $Zip) { Remove-Item -LiteralPath $Zip -Force }
    [System.IO.Compression.ZipFile]::CreateFromDirectory($Dir, $Zip)
}

$Package = ''; $Wheel = ''; $Tag = ''; $Repo = 'wgcha/matobserver'; $Reinstall = $false; $GitHubTokenFile = ''

# ---- Open-Package: 폴더·zip, 무결성 ----------------------------------------------------------------
$p1 = Join-Path $tmpRoot 'pkg1'
New-FakePackage $p1 '9.9.9'
$work = Join-Path $tmpRoot 'work'
$o = Open-Package $p1 $work
Check ($o.Kind -eq 'bundle' -and $o.Version -eq '9.9.9' -and ($o.Tags -join ',') -eq 'cp312' -and $o.Tag -eq 'v9.9.9') 'Open-Package folder'
Check ((Get-DepsHash $o.Dir 'cp312') -eq (Get-FileSha256 (Join-Path $p1 'wheels/requirements-cp312.txt'))) 'deps hash = sha256(requirements-cp312.txt)'
Check ($null -eq (Get-DepsHash $o.Dir 'cp311')) 'deps hash null for a python tag not in bundle'
$zip1 = Join-Path $tmpRoot 'matobserver_package.zip'
New-Zip $p1 $zip1
$o = Open-Package $zip1 $work
Check ($o.Kind -eq 'bundle' -and (Test-Path -LiteralPath (Join-Path $o.Dir 'BUILD_INFO.json'))) 'Open-Package zip (extracted, verified)'

$p2 = Join-Path $tmpRoot 'pkg2'
New-FakePackage $p2 '9.9.9'
Write-Utf8 (Join-Path $p2 'install.ps1') '# tampered'
Check ((Get-Err { Open-Package $p2 $work }) -match '^EXIT13') 'tampered file -> exit 13'
$p3 = Join-Path $tmpRoot 'pkg3'
New-FakePackage $p3 '9.9.9'
Write-Utf8 (Join-Path $p3 'extra.txt') 'x'
Check ((Get-Err { Open-Package $p3 $work }) -match '^EXIT13') 'unlisted file -> exit 13'
$p4 = Join-Path $tmpRoot 'pkg4'
New-FakePackage $p4 '9.9.9'
Remove-Item -LiteralPath (Join-Path $p4 'wheels/numpy-2.0.0-cp312-cp312-win_amd64.whl')
Check ((Get-Err { Open-Package $p4 $work }) -match '^EXIT13') 'missing file -> exit 13'
Check ((Get-Err { Open-Package (Join-Path $tmpRoot 'nope.zip') $work }) -match '^EXIT13') 'missing package -> exit 13'
$sumsBs = Join-Path $tmpRoot 'sums-bs'
Write-Utf8 $sumsBs ((('a' * 64) + ' *wheels\x.whl') + "`n")
Check ((Read-SumsFile $sumsBs).ContainsKey('wheels/x.whl')) 'SHA256SUMS backslash and binary-mode (*) paths'

# ---- Resolve-UpdatePackage 우선순위 (deploy.md §1.11 2단계) -----------------------------------------
$o = Resolve-UpdatePackage -ScriptDir $p1 -Workdir $work -InstalledVersion '1.0.0'
Check ($o.Kind -eq 'bundle' -and $script:RedirectCalls -eq 0) 'script folder is a package -> used without network'

$sd = Join-Path $tmpRoot 'root-launcher'
New-Item -ItemType Directory -Force -Path $sd | Out-Null
$script:Redirect = { 'https://github.com/wgcha/matobserver/releases/tag/v1.0.0' }
$o = Resolve-UpdatePackage -ScriptDir $sd -Workdir $work -InstalledVersion '1.0.0'
Check ($o.Kind -eq 'uptodate') 'latest tag == installed -> uptodate (no download)'
$Reinstall = $true
$e = Get-Err { Resolve-UpdatePackage -ScriptDir $sd -Workdir $work -InstalledVersion '1.0.0' }
Check ($e -match '^EXIT13') '-Reinstall with download failure and no local zip -> exit 13 with guide'
$Reinstall = $false

$script:Redirect = { throw 'unreachable' }
Copy-Item -LiteralPath $zip1 -Destination (Join-Path $sd 'matobserver_package.zip')
$o = Resolve-UpdatePackage -ScriptDir $sd -Workdir $work -InstalledVersion '1.0.0'
Check ($o.Kind -eq 'bundle' -and $o.Version -eq '9.9.9') 'download fails -> zip next to update.bat'

$before = $script:RedirectCalls
$o = Resolve-UpdatePackage -ScriptDir $sd -Workdir $work -InstalledVersion '1.0.0' -Offline
Check ($o.Kind -eq 'bundle' -and $script:RedirectCalls -eq $before) '-Offline -> no network, local zip'

Remove-Item -LiteralPath (Join-Path $sd 'matobserver_package.zip')
Check ((Get-Err { Resolve-UpdatePackage -ScriptDir $sd -Workdir $work -InstalledVersion '1.0.0' }) -match '^EXIT13') 'nothing found -> exit 13'

$Package = $zip1
$o = Resolve-UpdatePackage -ScriptDir $sd -Workdir $work -InstalledVersion '1.0.0'
Check ($o.Kind -eq 'bundle') '-Package wins'
$Package = ''

# ---- Resolve-Package (install.ps1 -Update 직접 실행) ------------------------------------------------
$script:Redirect = { 'https://github.com/wgcha/matobserver/releases/tag/v2.0.0' }
$script:InstallerDir = $sd
$o = Resolve-Package -Workdir $work -InstalledVersion '2.0.0'
Check ($o.Kind -eq 'uptodate') 'Resolve-Package: latest == installed -> uptodate'
Check ((Get-Err { Resolve-Package -Workdir $work -InstalledVersion '1.0.0' }) -match '^EXIT13') 'Resolve-Package: download failure -> exit 13'
$script:InstallerDir = $p1
$o = Resolve-Package -Workdir $work
Check ($o.Kind -eq 'bundle') 'Resolve-Package: installer folder is a package'

# ---- venv 메타 ---------------------------------------------------------------------------------------
New-Item -ItemType Directory -Force -Path $script:Venv | Out-Null
Write-Utf8 (Join-Path $script:Venv 'pyvenv.cfg') "home = C:\Python312`ninclude-system-site-packages = false`nversion = 3.12.7`n"
$b = Get-VenvBasePython
Check ($b.Tag -eq 'cp312') 'pyvenv.cfg version -> cp312'
Write-Utf8 (Join-Path $script:Venv 'deps.sha256') ("ABC`r`n")
Check ((Get-VenvDepsHash) -eq 'abc') 'deps.sha256 read (trim, lower)'

Remove-Item -LiteralPath $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
if ($fails -gt 0) { Write-Host ("UNIT PACKAGE FAILED ($fails)"); exit 1 }
Write-Host 'UNIT PACKAGE OK'
exit 0
