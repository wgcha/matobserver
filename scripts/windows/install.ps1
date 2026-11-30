<#
.SYNOPSIS
  matobserver Windows 설치 스크립트 (docs/contracts/deploy.md §1).

.DESCRIPTION
  사용자 영역(%LOCALAPPDATA%)에 venv 를 만들고 matobserver 를 설치한 뒤 설정·토큰·폴더·작업 스케줄러를 준비한다.
  관리자 권한은 -AtStartup 또는 보호 경로(InstallRoot)일 때만 필요하다. Python 은 자동 설치하지 않는다.

  powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 [옵션]

  (1.5) 릴리스 패키지 matobserver_package.zip(본체 + 의존성 wheel 번들)이 있으면 의존성을 네트워크 없이(--no-index) 설치한다.
  업데이트·롤백: -Update / -Rollback (update.bat·rollback.bat 이 감싼다, deploy.md §1.4·§1.11·§1.12).

  종료 코드: 0 성공 / 10 PowerShell·OS / 11 Python / 12 venv / 13 다운로드·해시·pip / 14 설정 / 15 폴더·백업 /
             16 작업 스케줄러 / 17 doctor FAIL / 18 업데이트 마이그레이션 실패(롤백) / 19 제거 일부 실패 /
             20 관리자 권한 필요 / 21 설치 상태 불일치 / 22 버전 규칙 위반 / 23 실행 중 잡 /
             24 업데이트 실패(자동 롤백 완료) / 25 자동 복구 실패 / 1 기타
#>
[CmdletBinding()]
param(
    [string]$InstallRoot = '',
    [string]$DataRoot = '',
    [string]$Python = '',
    [string]$Tag = '',
    [string]$Repo = '',
    [string]$GitHubTokenFile = '',
    [string]$Package = '',
    [string]$Wheel = '',
    [string]$WheelDir = '',
    [string]$LsDynaBatchScript = '',
    [int]$Ncpu = 0,
    [string]$MatNexusUrl = '',
    [string]$MatNexusTokenFile = '',
    [int]$Port = 8040,
    [switch]$NonInteractive,
    [switch]$NoSchedule,
    [switch]$AtStartup,
    [switch]$Update,
    [switch]$AllowMajor,
    [switch]$Reinstall,
    [switch]$Rollback,
    [switch]$Uninstall,
    [switch]$PurgeData,
    [switch]$Force
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

# 릴리스 저장소(owner/name). -Repo 로 덮어쓸 수 있다.
$script:DefaultRepo = 'wgcha/matobserver'
# 지원 Python 범위. 상한은 의존 패키지(lasso-python -> h5py 등) 휠이 있는 최신 버전. 환경변수 MATOBSERVER_PYTHON_MAX 로 올릴 수 있다.
$script:PythonMin = '3.11'
$script:PythonMax = '3.13'
if ($env:MATOBSERVER_PYTHON_MAX -match '^\d+\.\d+$') { $script:PythonMax = $env:MATOBSERVER_PYTHON_MAX }
$script:TaskPath = '\matobserver\'
$script:TaskNames = @('matobserver-server', 'matobserver-worker')
$script:TranscriptOn = $false
# (1.5) 릴리스 패키지·설치 폴더 구조 (deploy.md §1.9·§1.10)
$script:InstallerDir = $PSScriptRoot
$script:PackageZipName = 'matobserver_package.zip'
$script:LauncherFiles = @('update.bat', 'update.ps1', 'rollback.bat', 'rollback.ps1', 'install.ps1')
$script:KeepBackups = 5

# ---------------------------------------------------------------------------------------------- 공통 보조
function Write-Step([string]$Message) { Write-Host ("==> " + $Message) }
function Write-Warn([string]$Message) { Write-Host ("[경고] " + $Message) }

function Stop-Install([int]$Code, [string]$Message) {
    if ($Message) {
        if ($Code -eq 0) { Write-Host $Message } else { Write-Host ("[오류 " + $Code + "] " + $Message) }
    }
    if ($script:TranscriptOn) {
        try { Stop-Transcript | Out-Null } catch { }
        $script:TranscriptOn = $false
    }
    exit $Code
}

function Invoke-Native {
    # 네이티브 명령 실행. stderr 출력이 오류로 취급되지 않게 하고 종료 코드와 출력을 돌려준다.
    param([string]$Exe, [string[]]$Arguments = @(), [switch]$Quiet)
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $lines = @(& $Exe @Arguments 2>&1 | ForEach-Object { $_.ToString() })
        $code = $LASTEXITCODE
    } catch {
        $lines = @($_.Exception.Message)
        $code = 1
    } finally {
        $ErrorActionPreference = $old
    }
    if (-not $Quiet) { foreach ($l in $lines) { Write-Host $l } }
    return [pscustomobject]@{ Code = $code; Output = ($lines -join "`n") }
}

function ConvertTo-YamlString([string]$Value) { return "'" + $Value.Replace("'", "''") + "'" }

function Test-Admin {
    try {
        $id = [Security.Principal.WindowsIdentity]::GetCurrent()
        return (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    } catch { return $false }
}

function Test-ProtectedPath([string]$Path) {
    foreach ($v in @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:ProgramData, $env:SystemRoot)) {
        if ($v -and $Path.StartsWith($v, [StringComparison]::OrdinalIgnoreCase)) { return $true }
    }
    return $false
}

function Get-Sha256Hex([string]$Text) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Text))
        return (($bytes | ForEach-Object { $_.ToString('x2') }) -join '')
    } finally { $sha.Dispose() }
}

function New-RandomToken {
    $bytes = New-Object byte[] 32
    $rng = New-Object System.Security.Cryptography.RNGCryptoServiceProvider
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return (($bytes | ForEach-Object { $_.ToString('x2') }) -join '')
}

function Write-TextFile([string]$Path, [string]$Text) {
    $enc = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Text, $enc)
}

function Set-OwnerOnlyAcl([string]$Path, [switch]$Directory) {
    # 현재 사용자만 읽기·쓰기. 상속 제거. 폴더는 하위 항목이 상속하도록 (OI)(CI).
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $grant = $user + ':(F)'
    if ($Directory) { $grant = $user + ':(OI)(CI)(F)' }
    $r = Invoke-Native -Exe 'icacls.exe' -Arguments @($Path, '/inheritance:r', '/grant:r', $grant) -Quiet
    if ($r.Code -ne 0) { throw ("icacls 실패: " + $Path) }
}

function Read-Answer([string]$Prompt, [string]$Default) {
    if ($NonInteractive) { return $Default }
    $suffix = ''
    if ($Default) { $suffix = ' [' + $Default + ']' }
    $a = Read-Host ($Prompt + $suffix)
    if ([string]::IsNullOrWhiteSpace($a)) { return $Default }
    return $a.Trim()
}

function Initialize-Paths {
    $script:Venv = Join-Path $InstallRoot 'venv'
    $script:VenvPython = Join-Path (Join-Path $script:Venv 'Scripts') 'python.exe'
    $script:MoExe = Join-Path (Join-Path $script:Venv 'Scripts') 'matobserver.exe'
    $script:ConfigDir = Join-Path $InstallRoot 'config'
    $script:ConfigFile = Join-Path $script:ConfigDir 'matobserver.yaml'
    $script:SecretsDir = Join-Path $InstallRoot 'secrets'
    $script:LogsDir = Join-Path $InstallRoot 'logs'
    $script:InstallJson = Join-Path $InstallRoot 'install.json'
}

function Read-InstallJson {
    if (-not (Test-Path -LiteralPath $script:InstallJson)) { return $null }
    try { return (Get-Content -LiteralPath $script:InstallJson -Raw -Encoding UTF8 | ConvertFrom-Json) } catch { return $null }
}

# ---------------------------------------------------------------------------------------------- 1. 환경
function Test-Environment {
    Write-Step '환경 확인'
    $v = $PSVersionTable.PSVersion
    if ($v.Major -lt 5 -or ($v.Major -eq 5 -and $v.Minor -lt 1)) {
        Stop-Install 10 ('PowerShell 5.1 이상이 필요합니다 (현재 ' + $v + ').')
    }
    $isWin = $true
    if ($PSVersionTable.ContainsKey('Platform') -and $PSVersionTable.Platform -ne 'Win32NT') { $isWin = $false }
    if (-not $isWin) { Stop-Install 10 'Windows 에서만 실행할 수 있습니다.' }
    if ([Environment]::OSVersion.Version.Major -lt 10) { Stop-Install 10 'Windows 10 이상이 필요합니다.' }
    if (-not [Environment]::Is64BitOperatingSystem) { Stop-Install 10 '64비트 Windows 가 필요합니다.' }
    if (-not $Update -and -not $Uninstall -and -not $Rollback -and $NonInteractive -and -not $LsDynaBatchScript) {
        Stop-Install 14 '-NonInteractive 에는 -LsDynaBatchScript 가 필요합니다.'
    }
    if ($PurgeData -and -not $Uninstall) { Stop-Install 1 '-PurgeData 는 -Uninstall 과 함께만 쓸 수 있습니다.' }
    if (@(@($Update, $Uninstall, $Rollback) | Where-Object { $_ }).Count -gt 1) { Stop-Install 1 '-Update, -Rollback, -Uninstall 은 함께 쓸 수 없습니다.' }
    $needAdmin = $false
    if ($AtStartup -and -not $Uninstall) { $needAdmin = $true }
    if (Test-ProtectedPath $InstallRoot) { $needAdmin = $true }
    if ($needAdmin -and -not (Test-Admin)) {
        Stop-Install 20 '관리자 권한이 필요합니다 (-AtStartup 또는 보호 경로 설치). 관리자 PowerShell 에서 다시 실행하세요.'
    }
}

# ---------------------------------------------------------------------------------------------- 2. Python
function Get-PythonInfo {
    # (실행 파일 + 선행 인자) 후보를 한 번 실행해 {Major, Minor, Bits, Path} 를 얻는다. 실행 실패·형식 불일치는 $null.
    param([string]$Exe, [string[]]$PreArgs = @())
    $probe = "import sys,struct;print('%d.%d %d' % (sys.version_info[0],sys.version_info[1],struct.calcsize('P')*8));print(sys.executable)"
    $r = Invoke-Native -Exe $Exe -Arguments ($PreArgs + @('-c', $probe)) -Quiet
    if ($r.Code -ne 0) { return $null }
    $lines = @($r.Output -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($lines.Count -lt 1 -or $lines[0] -notmatch '^(\d+)\.(\d+) (\d+)$') { return $null }
    $real = $Exe
    if ($lines.Count -ge 2 -and (Test-Path -LiteralPath $lines[1])) { $real = $lines[1] }
    return [pscustomobject]@{ Major = [int]$Matches[1]; Minor = [int]$Matches[2]; Bits = [int]$Matches[3]; Path = $real }
}

function Get-PythonCandidates {
    # 설치된 인터프리터 후보 경로. `py -0p` (Python 런처 목록) + PATH 의 python/python3.
    $paths = New-Object System.Collections.Generic.List[string]
    if (Get-Command 'py' -ErrorAction SilentlyContinue) {
        $r = Invoke-Native -Exe 'py' -Arguments @('-0p') -Quiet
        foreach ($line in ($r.Output -split "`n")) {
            if ($line -match '(?i)([A-Za-z]:\\[^\r\n]*?python[w]?\.exe)\s*$') { $paths.Add($Matches[1].Trim()) }
        }
    }
    foreach ($n in @('python', 'python3')) {
        $cmd = Get-Command $n -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($cmd -and $cmd.Source) { $paths.Add([string]$cmd.Source) }
    }
    return @($paths | Select-Object -Unique)
}

function Find-Python {
    # 지원 범위(PythonMin..PythonMax)에서 가장 높은 64비트 버전을 고른다. 범위 밖(예: 의존 휠이 아직 없는 최신 버전)만 있으면 안내 후 종료(11).
    # (1.5) -AllowedTags(예: cp311,cp312) 가 있으면 패키지 번들에 wheel 이 있는 버전만 후보로 본다.
    param([string[]]$AllowedTags = @())
    Write-Step 'Python 확인'
    $found = New-Object System.Collections.Generic.List[object]
    if ($Python) {
        $info = Get-PythonInfo -Exe $Python
        if ($info) { $found.Add($info) }
    } else {
        foreach ($p in (Get-PythonCandidates)) {
            $info = Get-PythonInfo -Exe $p
            if ($info) { $found.Add($info) }
        }
    }
    $minV = [version]$script:PythonMin
    $maxV = [version]$script:PythonMax
    $ok = @($found | Where-Object { $_.Bits -eq 64 -and ([version]('{0}.{1}' -f $_.Major, $_.Minor)) -ge $minV -and ([version]('{0}.{1}' -f $_.Major, $_.Minor)) -le $maxV })
    if ($AllowedTags.Count -gt 0) { $ok = @($ok | Where-Object { $AllowedTags -contains ('cp{0}{1}' -f $_.Major, $_.Minor) }) }
    if ($ok.Count -gt 0) {
        $best = $ok | Sort-Object -Property @{ Expression = { [version]('{0}.{1}' -f $_.Major, $_.Minor) } } -Descending | Select-Object -First 1
        Write-Host ("Python {0}.{1} 사용: {2}" -f $best.Major, $best.Minor, $best.Path)
        return $best.Path
    }
    $msg = ('지원하는 Python 은 {0} ~ {1} (64비트) 입니다.' -f $script:PythonMin, $script:PythonMax)
    if ($AllowedTags.Count -gt 0) { $msg += ' 이 패키지의 wheel 번들: ' + ($AllowedTags -join ', ') + '.' }
    if ($found.Count -gt 0) {
        $seen = ($found | ForEach-Object { '{0}.{1} ({2}비트)' -f $_.Major, $_.Minor, $_.Bits }) -join ', '
        $msg += ' 발견된 버전: ' + $seen + ' — 범위 밖입니다.'
    }
    $msg += " https://www.python.org/downloads/windows/ 에서 지원 범위의 Python 을 설치하거나 -Python 으로 경로를 지정하세요 (자동 설치하지 않습니다)."
    Stop-Install 11 $msg
}

# ---------------------------------------------------------------------------------------------- 5. 패키지 원본
function Get-GitHubHeaders {
    $h = @{ 'User-Agent' = 'matobserver-install'; 'Accept' = 'application/vnd.github+json' }
    if ($GitHubTokenFile) {
        if (-not (Test-Path -LiteralPath $GitHubTokenFile)) { Stop-Install 13 '-GitHubTokenFile 을 읽을 수 없습니다.' }
        $tok = (Get-Content -LiteralPath $GitHubTokenFile -TotalCount 1 -Encoding UTF8).Trim()
        $h['Authorization'] = 'Bearer ' + $tok   # 값은 로그에 쓰지 않는다
    }
    return $h
}

function Get-VersionFromWheelName([string]$Path) {
    $n = [System.IO.Path]::GetFileName($Path)
    if ($n -match '^matobserver-(\d+\.\d+\.\d+)-') { return $Matches[1] }
    return $null
}

$script:OfflineHint = '네트워크를 쓸 수 없으면 다른 PC 에서 릴리스의 matobserver_package.zip 을 받아 -Package <zip> 로 설치하세요(의존성 포함, 네트워크 불필요). 패키지가 없는 릴리스는 wheel(+SHA256SUMS)을 -Wheel <파일> -WheelDir <폴더> 로.'

function Get-RedirectLocation([string]$Url) {
    # 리다이렉트를 따라가지 않고 Location 헤더만 읽는다 (HEAD, PowerShell 5.1 호환). 없으면 $null.
    $req = [System.Net.HttpWebRequest]::Create($Url)
    $req.Method = 'HEAD'
    $req.AllowAutoRedirect = $false
    $req.UserAgent = 'matobserver-install'
    $req.Timeout = 30000
    $resp = $null
    try {
        try { $resp = $req.GetResponse() }
        catch [System.Net.WebException] {
            if ($_.Exception.Response) { $resp = $_.Exception.Response } else { throw }
        }
        $code = [int]$resp.StatusCode
        if ($code -ge 300 -and $code -lt 400) { return [string]$resp.Headers['Location'] }
        return $null
    } finally { if ($resp) { $resp.Close() } }
}

function Get-TagFromLocation([string]$Location) {
    # https://github.com/{repo}/releases/tag/vX.Y.Z -> vX.Y.Z (사전 릴리스는 latest 가 되지 않는다)
    if ($Location -match '/releases/tag/(v\d+\.\d+\.\d+)/?$') { return $Matches[1] }
    return $null
}

function Resolve-LatestTag([string]$RepoName) {
    # api.github.com 을 쓰지 않고 github.com/{repo}/releases/latest 의 리다이렉트로 최신 정식 태그를 얻는다.
    try { $loc = Get-RedirectLocation "https://github.com/$RepoName/releases/latest" }
    catch { Stop-Install 13 ('최신 릴리스 확인 실패: ' + $_.Exception.Message + ' ' + $script:OfflineHint) }
    $t = Get-TagFromLocation $loc
    if (-not $t) { Stop-Install 13 ('최신 릴리스 태그를 리다이렉트에서 얻지 못했습니다 (Location=' + $loc + '). -Tag vX.Y.Z 를 지정하거나 ' + $script:OfflineHint) }
    return $t
}

function Confirm-WheelHash([string]$WheelPath, [string]$SumsPath) {
    $name = [System.IO.Path]::GetFileName($WheelPath)
    $expected = $null
    foreach ($line in (Get-Content -LiteralPath $SumsPath -Encoding UTF8)) {
        if ($line -match '^([0-9a-fA-F]{64})\s+\*?(.+)$' -and $Matches[2].Trim() -eq $name) { $expected = $Matches[1].ToLowerInvariant() }
    }
    $actual = (Get-FileHash -LiteralPath $WheelPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if (-not $expected -or $expected -ne $actual) { Stop-Install 13 'wheel SHA-256 이 SHA256SUMS 와 일치하지 않습니다. 설치를 중단합니다.' }
}

function Get-PackageDirect {
    # github.com 직접 다운로드 (API 한도 없음): releases/download/{tag}/{asset}
    param([string]$RepoName, [string]$TagName, [string]$Workdir)
    $ver = $TagName.Substring(1)
    $whlName = "matobserver-$ver-py3-none-any.whl"
    $base = "https://github.com/$RepoName/releases/download/$TagName"
    $whlPath = Join-Path $Workdir $whlName
    $sumsPath = Join-Path $Workdir 'SHA256SUMS'
    try {
        Invoke-WebRequest -Uri "$base/$whlName" -OutFile $whlPath -UseBasicParsing -Headers @{ 'User-Agent' = 'matobserver-install' }
        Invoke-WebRequest -Uri "$base/SHA256SUMS" -OutFile $sumsPath -UseBasicParsing -Headers @{ 'User-Agent' = 'matobserver-install' }
    } catch { Stop-Install 13 ('다운로드 실패: ' + $_.Exception.Message + ' ' + $script:OfflineHint) }
    Confirm-WheelHash $whlPath $sumsPath
    Write-Host ("릴리스 {0} 의 {1} 해시 검증 통과" -f $TagName, $whlName)
    return (New-WheelSource $whlPath $ver $TagName)
}

function Get-PackageViaApi {
    # -GitHubTokenFile 지정 시에만 사용 (인증 한도). 조회 실패 시 $null 을 돌려 직접 다운로드로 대체하게 한다.
    param([string]$RepoName, [string]$Workdir)
    $headers = Get-GitHubHeaders
    if ($Tag) { $url = "https://api.github.com/repos/$RepoName/releases/tags/$Tag" }
    else { $url = "https://api.github.com/repos/$RepoName/releases/latest" }   # 사전 릴리스 제외
    try { $rel = Invoke-RestMethod -Uri $url -Headers $headers -UseBasicParsing }
    catch {
        Write-Warn ('GitHub API 조회 실패(' + $_.Exception.Message + '). github.com 직접 다운로드로 대체합니다.')
        return $null
    }
    $tagName = [string]$rel.tag_name
    $zipAsset = @($rel.assets | Where-Object { $_.name -eq $script:PackageZipName } | Select-Object -First 1)
    $whl = @($rel.assets | Where-Object { $_.name -like 'matobserver-*-py3-none-any.whl' } | Select-Object -First 1)
    $sums = @($rel.assets | Where-Object { $_.name -eq 'SHA256SUMS' } | Select-Object -First 1)
    if ($whl.Count -eq 0 -or $sums.Count -eq 0) { Stop-Install 13 ('릴리스 ' + $tagName + ' 에 wheel 또는 SHA256SUMS 자산이 없습니다.') }
    $dl = @{ 'User-Agent' = 'matobserver-install'; 'Accept' = 'application/octet-stream' }
    if ($headers.ContainsKey('Authorization')) { $dl['Authorization'] = $headers['Authorization'] }
    $sumsPath = Join-Path $Workdir 'SHA256SUMS'
    if ($zipAsset.Count -gt 0) {
        # (1.5) 패키지 zip 이 있으면 그것을 받는다
        $zipPath = Join-Path $Workdir $script:PackageZipName
        $old = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'
        try {
            Invoke-WebRequest -Uri ([string]$zipAsset[0].url) -Headers $dl -OutFile $zipPath -UseBasicParsing
            Invoke-WebRequest -Uri ([string]$sums[0].url) -Headers $dl -OutFile $sumsPath -UseBasicParsing
        } catch {
            Write-Warn ('API 자산 다운로드 실패(' + $_.Exception.Message + '). github.com 직접 다운로드로 대체합니다.')
            return $null
        } finally { $ProgressPreference = $old }
        $expected = (Read-SumsFile $sumsPath)[$script:PackageZipName]
        if (-not $expected -or $expected -ne (Get-FileSha256 $zipPath)) { Stop-Install 13 ($script:PackageZipName + ' 의 SHA-256 이 SHA256SUMS 와 일치하지 않습니다. 설치를 중단합니다.') }
        return (Open-Package $zipPath $Workdir)
    }
    $whlPath = Join-Path $Workdir ([string]$whl[0].name)
    try {
        Invoke-WebRequest -Uri ([string]$whl[0].url) -Headers $dl -OutFile $whlPath -UseBasicParsing
        Invoke-WebRequest -Uri ([string]$sums[0].url) -Headers $dl -OutFile $sumsPath -UseBasicParsing
    } catch {
        Write-Warn ('API 자산 다운로드 실패(' + $_.Exception.Message + '). github.com 직접 다운로드로 대체합니다.')
        return $null
    }
    Confirm-WheelHash $whlPath $sumsPath
    Write-Host ("릴리스 {0} 의 {1} 해시 검증 통과" -f $tagName, $whl[0].name)
    return (New-WheelSource $whlPath (Get-VersionFromWheelName $whlPath) $tagName)
}

function New-WheelSource([string]$Path, [string]$Version, [string]$TagName) {
    # 번들 없는 1.4 경로: wheel 하나(의존성은 인덱스 또는 -WheelDir)
    return [pscustomobject]@{ Kind = 'wheel'; Dir = $null; Info = $null; Path = $Path; Version = $Version; Tag = $TagName; Tags = @() }
}

function Get-ReleaseRepo {
    $r = $Repo
    if (-not $r) { $r = $script:DefaultRepo }
    if ($r -like 'OWNER/*') { Stop-Install 13 '릴리스 저장소가 정해지지 않았습니다. -Repo owner/name 을 주거나 -Package/-Wheel 로 로컬 파일을 지정하세요.' }
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    return $r
}

function Resolve-Package {
    # 설치할 원본을 돌려준다 (deploy.md §1.3 4단계). Kind = bundle(패키지 zip/폴더) | wheel(1.4 경로) | uptodate(-InstalledVersion 과 같음).
    # 우선순위 -Package > -Wheel > 스크립트 폴더가 패키지 > -Tag/최신 릴리스의 matobserver_package.zip > (zip 자산 없는 릴리스) wheel.
    # 기본은 api.github.com 을 쓰지 않는다(사내 NAT 공용 IP 의 비인증 한도 초과 회피). -GitHubTokenFile 이 있을 때만 API 를 먼저 시도한다.
    param([string]$Workdir, [string]$InstalledVersion = '')
    if ($Package) { return (Open-Package $Package $Workdir) }
    if ($Wheel) {
        if (-not (Test-Path -LiteralPath $Wheel)) { Stop-Install 13 ('-Wheel 파일이 없습니다: ' + $Wheel) }
        $full = (Resolve-Path -LiteralPath $Wheel).Path
        return (New-WheelSource $full (Get-VersionFromWheelName $full) $null)
    }
    if (Test-PackageDir $script:InstallerDir) { return (Open-Package $script:InstallerDir $Workdir) }
    $repo = Get-ReleaseRepo
    if ($Tag -and $Tag -notmatch '^v\d+\.\d+\.\d+(-rc\.\d+)?$') { Stop-Install 13 ('태그 형식이 올바르지 않습니다: ' + $Tag) }
    if ($GitHubTokenFile) {
        $pkg = Get-PackageViaApi -RepoName $repo -Workdir $Workdir
        if ($pkg) { return $pkg }
    }
    $t = $Tag
    if (-not $t) { $t = Resolve-LatestTag $repo }
    if ($InstalledVersion -and -not $Reinstall -and $t.Substring(1) -eq $InstalledVersion) {
        return [pscustomobject]@{ Kind = 'uptodate'; Dir = $null; Info = $null; Path = $null; Version = $InstalledVersion; Tag = $t; Tags = @() }
    }
    try { $b = Get-ReleaseBundle -RepoName $repo -TagName $t -Workdir $Workdir }
    catch { Stop-Install 13 ('다운로드 실패: ' + $_.Exception.Message + ' ' + $script:OfflineHint) }
    if ($b) { return $b }
    Write-Warn ('릴리스 ' + $t + ' 에 ' + $script:PackageZipName + ' 이 없습니다 — wheel 설치(의존성은 PyPI 또는 -WheelDir)로 진행합니다.')
    return (Get-PackageDirect -RepoName $repo -TagName $t -Workdir $Workdir)
}

# ---------------------------------------------------------------------------------------------- 5b. 릴리스 패키지 (1.5, deploy.md §1.9·§1.10)
function Test-PackageDir([string]$Dir) {
    if (-not $Dir) { return $false }
    return ((Test-Path -LiteralPath (Join-Path $Dir 'BUILD_INFO.json')) -and (Test-Path -LiteralPath (Join-Path $Dir 'SHA256SUMS')))
}

function Get-JsonProp([object]$Obj, [string]$Name) {
    # Set-StrictMode 2 에서 없는 속성 접근은 오류이므로 이 함수로 읽는다
    if ($null -eq $Obj) { return $null }
    $p = $Obj.PSObject.Properties[$Name]
    if ($p) { return $p.Value }
    return $null
}

function ConvertFrom-JsonLoose([string]$Text) {
    # 명령 출력(경고 줄이 섞일 수 있음)에서 첫 '{' ~ 마지막 '}' 을 JSON 으로 읽는다. 실패 시 $null
    if (-not $Text) { return $null }
    $i = $Text.IndexOf('{'); $k = $Text.LastIndexOf('}')
    if ($i -lt 0 -or $k -le $i) { return $null }
    try { return ($Text.Substring($i, $k - $i + 1) | ConvertFrom-Json) } catch { return $null }
}

function Get-FileSha256([string]$Path) { return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() }

function Read-SumsFile([string]$Path) {
    # SHA256SUMS -> @{ 상대경로('/' 구분) = 소문자 hex }
    $map = @{}
    foreach ($line in (Get-Content -LiteralPath $Path -Encoding UTF8)) {
        if ($line -match '^([0-9a-fA-F]{64})\s+\*?(.+)$') { $map[$Matches[2].Trim().Replace('\', '/')] = $Matches[1].ToLowerInvariant() }
    }
    return $map
}

function Test-PackageIntegrity([string]$Dir) {
    # 내부 SHA256SUMS: 적힌 파일이 모두 있고 해시가 맞으며 적히지 않은 파일이 없어야 한다. 문제 목록(빈 배열 = 통과)
    $problems = New-Object System.Collections.Generic.List[string]
    $sums = Read-SumsFile (Join-Path $Dir 'SHA256SUMS')
    if ($sums.Count -eq 0) { $problems.Add('SHA256SUMS 가 비었습니다'); return $problems.ToArray() }
    $root = (Resolve-Path -LiteralPath $Dir).Path.TrimEnd('\', '/')
    $seen = @{}
    foreach ($f in @(Get-ChildItem -LiteralPath $root -Recurse -File)) {
        $rel = $f.FullName.Substring($root.Length + 1).Replace('\', '/')
        if ($rel -eq 'SHA256SUMS') { continue }
        $seen[$rel] = $true
        if (-not $sums.ContainsKey($rel)) { $problems.Add('목록에 없는 파일: ' + $rel); continue }
        if ((Get-FileSha256 $f.FullName) -ne $sums[$rel]) { $problems.Add('해시 불일치: ' + $rel) }
    }
    foreach ($key in @($sums.Keys)) { if (-not $seen.ContainsKey($key)) { $problems.Add('없는 파일: ' + $key) } }
    return $problems.ToArray()
}

function Expand-PackageZip([string]$Zip, [string]$Dest) {
    if (Test-Path -LiteralPath $Dest) { Remove-Item -LiteralPath $Dest -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $Dest | Out-Null
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [System.IO.Compression.ZipFile]::ExtractToDirectory($Zip, $Dest)
    } catch { Stop-Install 13 ('패키지 zip 을 풀지 못했습니다: ' + $Zip + ' (' + $_.Exception.Message + ')') }
    if (Test-PackageDir $Dest) { return $Dest }
    # 손으로 다시 묶어 최상위에 폴더가 하나 더 있는 경우
    $subs = @(Get-ChildItem -LiteralPath $Dest -Directory)
    if ($subs.Count -eq 1 -and (Test-PackageDir $subs[0].FullName)) { return $subs[0].FullName }
    Stop-Install 13 ('패키지 zip 에 BUILD_INFO.json·SHA256SUMS 가 없습니다: ' + $Zip)
}

function Open-Package([string]$Source, [string]$Workdir) {
    # zip 또는 푼 폴더 -> 내부 SHA256SUMS 로 검증한 패키지 정보
    if (-not (Test-Path -LiteralPath $Source)) { Stop-Install 13 ('패키지가 없습니다: ' + $Source) }
    $full = (Resolve-Path -LiteralPath $Source).Path
    if (Test-Path -LiteralPath $full -PathType Leaf) { $dir = Expand-PackageZip $full (Join-Path $Workdir 'package') }
    else { $dir = $full }
    if (-not (Test-PackageDir $dir)) { Stop-Install 13 ('패키지 폴더가 아닙니다(BUILD_INFO.json·SHA256SUMS 없음): ' + $dir) }
    $problems = @(Test-PackageIntegrity $dir)
    if ($problems.Count -gt 0) {
        foreach ($p in ($problems | Select-Object -First 10)) { Write-Host ('  ' + $p) }
        Stop-Install 13 '패키지 내부 SHA256SUMS 검증에 실패했습니다. 패키지를 다시 받으세요.'
    }
    try { $info = Get-Content -LiteralPath (Join-Path $dir 'BUILD_INFO.json') -Raw -Encoding UTF8 | ConvertFrom-Json }
    catch { Stop-Install 13 ('BUILD_INFO.json 을 읽지 못했습니다: ' + $dir) }
    $whl = @(Get-ChildItem -LiteralPath $dir -Filter 'matobserver-*-py3-none-any.whl' -File)
    if ($whl.Count -ne 1) { Stop-Install 13 ('패키지 최상위에 본체 wheel 이 하나여야 합니다: ' + $dir) }
    $ver = [string](Get-JsonProp $info 'package_version')
    if (-not $ver) { $ver = Get-VersionFromWheelName $whl[0].FullName }
    $tags = @(@(Get-JsonProp $info 'python_tags') | Where-Object { $_ } | ForEach-Object { [string]$_ })
    Write-Host ('패키지 {0} 검증 통과 (Python 태그 {1})' -f $ver, ($tags -join ','))
    return [pscustomobject]@{ Kind = 'bundle'; Dir = $dir; Info = $info; Path = $whl[0].FullName; Version = $ver; Tag = [string](Get-JsonProp $info 'tag'); Tags = $tags }
}

function Save-ReleaseAsset([string]$RepoName, [string]$TagName, [string]$Name, [string]$OutFile) {
    # github.com 직접 다운로드. 성공 $true, 자산 없음(404) $false, 그 밖의 실패는 throw
    $url = "https://github.com/$RepoName/releases/download/$TagName/$Name"
    $old = $ProgressPreference
    $ProgressPreference = 'SilentlyContinue'   # Windows PowerShell 5.1 진행 표시줄은 큰 파일 다운로드를 크게 늦춘다
    try {
        Invoke-WebRequest -Uri $url -OutFile $OutFile -UseBasicParsing -Headers @{ 'User-Agent' = 'matobserver-install' }
        return $true
    } catch {
        $status = 0
        try { $status = [int]$_.Exception.Response.StatusCode } catch { }
        if ($status -eq 404) { return $false }
        throw
    } finally { $ProgressPreference = $old }
}

function Get-ReleaseBundle {
    # 릴리스의 matobserver_package.zip + SHA256SUMS 를 받아 zip 해시 검증 후 연다. 릴리스에 zip 이 없으면 $null. 네트워크 실패는 throw
    param([string]$RepoName, [string]$TagName, [string]$Workdir)
    New-Item -ItemType Directory -Force -Path $Workdir | Out-Null
    $zip = Join-Path $Workdir $script:PackageZipName
    $sums = Join-Path $Workdir 'SHA256SUMS'
    Write-Host ('{0} 의 {1} 다운로드 (github.com, 수백 MB)' -f $TagName, $script:PackageZipName)
    if (-not (Save-ReleaseAsset $RepoName $TagName $script:PackageZipName $zip)) { return $null }
    if (-not (Save-ReleaseAsset $RepoName $TagName 'SHA256SUMS' $sums)) { throw ('릴리스 ' + $TagName + ' 에 SHA256SUMS 가 없습니다') }
    $expected = (Read-SumsFile $sums)[$script:PackageZipName]
    if (-not $expected -or $expected -ne (Get-FileSha256 $zip)) { Stop-Install 13 ($script:PackageZipName + ' 의 SHA-256 이 SHA256SUMS 와 일치하지 않습니다. 설치를 중단합니다.') }
    Write-Host 'zip 해시 검증 통과'
    return (Open-Package $zip $Workdir)
}

function Resolve-UpdatePackage {
    # update.ps1 의 패키지 확보 (deploy.md §1.11 2단계). Kind = bundle | uptodate. 아무것도 못 찾으면 안내 후 13.
    param([string]$ScriptDir, [string]$Workdir, [string]$InstalledVersion, [switch]$Offline)
    if ($Package) { return (Open-Package $Package $Workdir) }
    if (Test-PackageDir $ScriptDir) {
        Write-Host ('이 폴더의 패키지를 사용합니다: ' + $ScriptDir)
        return (Open-Package $ScriptDir $Workdir)
    }
    $why = '-Offline'
    if (-not $Offline) {
        try {
            $repo = Get-ReleaseRepo
            $t = $Tag
            if (-not $t) {
                $loc = Get-RedirectLocation "https://github.com/$repo/releases/latest"
                $t = Get-TagFromLocation $loc
                if (-not $t) { throw ('최신 릴리스 태그를 리다이렉트에서 얻지 못했습니다 (Location=' + $loc + ')') }
            }
            Write-Host ('최신 릴리스: ' + $t + ' (설치됨: ' + $InstalledVersion + ')')
            if ($InstalledVersion -and -not $Reinstall -and $t.Substring(1) -eq $InstalledVersion) {
                return [pscustomobject]@{ Kind = 'uptodate'; Dir = $null; Info = $null; Path = $null; Version = $InstalledVersion; Tag = $t; Tags = @() }
            }
            $b = Get-ReleaseBundle -RepoName $repo -TagName $t -Workdir $Workdir
            if ($b) { return $b }
            $why = '릴리스 ' + $t + ' 에 ' + $script:PackageZipName + ' 자산이 없습니다'
        } catch { $why = $_.Exception.Message }
        Write-Warn ('패키지를 받지 못했습니다: ' + $why)
    }
    $local = @(Get-ChildItem -LiteralPath $ScriptDir -Filter 'matobserver_package*.zip' -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending)
    if ($local.Count -gt 0) {
        Write-Host ('같은 폴더의 zip 을 사용합니다: ' + $local[0].FullName + ' (외부 SHA256SUMS 없이 내부 SHA256SUMS 로 검증)')
        return (Open-Package $local[0].FullName $Workdir)
    }
    $repoName = $Repo
    if (-not $repoName) { $repoName = $script:DefaultRepo }
    Write-Host ''
    Write-Host '업데이트 패키지를 찾지 못했습니다. 다음 중 하나로 다시 실행하세요:'
    Write-Host ('  1) 인터넷이 되는 PC 에서 https://github.com/' + $repoName + '/releases/latest 의 ' + $script:PackageZipName + ' 를 받아')
    Write-Host ('     ' + $ScriptDir + ' 에 두고 update.bat 을 다시 더블클릭')
    Write-Host '  2) zip 을 풀고 그 안의 update.bat 을 더블클릭'
    Stop-Install 13 ('패키지 없음 (' + $why + ')')
}

function Get-PythonTag([string]$PythonExe) {
    $r = Invoke-Native -Exe $PythonExe -Arguments @('-c', "import sys;print('cp%d%d' % sys.version_info[:2])") -Quiet
    if ($r.Code -ne 0) { return $null }
    $t = $r.Output.Trim()
    if ($t -notmatch '^cp\d+$') { return $null }
    return $t
}

function Get-BundleRequirements([string]$AppDir, [string]$PyTag) {
    return (Join-Path (Join-Path $AppDir 'wheels') ('requirements-' + $PyTag + '.txt'))
}

function Get-DepsHash([string]$AppDir, [string]$PyTag) {
    # 의존성 해시 = requirements-<태그>.txt 바이트의 SHA-256 (deploy.md §1.10)
    if (-not $AppDir -or -not $PyTag) { return $null }
    $req = Get-BundleRequirements $AppDir $PyTag
    if (-not (Test-Path -LiteralPath $req)) { return $null }
    return (Get-FileSha256 $req)
}

function Get-VenvDepsHash {
    $f = Join-Path $script:Venv 'deps.sha256'
    if (-not (Test-Path -LiteralPath $f)) { return $null }
    return ([string](Get-Content -LiteralPath $f -TotalCount 1)).Trim().ToLowerInvariant()
}

function Get-VenvBasePython {
    # venv\pyvenv.cfg 의 home·version -> {Exe, Tag}. 파일이 없으면 $null
    $cfg = Join-Path $script:Venv 'pyvenv.cfg'
    if (-not (Test-Path -LiteralPath $cfg)) { return $null }
    $homeDir = $null; $tag = $null
    foreach ($line in (Get-Content -LiteralPath $cfg -Encoding UTF8)) {
        if ($line -match '^\s*home\s*=\s*(.+?)\s*$') { $homeDir = $Matches[1] }
        elseif ($line -match '^\s*version(_info)?\s*=\s*(\d+)\.(\d+)') { $tag = 'cp' + $Matches[2] + $Matches[3] }
    }
    $exe = $null
    if ($homeDir) {
        $c = [System.IO.Path]::Combine($homeDir, 'python.exe')
        try { if (Test-Path -LiteralPath $c) { $exe = $c } } catch { }
    }
    return [pscustomobject]@{ Exe = $exe; Tag = $tag }
}

function Install-BundleDeps([string]$AppDir, [string]$PyTag) {
    # 번들에서 의존성 설치(--no-index) 후 venv\deps.sha256 기록. 반환 0 / 11(태그 없음) / 13
    $req = Get-BundleRequirements $AppDir $PyTag
    if (-not (Test-Path -LiteralPath $req)) { return 11 }
    Write-Step ('의존성 설치 (번들, --no-index, ' + $PyTag + ')')
    $wheels = Join-Path $AppDir 'wheels'
    # 옵션 전체를 한 인자로 넘긴다("--find-links=<경로>"): 공백 경로가 두 인자로 갈라지지 않게
    $r = Invoke-Native -Exe $script:VenvPython -Arguments @('-m', 'pip', 'install', '--disable-pip-version-check', '--no-index', ('--find-links=' + $wheels), '-r', $req)
    if ($r.Code -ne 0) { return 13 }
    Write-TextFile (Join-Path $script:Venv 'deps.sha256') ((Get-DepsHash $AppDir $PyTag) + "`r`n")
    return 0
}

function Install-MainWheel([string]$WheelPath) {
    Write-Step ('본체 설치: ' + [System.IO.Path]::GetFileName($WheelPath))
    $r = Invoke-Native -Exe $script:VenvPython -Arguments @('-m', 'pip', 'install', '--disable-pip-version-check', '--no-index', '--no-deps', '--force-reinstall', $WheelPath)
    if ($r.Code -ne 0 -or -not (Test-Path -LiteralPath $script:MoExe)) { return 13 }
    return 0
}

function Get-AppWheel([string]$AppDir) {
    if (-not $AppDir -or -not (Test-Path -LiteralPath $AppDir)) { return $null }
    $w = @(Get-ChildItem -LiteralPath $AppDir -Filter 'matobserver-*-py3-none-any.whl' -File)
    if ($w.Count -eq 0) { return $null }
    return $w[0].FullName
}

function New-VenvFromBundle([string]$PythonExe, [string]$AppDir) {
    # 신규 venv + 번들 설치. 반환 0 / 11 / 12 / 13
    Write-Step 'venv 생성'
    $r = Invoke-Native -Exe $PythonExe -Arguments @('-m', 'venv', $script:Venv)
    if ($r.Code -ne 0 -or -not (Test-Path -LiteralPath $script:VenvPython)) { return 12 }
    $tag = Get-PythonTag $script:VenvPython
    $c = Install-BundleDeps $AppDir $tag
    if ($c -ne 0) { return $c }
    return (Install-MainWheel (Get-AppWheel $AppDir))
}

function Sync-Venv([string]$AppDir, [object]$Ctx) {
    # app 번들 기준으로 venv 를 맞춘다 (deploy.md §1.10). 해시 같으면 본체만 재설치, 다르면 venv -> venv.bak 후 재생성.
    # $Ctx.VenvMode = reused | rebuilt, $Ctx.VenvBackedUp. 반환 0 / 11 / 12 / 13
    $base = Get-VenvBasePython
    $tag = $null
    if ($base) { $tag = $base.Tag }
    if (-not $tag -and (Test-Path -LiteralPath $script:VenvPython)) { $tag = Get-PythonTag $script:VenvPython }
    $want = Get-DepsHash $AppDir $tag
    if (-not $want) {
        Write-Warn ('패키지 번들에 이 venv 의 Python(' + $tag + ')용 wheel 이 없습니다.')
        return 11
    }
    $whl = Get-AppWheel $AppDir
    if ((Test-Path -LiteralPath $script:VenvPython) -and (Get-VenvDepsHash) -eq $want) {
        Write-Host '의존성 해시가 같습니다 — venv 재사용, 본체만 교체'
        $Ctx.VenvMode = 'reused'
        if ($env:MATOBSERVER_UPDATE_FAIL_AT -eq 'venv') { Write-Warn '시험용 고장 주입: venv'; return 13 }
        return (Install-MainWheel $whl)
    }
    Write-Host '의존성 해시가 다릅니다 — venv 재생성'
    $py = $null
    if ($base -and $base.Exe) { $py = $base.Exe }
    if (-not $py) { $py = Find-Python -AllowedTags @($tag) }
    $bak = $script:Venv + '.bak'
    if (Test-Path -LiteralPath $bak) { Remove-Item -LiteralPath $bak -Recurse -Force }
    if (Test-Path -LiteralPath $script:Venv) { Rename-Item -LiteralPath $script:Venv -NewName 'venv.bak'; $Ctx.VenvBackedUp = $true }
    $Ctx.VenvMode = 'rebuilt'
    if ($env:MATOBSERVER_UPDATE_FAIL_AT -eq 'venv') { Write-Warn '시험용 고장 주입: venv'; return 13 }
    return (New-VenvFromBundle $py $AppDir)
}

function Copy-Launchers {
    # 설치 루트의 런처를 app 의 것으로 맞춘다. .bat 은 실행 중 덮여도 안전하게 전체가 한 블록이다(deploy.md §1.11)
    $app = Join-Path $InstallRoot 'app'
    foreach ($n in $script:LauncherFiles) {
        $src = Join-Path $app $n
        if (Test-Path -LiteralPath $src) { Copy-Item -LiteralPath $src -Destination (Join-Path $InstallRoot $n) -Force }
    }
}

# ---------------------------------------------------------------------------------------------- 5c. 업데이트·롤백 보조 (1.5)
function Get-DbPath { return (Join-Path (Join-Path $DataRoot 'db') 'jobstore.sqlite') }

function New-StateBackup([string]$Label) {
    # backups\<시각>-<라벨>\ 에 DB·설정·plugins.d·install.json. 실패 시 $null. 최근 KeepBackups 개만 남긴다
    $root = Join-Path $InstallRoot 'backups'
    $dir = Join-Path $root ((Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + $Label)
    try {
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        $db = Get-DbPath
        foreach ($ext in @('', '-wal', '-shm')) {
            if (Test-Path -LiteralPath ($db + $ext)) { Copy-Item -LiteralPath ($db + $ext) -Destination (Join-Path $dir ('jobstore.sqlite' + $ext)) -Force }
        }
        if (Test-Path -LiteralPath $script:ConfigFile) { Copy-Item -LiteralPath $script:ConfigFile -Destination (Join-Path $dir 'matobserver.yaml') -Force }
        $pd = Join-Path $script:ConfigDir 'plugins.d'
        if (Test-Path -LiteralPath $pd) { Copy-Item -LiteralPath $pd -Destination (Join-Path $dir 'plugins.d') -Recurse -Force }
        if (Test-Path -LiteralPath $script:InstallJson) { Copy-Item -LiteralPath $script:InstallJson -Destination (Join-Path $dir 'install.json') -Force }
    } catch {
        Write-Warn ('백업 실패: ' + $_.Exception.Message)
        return $null
    }
    $all = @(Get-ChildItem -LiteralPath $root -Directory | Sort-Object Name -Descending)
    foreach ($old in @($all | Select-Object -Skip $script:KeepBackups)) { Remove-Item -LiteralPath $old.FullName -Recurse -Force -ErrorAction SilentlyContinue }
    Write-Host ('백업: ' + $dir)
    return $dir
}

function Restore-DbFromBackup([string]$Dir) {
    $db = Get-DbPath
    if (-not (Test-Path -LiteralPath (Join-Path $Dir 'jobstore.sqlite'))) { return $false }
    foreach ($ext in @('', '-wal', '-shm')) {
        if (Test-Path -LiteralPath ($db + $ext)) { Remove-Item -LiteralPath ($db + $ext) -Force }
        $b = Join-Path $Dir ('jobstore.sqlite' + $ext)
        if (Test-Path -LiteralPath $b) { Copy-Item -LiteralPath $b -Destination ($db + $ext) -Force }
    }
    return $true
}

function Restore-StateBackup([string]$Dir) {
    if (-not $Dir -or -not (Test-Path -LiteralPath $Dir)) { throw '백업 폴더가 없습니다' }
    [void](Restore-DbFromBackup $Dir)
    $y = Join-Path $Dir 'matobserver.yaml'
    if (Test-Path -LiteralPath $y) { Copy-Item -LiteralPath $y -Destination $script:ConfigFile -Force }
    $pdb = Join-Path $Dir 'plugins.d'
    $pd = Join-Path $script:ConfigDir 'plugins.d'
    if (Test-Path -LiteralPath $pdb) {
        if (Test-Path -LiteralPath $pd) { Remove-Item -LiteralPath $pd -Recurse -Force }
        Copy-Item -LiteralPath $pdb -Destination $pd -Recurse -Force
    }
    $ij = Join-Path $Dir 'install.json'
    if (Test-Path -LiteralPath $ij) { Copy-Item -LiteralPath $ij -Destination $script:InstallJson -Force }
}

function Get-RunState {
    # status --json -> {Server, Worker, Mode, Health}
    $st = [pscustomobject]@{ Server = $false; Worker = $false; Mode = $null; Health = $null }
    if (-not (Test-Path -LiteralPath $script:MoExe)) { return $st }
    $r = Invoke-Native -Exe $script:MoExe -Arguments @('status', '--json', '--config', $script:ConfigFile) -Quiet
    $j = ConvertFrom-JsonLoose $r.Output
    if (-not $j) { return $st }
    $srv = Get-JsonProp $j 'server'
    $wrk = Get-JsonProp $j 'worker'
    $st.Server = ([string](Get-JsonProp $srv 'state') -eq 'running')
    $st.Worker = ([string](Get-JsonProp $wrk 'state') -eq 'running')
    $st.Mode = [string](Get-JsonProp $srv 'mode')
    if (-not $st.Mode) { $st.Mode = [string](Get-JsonProp $wrk 'mode') }
    $st.Health = [string](Get-JsonProp $srv 'health')
    return $st
}

function Get-DoctorReport {
    # doctor --json -> {Code, Fails(ID 목록), Lines(WARN·FAIL 요약)}
    $rep = [pscustomobject]@{ Code = 3; Fails = @(); Lines = @() }
    if (-not (Test-Path -LiteralPath $script:MoExe)) { $rep.Fails = @('NOEXE'); return $rep }
    $r = Invoke-Native -Exe $script:MoExe -Arguments @('doctor', '--json', '--config', $script:ConfigFile) -Quiet
    $rep.Code = $r.Code
    $j = ConvertFrom-JsonLoose $r.Output
    $fails = @(); $lines = @()
    if ($j) {
        foreach ($c in @(Get-JsonProp $j 'checks')) {
            $s = [string](Get-JsonProp $c 'status')
            $id = [string](Get-JsonProp $c 'id')
            if ($s -eq 'FAIL') { $fails += $id }
            if ($s -eq 'FAIL' -or $s -eq 'WARN') { $lines += ('{0} {1} {2}: {3}' -f $id, $s, (Get-JsonProp $c 'name'), (Get-JsonProp $c 'detail')) }
        }
    } elseif ($r.Code -ge 2) { $fails += 'DOCTOR' }
    $rep.Fails = $fails; $rep.Lines = $lines
    return $rep
}

function Stop-Matobserver([switch]$ForceStop) {
    # 작업 비활성화 + stop. 반환: stop 종료 코드(4 = 실행 중 잡)
    if (-not (Test-Path -LiteralPath $script:MoExe)) { return 0 }
    Set-TasksEnabled $false
    $a = @('stop', '--config', $script:ConfigFile, '--timeout', '30')
    if ($ForceStop) { $a += '--force' }
    $r = Invoke-Native -Exe $script:MoExe -Arguments $a
    return $r.Code
}

function Start-Matobserver([object]$Pre, [bool]$Scheduled) {
    # 사전 상태대로 다시 띄운다: 예약 작업이면 재활성화·시작, process 모드로 돌던 것은 start --mode process
    if ($Scheduled) {
        Set-TasksEnabled $true
        foreach ($n in $script:TaskNames) { try { Start-ScheduledTask -TaskPath $script:TaskPath -TaskName $n } catch { Write-Warn ('작업 시작 실패: ' + $n) } }
        return
    }
    if (-not $Pre -or -not ($Pre.Server -or $Pre.Worker) -or -not (Test-Path -LiteralPath $script:MoExe)) { return }
    $svc = 'all'
    if ($Pre.Server -and -not $Pre.Worker) { $svc = 'server' }
    if ($Pre.Worker -and -not $Pre.Server) { $svc = 'worker' }
    [void](Invoke-Native -Exe $script:MoExe -Arguments @('start', '--mode', 'process', '--service', $svc, '--config', $script:ConfigFile))
}

function Wait-Health([int]$TimeoutSeconds) {
    if ($env:MATOBSERVER_UPDATE_FAIL_AT -eq 'health') { Write-Warn '시험용 고장 주입: health'; return $false }
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if ((Get-RunState).Health -eq 'ok') { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}

$script:Steps = New-Object System.Collections.Generic.List[object]
function Add-Step([string]$Name, [string]$Status, [string]$Detail = '') {
    $script:Steps.Add([pscustomobject]@{ Name = $Name; Status = $Status; Detail = $Detail })
}

function Write-Summary([string]$Title, [string[]]$Extra = @()) {
    Write-Host ''
    Write-Host ('==================== ' + $Title + ' ====================')
    foreach ($s in $script:Steps) { Write-Host ('  {0,-5} {1}  {2}' -f $s.Status, $s.Name, $s.Detail) }
    foreach ($l in $Extra) { if ($l) { Write-Host ('  ' + $l) } }
    Write-Host '========================================================'
}

function Move-Dir([string]$From, [string]$To) { [System.IO.Directory]::Move($From, $To) }

function New-VenvAndInstall([string]$PythonExe, [object]$Pkg) {
    Write-Step 'venv 생성'
    $r = Invoke-Native -Exe $PythonExe -Arguments @('-m', 'venv', $script:Venv)
    if ($r.Code -ne 0 -or -not (Test-Path -LiteralPath $script:VenvPython)) { return 12 }
    $r = Invoke-Native -Exe $script:VenvPython -Arguments @('-m', 'pip', 'install', '--disable-pip-version-check', '--upgrade', 'pip') -Quiet
    if ($r.Code -ne 0) { Write-Warn 'pip 최신화에 실패했습니다 (계속 진행).' }
    Write-Step '패키지 설치'
    $pipArgs = @('-m', 'pip', 'install', '--disable-pip-version-check')
    if ($WheelDir) { $pipArgs += @('--no-index', '--find-links', $WheelDir) }
    $pipArgs += $Pkg.Path
    $r = Invoke-Native -Exe $script:VenvPython -Arguments $pipArgs
    if ($r.Code -ne 0 -or -not (Test-Path -LiteralPath $script:MoExe)) { return 13 }
    return 0
}

function Get-InstalledVersions {
    $r = Invoke-Native -Exe $script:VenvPython -Arguments @('-c', 'import matobserver;print(matobserver.__version__);print(matobserver.CONTRACT_SCHEMA_VERSION)') -Quiet
    $l = @($r.Output -split "`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($r.Code -ne 0 -or $l.Count -lt 2) { return $null }
    return [pscustomobject]@{ Package = $l[0]; Contract = $l[1] }
}

function Copy-PluginRegistry([string]$Destination, [switch]$KeepOld) {
    $src = Join-Path (Join-Path (Join-Path $script:Venv 'share') 'matobserver') 'plugins.d'
    if (-not (Test-Path -LiteralPath $src)) { return $false }
    if ((Test-Path -LiteralPath $Destination) -and $KeepOld) {
        $old = $Destination + '.bak'
        if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Recurse -Force }
        Move-Item -LiteralPath $Destination -Destination $old
    }
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    Copy-Item -Path (Join-Path $src '*.yaml') -Destination $Destination -Force
    return $true
}

# ---------------------------------------------------------------------------------------------- 6. 설정
function New-ConfigAndSecrets {
    Write-Step '설정 생성'
    $script_ = $LsDynaBatchScript
    if (-not $script_) {
        if ($NonInteractive) { Stop-Install 14 '-NonInteractive 에는 -LsDynaBatchScript 가 필요합니다.' }
        $script_ = Read-Answer 'LS-DYNA 사내 배치 스크립트 경로' ''
        if (-not $script_) { Stop-Install 14 'LS-DYNA 배치 스크립트 경로가 필요합니다.' }
    }
    if (-not (Test-Path -LiteralPath $script_)) { Write-Warn ('배치 스크립트가 아직 없습니다: ' + $script_ + ' (doctor 가 FAIL 로 알립니다)') }
    $cpu = $Ncpu
    if ($cpu -le 0) { $cpu = [int](Read-Answer 'LS-DYNA ncpu' '4') }
    $mnUrl = $MatNexusUrl
    if (-not $script:MnUrlGiven) { $mnUrl = Read-Answer 'MatNexus URL (비워도 됨)' '' }
    $mnTok = $MatNexusTokenFile
    if (-not $script:MnTokGiven) { $mnTok = Read-Answer 'MatNexus 토큰 파일 경로 (비워도 됨)' '' }

    try {
        New-Item -ItemType Directory -Force -Path $script:ConfigDir, $script:SecretsDir | Out-Null
        Set-OwnerOnlyAcl $script:SecretsDir -Directory
        $svcTok = New-RandomToken
        $admTok = New-RandomToken
        $svcFile = Join-Path $script:SecretsDir 'service.token'
        $admFile = Join-Path $script:SecretsDir 'admin.token'
        Write-TextFile $svcFile $svcTok
        Write-TextFile $admFile $admTok
        Set-OwnerOnlyAcl $svcFile
        Set-OwnerOnlyAcl $admFile
        $svcSha = Get-Sha256Hex $svcTok
        $admSha = Get-Sha256Hex $admTok
        $svcTok = $null; $admTok = $null

        $y = New-Object System.Collections.Generic.List[string]
        $y.Add('# matobserver 설정 — install.ps1 이 생성. 지정하지 않은 키는 코드 기본값 (docs/contracts/module-boundaries.md §6)')
        $y.Add('paths:')
        $y.Add('  data_dir: ' + (ConvertTo-YamlString $DataRoot))
        $y.Add('  work_dir: ' + (ConvertTo-YamlString (Join-Path $DataRoot 'work')))
        $y.Add('recipes:')
        $y.Add('  store_dir: ' + (ConvertTo-YamlString (Join-Path $DataRoot 'recipes')))
        $y.Add('jobstore:')
        $y.Add('  sqlite_path: ' + (ConvertTo-YamlString (Join-Path (Join-Path $DataRoot 'db') 'jobstore.sqlite')))
        $y.Add('logging:')
        $y.Add('  dir: ' + (ConvertTo-YamlString $script:LogsDir))
        $y.Add('runtime:')
        $y.Add('  pid_dir: ' + (ConvertTo-YamlString (Join-Path $DataRoot 'run')))
        $y.Add('api:')
        $y.Add('  host: 127.0.0.1')
        $y.Add('  port: ' + $Port)
        $y.Add('cli:')
        $y.Add('  server_url: ' + (ConvertTo-YamlString ('http://127.0.0.1:' + $Port)))
        $y.Add('registry:')
        $y.Add('  paths:')
        $y.Add('    - ' + (ConvertTo-YamlString (Join-Path $script:ConfigDir 'plugins.d')))
        $y.Add('solver:')
        $y.Add('  lsdyna:')
        $y.Add('    script: ' + (ConvertTo-YamlString $script_))
        $y.Add('    ncpu: ' + $cpu)
        if ($mnUrl -or $mnTok) {
            $y.Add('matnexus:')
            if ($mnUrl) { $y.Add('  base_url: ' + (ConvertTo-YamlString $mnUrl)) }
            if ($mnTok) { $y.Add('  token: ' + (ConvertTo-YamlString ('file:' + $mnTok))) }
        }
        $y.Add('auth:')
        $y.Add('  service_tokens:')
        $y.Add('    - {name: service, sha256: ' + $svcSha + '}')
        $y.Add('  admin_tokens:')
        $y.Add('    - {name: admin, sha256: ' + $admSha + '}')
        Write-TextFile $script:ConfigFile (($y -join "`r`n") + "`r`n")
    } catch {
        Stop-Install 14 ('설정 생성 실패: ' + $_.Exception.Message)
    }
    if (-not (Copy-PluginRegistry (Join-Path $script:ConfigDir 'plugins.d'))) {
        Stop-Install 14 '패키지에서 플러그인 레지스트리(share\matobserver\plugins.d)를 찾지 못했습니다.'
    }
    [Environment]::SetEnvironmentVariable('MATOBSERVER_CONFIG', $script:ConfigFile, 'User')
    $env:MATOBSERVER_CONFIG = $script:ConfigFile
    Write-Host ('설정: ' + $script:ConfigFile)
    Write-Host ('토큰: ' + $script:SecretsDir + ' (현재 사용자만 읽기)')
}

# ---------------------------------------------------------------------------------------------- 7. 폴더
function New-DataFolders {
    Write-Step '폴더 생성'
    $dirs = @((Join-Path $DataRoot 'work'), (Join-Path $DataRoot 'recipes'), (Join-Path $DataRoot 'db'),
              $script:LogsDir, (Join-Path $DataRoot 'run'))
    foreach ($d in $dirs) {
        try {
            New-Item -ItemType Directory -Force -Path $d | Out-Null
            $probe = Join-Path $d ('.write-test-' + [guid]::NewGuid().ToString('N'))
            [System.IO.File]::WriteAllText($probe, 'x')
            Remove-Item -LiteralPath $probe -Force
        } catch { Stop-Install 15 ('폴더를 만들거나 쓸 수 없습니다: ' + $d + ' (' + $_.Exception.Message + ')') }
    }
    $r = Invoke-Native -Exe $script:MoExe -Arguments @('db', 'migrate', '--config', $script:ConfigFile)
    if ($r.Code -ne 0) { Stop-Install 15 'DB 초기화(matobserver db migrate)에 실패했습니다.' }
}

# ---------------------------------------------------------------------------------------------- 8. 작업 스케줄러
function Register-MatobserverTasks {
    Write-Step '작업 스케줄러 등록'
    try {
        $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        $settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
            -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
            -MultipleInstances IgnoreNew -Hidden
        if ($AtStartup) {
            $trigger = New-ScheduledTaskTrigger -AtStartup
            $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
        } else {
            $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
            $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
        }
        foreach ($pair in @(@('matobserver-server', 'serve'), @('matobserver-worker', 'worker'))) {
            $arg = $pair[1] + ' --config "' + $script:ConfigFile + '" --run-mode scheduler'
            $action = New-ScheduledTaskAction -Execute $script:MoExe -Argument $arg -WorkingDirectory $InstallRoot
            Register-ScheduledTask -TaskName $pair[0] -TaskPath $script:TaskPath -Action $action -Trigger $trigger `
                -Settings $settings -Principal $principal -Force | Out-Null
        }
        foreach ($n in $script:TaskNames) { Start-ScheduledTask -TaskPath $script:TaskPath -TaskName $n }
        Wait-ServerHealthy 30
    } catch {
        Stop-Install 16 ('작업 스케줄러 등록 실패: ' + $_.Exception.Message + ' (-NoSchedule 로 건너뛰고 `matobserver start` 를 쓸 수 있습니다)')
    }
}

function Wait-ServerHealthy([int]$TimeoutSeconds) {
    # 방금 시작한 서버가 응답할 때까지 기다린다 (doctor D10 이 기동 도중을 FAIL 로 보지 않게). 시간이 지나도 계속 진행한다.
    $url = 'http://127.0.0.1:' + $Port + '/v1/health'
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2
            if ($r.StatusCode -eq 200) { return }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    Write-Warn ('서버가 ' + $TimeoutSeconds + '초 안에 응답하지 않았습니다.')
}

function Unregister-MatobserverTasks {
    $failed = $false
    foreach ($n in $script:TaskNames) {
        try {
            $t = Get-ScheduledTask -TaskPath $script:TaskPath -TaskName $n -ErrorAction SilentlyContinue
            if ($t) {
                Stop-ScheduledTask -TaskPath $script:TaskPath -TaskName $n -ErrorAction SilentlyContinue
                Unregister-ScheduledTask -TaskPath $script:TaskPath -TaskName $n -Confirm:$false
            }
        } catch { $failed = $true; Write-Warn ('작업 해제 실패: ' + $n + ' (' + $_.Exception.Message + ')') }
    }
    return (-not $failed)
}

function Set-TasksEnabled([bool]$Enabled) {
    foreach ($n in $script:TaskNames) {
        try {
            $t = Get-ScheduledTask -TaskPath $script:TaskPath -TaskName $n -ErrorAction SilentlyContinue
            if (-not $t) { continue }
            if ($Enabled) { Enable-ScheduledTask -TaskPath $script:TaskPath -TaskName $n | Out-Null }
            else { Disable-ScheduledTask -TaskPath $script:TaskPath -TaskName $n | Out-Null }
        } catch { Write-Warn ('작업 상태 변경 실패: ' + $n) }
    }
}

# ---------------------------------------------------------------------------------------------- 9·10. 점검·기록
function Invoke-Doctor {
    Write-Step '점검 (matobserver doctor)'
    $r = Invoke-Native -Exe $script:MoExe -Arguments @('doctor', '--config', $script:ConfigFile)
    return $r.Code
}

function Write-InstallJson([string]$Tag_, [bool]$Scheduled, [hashtable]$Extra = @{}) {
    $v = Get-InstalledVersions
    $layout = 'venv'
    if (Test-Path -LiteralPath (Join-Path $InstallRoot 'app')) { $layout = 'app' }
    $obj = [ordered]@{
        package_version         = $(if ($v) { $v.Package } else { $null })
        contract_schema_version = $(if ($v) { $v.Contract } else { $null })
        tag                     = $Tag_
        installed_at            = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
        install_root            = $InstallRoot
        data_root               = $DataRoot
        python                  = $script:VenvPython
        scheduled               = $Scheduled
        at_startup              = [bool]$AtStartup
        layout                  = $layout
        python_tag              = (Get-PythonTag $script:VenvPython)
        deps_sha256             = (Get-VenvDepsHash)
        previous_version        = $null
        last_update             = $null
    }
    foreach ($k in @($Extra.Keys)) { $obj[$k] = $Extra[$k] }
    Write-TextFile $script:InstallJson (($obj | ConvertTo-Json -Depth 4) + "`r`n")
}

# ---------------------------------------------------------------------------------------------- 신규 설치
function Invoke-FreshInstall {
    if (Test-Path -LiteralPath $script:InstallJson) {
        Stop-Install 21 ('이미 설치되어 있습니다 (' + $script:InstallJson + '). 갱신은 -Update 를 쓰세요.')
    }
    $py = Find-Python
    New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
    $work = Join-Path $InstallRoot 'download'
    New-Item -ItemType Directory -Force -Path $work | Out-Null
    $pkg = Resolve-Package -Workdir $work
    if ($pkg.Kind -eq 'bundle') {
        if ($pkg.Tags -notcontains (Get-PythonTag $py)) { $py = Find-Python -AllowedTags $pkg.Tags }
        $app = Join-Path $InstallRoot 'app'
        if (Test-Path -LiteralPath $app) { Remove-Item -LiteralPath $app -Recurse -Force }
        Write-Step ('패키지 배치: ' + $app)
        Copy-Item -LiteralPath $pkg.Dir -Destination $app -Recurse
        $code = New-VenvFromBundle $py $app
    } else {
        $code = New-VenvAndInstall $py $pkg
    }
    if ($code -eq 11) { Stop-Install 11 '패키지 번들에 이 Python 용 wheel 이 없습니다.' }
    if ($code -eq 12) { Stop-Install 12 'venv 생성에 실패했습니다.' }
    if ($code -ne 0) { Stop-Install 13 '패키지 설치(pip)에 실패했습니다.' }
    New-ConfigAndSecrets
    New-DataFolders
    $scheduled = $false
    if (-not $NoSchedule) { Register-MatobserverTasks; $scheduled = $true }
    $dc = Invoke-Doctor
    Write-InstallJson $pkg.Tag $scheduled @{}
    if ($pkg.Kind -eq 'bundle') { Copy-Launchers }
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
    if ($dc -ge 2) { Stop-Install 17 'doctor 에 FAIL 이 있습니다. 설치는 유지됩니다 — 위 표를 확인하세요.' }
    Write-Host ''
    Write-Host '설치 완료.'
    Write-Host ('  설정     : ' + $script:ConfigFile)
    Write-Host ('  토큰     : ' + $script:SecretsDir)
    Write-Host ('  시작     : ' + $script:MoExe + ' start --config "' + $script:ConfigFile + '"')
    if ($pkg.Kind -eq 'bundle') {
        Write-Host ('  업데이트 : ' + (Join-Path $InstallRoot 'update.bat') + ' 더블클릭')
        Write-Host ('  되돌리기 : ' + (Join-Path $InstallRoot 'rollback.bat') + ' 더블클릭')
    }
    Stop-Install 0 ''
}

# ---------------------------------------------------------------------------------------------- 업데이트 (1.5, deploy.md §1.4)
function Undo-Update([object]$Ctx) {
    # 8–13단계 실패 시 자동 롤백. 성공 $true
    Write-Step '자동 롤백'
    $ok = $true
    $app = Join-Path $InstallRoot 'app'; $prev = $app + '_prev'; $prevOld = $prev + '.old'
    try { [void](Stop-Matobserver -ForceStop) } catch { Write-Warn ('정지 실패: ' + $_.Exception.Message) }
    try {
        if ($Ctx.NewApp -and (Test-Path -LiteralPath $app)) { Remove-Item -LiteralPath $app -Recurse -Force }
        if ($Ctx.AppMoved) { Move-Dir $prev $app }
        if ($Ctx.PrevOld) { Move-Dir $prevOld $prev }
        Add-Step '롤백:app' 'OK'
    } catch { $ok = $false; Add-Step '롤백:app' 'FAIL' $_.Exception.Message }
    try {
        $bak = $script:Venv + '.bak'
        if ($Ctx.VenvBackedUp -and (Test-Path -LiteralPath $bak)) {
            if (Test-Path -LiteralPath $script:Venv) { Remove-Item -LiteralPath $script:Venv -Recurse -Force }
            Rename-Item -LiteralPath $bak -NewName 'venv'
        } elseif ($Ctx.VenvMode -eq 'reused') {
            $w = Get-AppWheel $app
            if (-not $w -or (Install-MainWheel $w) -ne 0) { throw '이전 본체 wheel 을 다시 설치하지 못했습니다' }
        }
        Add-Step '롤백:venv' 'OK'
    } catch { $ok = $false; Add-Step '롤백:venv' 'FAIL' $_.Exception.Message }
    try { Restore-StateBackup $Ctx.BackupDir; Add-Step '롤백:DB·설정' 'OK' $Ctx.BackupDir }
    catch { $ok = $false; Add-Step '롤백:DB·설정' 'FAIL' $_.Exception.Message }
    try { Start-Matobserver $Ctx.Pre $Ctx.Scheduled; Add-Step '롤백:재시작' 'OK' }
    catch { $ok = $false; Add-Step '롤백:재시작' 'FAIL' $_.Exception.Message }
    return $ok
}

function Stop-UpdateFailed([object]$Ctx, [int]$Code, [string]$Reason) {
    Write-Warn ('업데이트 실패: ' + $Reason)
    $ok = Undo-Update $Ctx
    if ($ok) {
        Write-Summary '업데이트 실패 — 자동 롤백 완료' @(('이전 버전 ' + $Ctx.From + ' 으로 되돌렸습니다. 백업: ' + $Ctx.BackupDir), ('로그: ' + $script:LogsDir))
        Stop-Install $Code ('업데이트 실패, 자동 롤백 완료: ' + $Reason)
    }
    Write-Summary '업데이트 실패 — 자동 롤백도 실패' @(
        ('남은 조치: 1) 이 창의 FAIL 행 확인  2) 백업 ' + $Ctx.BackupDir + ' 의 jobstore.sqlite·matobserver.yaml 을 직접 복원'),
        ('          3) app_prev 가 있으면 rollback.bat, 없으면 이전 패키지 zip 으로 update.bat -Package <zip> -Reinstall'))
    Stop-Install 25 ('자동 롤백 실패: ' + $Reason)
}

function Invoke-UpdateInstall {
    $info = Read-InstallJson
    if (-not $info) { Stop-Install 21 ('설치 정보(install.json)가 없습니다: ' + $InstallRoot + ' — 신규 설치를 먼저 하세요.') }
    if ((Get-JsonProp $info 'data_root') -and -not $script:DataRootGiven) { $script:DataRoot = [string]$info.data_root }
    $fromVer = [string](Get-JsonProp $info 'package_version')
    $work = Join-Path $InstallRoot 'download'
    New-Item -ItemType Directory -Force -Path $work | Out-Null

    # 2·3. 패키지 확보 -> 버전 규칙 (deploy.md §3.3)
    $pkg = Resolve-Package -Workdir $work -InstalledVersion $fromVer
    if ($pkg.Kind -eq 'uptodate' -or ($pkg.Version -and $pkg.Version -eq $fromVer -and -not $Reinstall)) {
        Stop-Install 0 ('이미 최신입니다 (' + $fromVer + '). 같은 버전을 다시 설치하려면 -Reinstall.')
    }
    if ($pkg.Version -and $fromVer) {
        $old = [version]$fromVer; $new = [version]$pkg.Version
        if ($new -lt $old) { Stop-Install 22 ("다운그레이드는 지원하지 않습니다 ({0} -> {1}). 직전 버전으로 되돌리려면 rollback.bat." -f $old, $new) }
        if ($new.Major -gt $old.Major -and -not $AllowMajor) { Stop-Install 22 ("MAJOR 상향({0} -> {1})은 -AllowMajor 가 필요합니다." -f $old, $new) }
    }
    Add-Step '패키지' 'OK' ($fromVer + ' -> ' + $pkg.Version + ' (' + $pkg.Kind + ')')

    # 4. Python 태그
    if ($pkg.Kind -eq 'bundle') {
        $base = Get-VenvBasePython
        $vtag = $null
        if ($base) { $vtag = $base.Tag }
        if ($vtag -and $pkg.Tags -notcontains $vtag) {
            Stop-Install 11 ('설치된 venv 의 Python(' + $vtag + ')용 wheel 이 패키지에 없습니다 (패키지: ' + ($pkg.Tags -join ',') + '). 지원 Python 을 설치한 뒤 제거·재설치하세요.')
        }
    } else { $py = Find-Python }

    # 5. 사전 상태
    $ctx = [pscustomobject]@{ From = $fromVer; To = $pkg.Version; Pre = (Get-RunState); PreFails = @(); Scheduled = [bool](Get-JsonProp $info 'scheduled');
                              BackupDir = $null; AppMoved = $false; PrevOld = $false; NewApp = $false; VenvBackedUp = $false; VenvMode = '' }
    $ctx.PreFails = @((Get-DoctorReport).Fails)
    Add-Step '사전 상태' 'OK' ('server=' + $ctx.Pre.Server + ' worker=' + $ctx.Pre.Worker + ' 사전 FAIL=' + ($ctx.PreFails -join ','))

    # 6. 정지
    Write-Step '정지'
    $sc = Stop-Matobserver -ForceStop:$Force
    if ($sc -eq 4) {
        Set-TasksEnabled $true
        Stop-Install 23 '실행 중인 잡이 있어 업데이트를 중단합니다 (-Force 로 강제 정지 가능).'
    }
    Add-Step '정지' 'OK'

    # 7. 백업
    Write-Step '백업 (DB·설정)'
    $ctx.BackupDir = New-StateBackup $fromVer
    if (-not $ctx.BackupDir) {
        Start-Matobserver $ctx.Pre $ctx.Scheduled
        Stop-Install 15 '백업에 실패해 업데이트를 중단했습니다 (아무것도 바꾸지 않았습니다).'
    }
    Add-Step '백업' 'OK' $ctx.BackupDir

    # 8. 교체 (app -> app_prev, 새 패키지 -> app)
    Write-Step '교체 (app -> app_prev)'
    $app = Join-Path $InstallRoot 'app'; $prev = $app + '_prev'; $prevOld = $prev + '.old'; $newApp = $app + '.new'
    try {
        if ($pkg.Kind -eq 'bundle') {
            if (Test-Path -LiteralPath $newApp) { Remove-Item -LiteralPath $newApp -Recurse -Force }
            Copy-Item -LiteralPath $pkg.Dir -Destination $newApp -Recurse
        }
        if (Test-Path -LiteralPath $prevOld) { Remove-Item -LiteralPath $prevOld -Recurse -Force }
        if (Test-Path -LiteralPath $prev) { Move-Dir $prev $prevOld; $ctx.PrevOld = $true }
        if (Test-Path -LiteralPath $app) { Move-Dir $app $prev; $ctx.AppMoved = $true }
        if ($pkg.Kind -eq 'bundle') { Move-Dir $newApp $app; $ctx.NewApp = $true }
        Add-Step '교체' 'OK' $(if ($ctx.AppMoved) { 'app_prev = ' + $fromVer } else { 'app_prev 없음(이전 레이아웃)' })
    } catch {
        Add-Step '교체' 'FAIL' $_.Exception.Message
        Stop-UpdateFailed $ctx 24 ('app 폴더 교체 실패 — 열린 탐색기 창·명령 창이 설치 폴더 안에 있으면 닫으세요 (' + $_.Exception.Message + ')')
    }

    # 9. venv
    Write-Step 'venv 동기화'
    if ($pkg.Kind -eq 'bundle') {
        $vc = Sync-Venv $app $ctx
    } else {
        # 번들 없는 1.4 경로: venv 재생성 + wheel 설치
        $bak = $script:Venv + '.bak'
        if (Test-Path -LiteralPath $bak) { Remove-Item -LiteralPath $bak -Recurse -Force }
        if (Test-Path -LiteralPath $script:Venv) { Rename-Item -LiteralPath $script:Venv -NewName 'venv.bak'; $ctx.VenvBackedUp = $true }
        $ctx.VenvMode = 'rebuilt'
        if ($env:MATOBSERVER_UPDATE_FAIL_AT -eq 'venv') { $vc = 13 } else { $vc = New-VenvAndInstall $py $pkg }
    }
    if ($vc -ne 0) {
        Add-Step 'venv' 'FAIL' ('코드 ' + $vc)
        Stop-UpdateFailed $ctx 24 ('venv 설치 실패 (코드 ' + $vc + ')')
    }
    Add-Step 'venv' 'OK' $ctx.VenvMode

    # 10. DB 마이그레이션
    Write-Step 'DB 마이그레이션'
    $r = Invoke-Native -Exe $script:MoExe -Arguments @('db', 'migrate', '--no-backup', '--config', $script:ConfigFile)
    if ($env:MATOBSERVER_UPDATE_FAIL_AT -eq 'migrate') { Write-Warn '시험용 고장 주입: migrate'; $r = [pscustomobject]@{ Code = 1; Output = '' } }
    if ($r.Code -ne 0) {
        Add-Step 'db migrate' 'FAIL' ('코드 ' + $r.Code)
        Stop-UpdateFailed $ctx 18 '업데이트 중 마이그레이션이 실패했습니다'
    }
    Add-Step 'db migrate' 'OK'

    # 11. 플러그인 레지스트리
    [void](Copy-PluginRegistry (Join-Path $script:ConfigDir 'plugins.d') -KeepOld)
    Add-Step 'plugins.d' 'OK' '이전 것은 plugins.d.bak'

    # 12. 재시작
    Write-Step '재시작'
    Start-Matobserver $ctx.Pre $ctx.Scheduled
    if ($ctx.Pre.Server -or $env:MATOBSERVER_UPDATE_FAIL_AT -eq 'health') {
        if (-not (Wait-Health 60)) {
            Add-Step '재시작' 'FAIL' '/v1/health 60초 무응답'
            Stop-UpdateFailed $ctx 24 '재시작한 서버가 응답하지 않습니다'
        }
        Add-Step '재시작' 'OK' 'health ok'
    } else { Add-Step '재시작' 'SKIP' '업데이트 전에 실행 중이 아니었음' }

    # 13. doctor (사전 상태에 없던 FAIL 만 업데이트 실패)
    Write-Step '점검 (matobserver doctor)'
    $doc = Get-DoctorReport
    $newFails = @($doc.Fails | Where-Object { $ctx.PreFails -notcontains $_ })
    if ($newFails.Count -gt 0) {
        Add-Step 'doctor' 'FAIL' ('새 FAIL: ' + ($newFails -join ','))
        foreach ($l in $doc.Lines) { Write-Host ('  ' + $l) }
        Stop-UpdateFailed $ctx 24 ('업데이트 후 새 doctor FAIL: ' + ($newFails -join ','))
    }
    $docStatus = 'OK'
    if ($doc.Fails.Count -gt 0) { $docStatus = 'FAIL' } elseif ($doc.Code -eq 1) { $docStatus = 'WARN' }
    Add-Step 'doctor' $docStatus ('종료 코드 ' + $doc.Code)

    # 14. 기록·정리
    $extra = @{
        previous_version = $fromVer
        at_startup       = [bool](Get-JsonProp $info 'at_startup')
        last_update      = [ordered]@{ from = $fromVer; to = $pkg.Version; at = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'); backup_dir = $ctx.BackupDir }
    }
    $tagOut = $pkg.Tag
    if (-not $tagOut) { $tagOut = [string](Get-JsonProp $info 'tag') }
    Write-InstallJson $tagOut $ctx.Scheduled $extra
    if ($pkg.Kind -eq 'bundle') { Copy-Launchers }
    foreach ($p in @(($script:Venv + '.bak'), $prevOld, $work)) {
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force -ErrorAction SilentlyContinue }
    }

    # 15. 요약
    $tail = @(('백업    : ' + $ctx.BackupDir))
    if ($ctx.AppMoved) { $tail += ('되돌리기: ' + (Join-Path $InstallRoot 'rollback.bat') + ' 더블클릭 (-> ' + $fromVer + ')') }
    $tail += @($doc.Lines)
    Write-Summary ('업데이트 완료 ' + $fromVer + ' -> ' + $pkg.Version) $tail
    if ($doc.Fails.Count -gt 0) { Stop-Install 17 'doctor 에 (업데이트 전부터 있던) FAIL 이 있습니다. 업데이트는 적용되었습니다.' }
    Stop-Install 0 '업데이트 완료.'
}

# ---------------------------------------------------------------------------------------------- 롤백 (1.5, deploy.md §1.12)
function Invoke-RollbackInstall {
    $info = Read-InstallJson
    if (-not $info) { Stop-Install 21 ('설치 정보(install.json)가 없습니다: ' + $InstallRoot) }
    if ((Get-JsonProp $info 'data_root') -and -not $script:DataRootGiven) { $script:DataRoot = [string]$info.data_root }
    $app = Join-Path $InstallRoot 'app'; $prev = $app + '_prev'; $tmp = $app + '_swap'
    if (-not (Test-Path -LiteralPath $prev)) { Stop-Install 21 ('직전 버전(app_prev)이 없습니다: ' + $prev) }
    $curVer = [string](Get-JsonProp $info 'package_version')
    $pre = Get-RunState
    $scheduled = [bool](Get-JsonProp $info 'scheduled')

    Write-Step '정지'
    $sc = Stop-Matobserver -ForceStop:$Force
    if ($sc -eq 4) { Set-TasksEnabled $true; Stop-Install 23 '실행 중인 잡이 있어 롤백을 중단합니다 (-Force 로 강제 정지 가능).' }
    Add-Step '정지' 'OK'

    Write-Step '백업 (롤백 직전 상태)'
    $bk = New-StateBackup ('rollback-' + $curVer)
    if (-not $bk) { Start-Matobserver $pre $scheduled; Stop-Install 15 '백업에 실패해 롤백을 중단했습니다 (아무것도 바꾸지 않았습니다).' }
    Add-Step '백업' 'OK' $bk

    $ctx = [pscustomobject]@{ VenvBackedUp = $false; VenvMode = '' }
    $swapped = $false
    $fail = $null
    try {
        Write-Step 'app <-> app_prev 교환'
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
        if (Test-Path -LiteralPath $app) { Move-Dir $app $tmp }
        Move-Dir $prev $app
        if (Test-Path -LiteralPath $tmp) { Move-Dir $tmp $prev }
        $swapped = $true
        Add-Step '교환' 'OK'
        Write-Step 'venv 동기화'
        $vc = Sync-Venv $app $ctx
        if ($vc -ne 0) { throw ('venv 동기화 실패 (코드 ' + $vc + ')') }
        Add-Step 'venv' 'OK' $ctx.VenvMode
    } catch { $fail = $_.Exception.Message; Add-Step '교환·venv' 'FAIL' $fail }

    if (-not $fail) {
        Write-Step 'DB 마이그레이션'
        $r = Invoke-Native -Exe $script:MoExe -Arguments @('db', 'migrate', '--no-backup', '--config', $script:ConfigFile)
        if ($r.Code -eq 2) {
            $lu = Get-JsonProp $info 'last_update'
            $ub = [string](Get-JsonProp $lu 'backup_dir')
            if ($ub -and (Test-Path -LiteralPath $ub) -and (Restore-DbFromBackup $ub)) {
                Write-Warn ('DB 가 되돌린 코드보다 새 버전이라 업데이트 직전 백업 DB 로 복원했습니다: ' + $ub)
                Write-Warn ('업데이트 이후의 잡 기록은 ' + $bk + ' 에만 남아 있습니다.')
                $r = Invoke-Native -Exe $script:MoExe -Arguments @('db', 'migrate', '--no-backup', '--config', $script:ConfigFile)
                Add-Step 'DB 복원' 'OK' $ub
            }
        }
        if ($r.Code -ne 0) {
            Add-Step 'db migrate' 'FAIL' ('코드 ' + $r.Code)
            Write-Summary '롤백 실패 — DB' @(('롤백 직전 백업: ' + $bk))
            Start-Matobserver $pre $scheduled
            Stop-Install 18 'DB 를 되돌린 버전에 맞추지 못했습니다.'
        }
        Add-Step 'db migrate' 'OK'
    } else {
        # 가능한 범위에서 원위치
        Write-Step '원위치'
        try {
            if ($swapped) {
                Move-Dir $app $tmp
                Move-Dir $prev $app
                Move-Dir $tmp $prev
                if ($ctx.VenvBackedUp -and (Test-Path -LiteralPath ($script:Venv + '.bak'))) {
                    if (Test-Path -LiteralPath $script:Venv) { Remove-Item -LiteralPath $script:Venv -Recurse -Force }
                    Rename-Item -LiteralPath ($script:Venv + '.bak') -NewName 'venv'
                } else {
                    $c2 = Sync-Venv $app $ctx
                    if ($c2 -ne 0) { throw ('venv 원복 실패 (코드 ' + $c2 + ')') }
                }
            } elseif (Test-Path -LiteralPath $tmp) {
                if ((Test-Path -LiteralPath $app) -and -not (Test-Path -LiteralPath $prev)) { Move-Dir $app $prev }
                Move-Dir $tmp $app
            }
            Restore-StateBackup $bk
            Start-Matobserver $pre $scheduled
            Add-Step '원위치' 'OK'
        } catch { Add-Step '원위치' 'FAIL' $_.Exception.Message }
        Write-Summary '롤백 실패' @(('롤백 직전 백업: ' + $bk))
        Stop-Install 25 ('롤백 실패: ' + $fail)
    }

    [void](Copy-PluginRegistry (Join-Path $script:ConfigDir 'plugins.d') -KeepOld)
    Add-Step 'plugins.d' 'OK'
    Start-Matobserver $pre $scheduled
    if ($pre.Server) {
        if (Wait-Health 60) { Add-Step '재시작' 'OK' 'health ok' } else { Add-Step '재시작' 'WARN' '/v1/health 60초 무응답' }
    } else { Add-Step '재시작' 'SKIP' '롤백 전에 실행 중이 아니었음' }
    $doc = Get-DoctorReport
    $docStatus = 'OK'
    if ($doc.Fails.Count -gt 0) { $docStatus = 'FAIL' } elseif ($doc.Code -eq 1) { $docStatus = 'WARN' }
    Add-Step 'doctor' $docStatus ('종료 코드 ' + $doc.Code)
    $v = Get-InstalledVersions
    $toVer = $null
    if ($v) { $toVer = $v.Package }
    $extra = @{
        previous_version = $curVer
        at_startup       = [bool](Get-JsonProp $info 'at_startup')
        last_update      = (Get-JsonProp $info 'last_update')
    }
    $tagOut = [string](Get-JsonProp $info 'tag')
    if ($toVer) { $tagOut = 'v' + $toVer }
    Write-InstallJson $tagOut $scheduled $extra
    Write-Summary ('롤백 완료 ' + $curVer + ' -> ' + $toVer) (@(('롤백 직전 백업: ' + $bk), '다시 rollback.bat 을 실행하면 앞 버전으로 돌아갑니다.') + @($doc.Lines))
    if ($doc.Fails.Count -gt 0) { Stop-Install 17 'doctor 에 FAIL 이 있습니다. 롤백은 적용되었습니다.' }
    Stop-Install 0 '롤백 완료.'
}

# ---------------------------------------------------------------------------------------------- 제거
function Invoke-UninstallInstall {
    $info = Read-InstallJson
    if (-not $info) { Stop-Install 21 ('설치 정보(install.json)가 없습니다: ' + $InstallRoot) }
    if ($info.data_root -and -not $script:DataRootGiven) { $script:DataRoot = [string]$info.data_root }
    if ($PurgeData -and -not $Force) {
        if ($NonInteractive) { Stop-Install 1 '-PurgeData 를 -NonInteractive 로 쓰려면 -Force 가 필요합니다.' }
        $a = Read-Host ('데이터와 설정·토큰·로그를 모두 삭제합니다 (' + $InstallRoot + ', ' + $DataRoot + '). 계속하려면 yes 입력')
        if ($a -ne 'yes') { Stop-Install 1 '취소했습니다.' }
    }
    $remaining = New-Object System.Collections.Generic.List[string]
    Write-Step '작업 스케줄러 해제'
    if (-not (Unregister-MatobserverTasks)) { $remaining.Add('작업 스케줄러 작업') }
    Write-Step '프로세스 정지'
    if (Test-Path -LiteralPath $script:MoExe) {
        $r = Invoke-Native -Exe $script:MoExe -Arguments @('stop', '--config', $script:ConfigFile, '--timeout', '15', '--force')
        if ($r.Code -ne 0) { Write-Warn '정지 명령이 0 이 아닌 코드를 돌려줬습니다.' }
    }
    Write-Step 'venv·app·install.json·환경변수 제거'
    $appDir = Join-Path $InstallRoot 'app'
    foreach ($p in @($script:Venv, ($script:Venv + '.bak'), $appDir, ($appDir + '_prev'), ($appDir + '_prev.old'), ($appDir + '.new'), ($appDir + '_swap'))) {
        if (Test-Path -LiteralPath $p) {
            try { Remove-Item -LiteralPath $p -Recurse -Force } catch { $remaining.Add($p) }
        }
    }
    try { Remove-Item -LiteralPath $script:InstallJson -Force } catch { $remaining.Add($script:InstallJson) }
    try { [Environment]::SetEnvironmentVariable('MATOBSERVER_CONFIG', $null, 'User') } catch { $remaining.Add('환경변수 MATOBSERVER_CONFIG') }
    if ($PurgeData) {
        if ($script:TranscriptOn) { try { Stop-Transcript | Out-Null } catch { }; $script:TranscriptOn = $false }
        foreach ($p in @($DataRoot, $InstallRoot)) {
            if (Test-Path -LiteralPath $p) {
                try { Remove-Item -LiteralPath $p -Recurse -Force } catch { $remaining.Add($p) }
            }
        }
    } else {
        Write-Host '데이터·설정·토큰·로그는 보존했습니다:'
        Write-Host ('  ' + $DataRoot)
        Write-Host ('  ' + $script:ConfigDir)
        Write-Host ('  ' + $script:SecretsDir)
        Write-Host ('  ' + $script:LogsDir)
    }
    if ($remaining.Count -gt 0) {
        Write-Host '제거하지 못한 항목:'
        foreach ($x in $remaining) { Write-Host ('  ' + $x) }
        Stop-Install 19 '제거 중 일부가 실패했습니다.'
    }
    Stop-Install 0 '제거 완료.'
}

# ---------------------------------------------------------------------------------------------- 진입
if (-not $InstallRoot) {
    $base = $env:LOCALAPPDATA
    if (-not $base) { $base = [Environment]::GetFolderPath('LocalApplicationData') }
    $InstallRoot = Join-Path $base 'matobserver'
}
$script:DataRootGiven = $PSBoundParameters.ContainsKey('DataRoot')
$script:MnUrlGiven = $PSBoundParameters.ContainsKey('MatNexusUrl')
$script:MnTokGiven = $PSBoundParameters.ContainsKey('MatNexusTokenFile')
$InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot)
if (-not $DataRoot) { $DataRoot = Join-Path $InstallRoot 'data' }
$DataRoot = [System.IO.Path]::GetFullPath($DataRoot)
Initialize-Paths

# 단위 검사용: 함수 정의만 읽고 설치를 실행하지 않는다 (smoke.ps1 이 사용).
if ($env:MATOBSERVER_INSTALL_LIB -eq '1') { return }

try {
    Test-Environment
    try {
        New-Item -ItemType Directory -Force -Path $script:LogsDir | Out-Null
        $logKind = 'install'
        if ($Update) { $logKind = 'update' } elseif ($Rollback) { $logKind = 'rollback' }
        $logPath = Join-Path $script:LogsDir ($logKind + '-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')
        Start-Transcript -Path $logPath | Out-Null
        $script:TranscriptOn = $true
    } catch {
        Write-Warn ('설치 로그를 시작하지 못했습니다: ' + $_.Exception.Message)
    }
    if ($Uninstall) { Invoke-UninstallInstall }
    elseif ($Update) { Invoke-UpdateInstall }
    elseif ($Rollback) { Invoke-RollbackInstall }
    else { Invoke-FreshInstall }
} catch {
    Stop-Install 1 ('예기치 않은 오류: ' + $_.Exception.Message)
}
