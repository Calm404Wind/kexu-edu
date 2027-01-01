#requires -Version 5.1
param([switch]$NoBrowser, [switch]$Rebuild, [switch]$School)
$ErrorActionPreference = 'Stop'
$homeDir = Join-Path $env:LOCALAPPDATA 'EduTimetableDev'
$dbEnv = Join-Path $homeDir 'local.env'
$python = Join-Path $homeDir 'venv\Scripts\python.exe'
$web = Join-Path $homeDir 'frontend\dist\index.html'
$backend = Join-Path $PSScriptRoot 'backend'
$recordFile = Join-Path $homeDir 'api-process.json'
$url = 'http://127.0.0.1:8790'
$command = '-m uvicorn main:app --host 127.0.0.1 --port 8790 --no-access-log --no-proxy-headers'
$env:EDU_DAILY = '1'
$env:EDU_DB = if ($School) { 'edu_school' } else { 'timetable' }
$env:EDU_PORT = '8790'
$env:EDU_LAN_IP = $null
$env:EDU_ALLOW_NET = $null
$env:EDU_HOST = $null
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'

function Test-EduLocalApi {
    try {
        $response = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 2 -UseBasicParsing
        return ($response.app -eq 'edu-local')
    } catch { return $false }
}

function Save-EduProcessRecord([System.Diagnostics.Process]$Launcher) {
    $processes = @($Launcher)
    # Windows 的 venv 啟動器可能另外建立一個真正執行 uvicorn 的子程序。
    $children = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($Launcher.Id) AND Name='python.exe'"
    foreach ($child in $children) {
        if ($child.CommandLine -like "*$command*") {
            $processes += Get-Process -Id $child.ProcessId -ErrorAction SilentlyContinue
        }
    }
    $instances = foreach ($proc in $processes) {
        if ($proc -and -not $proc.HasExited) {
            [pscustomobject]@{
                pid = $proc.Id
                started = $proc.StartTime.ToUniversalTime().ToFileTimeUtc().ToString()
                path = $proc.Path
            }
        }
    }
    if ($instances) {
        $state = @{root = $PSScriptRoot; command = $command; processes = @($instances)}
        $state | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $recordFile -Encoding UTF8
    }
}

New-Item -ItemType Directory -Force -Path $homeDir | Out-Null
Push-Location -LiteralPath $PSScriptRoot
try {
    $running = Test-EduLocalApi
    if ($running) {
        $current = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 4 -UseBasicParsing
        if ($current.registration -ne 1 -or $null -eq $current.school -or [bool]$current.school -ne $School.IsPresent) {
            throw '目前已開啟另一資料庫或舊版服務。請先關閉校內 HTTPS，執行 Stop.cmd，再用 Start.cmd（試排）或 School.cmd（正式）啟動。'
        }
    }
    if (-not $running -and (Get-NetTCPConnection -LocalPort 8790 -State Listen -ErrorAction SilentlyContinue)) {
        throw '8790 連接埠已在使用中。請確認原服務狀態，稍後再試。'
    }
    $needsBuild = $Rebuild -or -not (Test-Path -LiteralPath $web)
    if (-not $needsBuild) {
        $stamp = (Get-Item -LiteralPath $web).LastWriteTimeUtc
        $changed = Get-ChildItem -LiteralPath '.\frontend' -Recurse -File |
            Where-Object { $_.LastWriteTimeUtc -gt $stamp } | Select-Object -First 1
        $needsBuild = $null -ne $changed
    }
    if ($needsBuild) {
        Write-Host '正在組建課表頁面…'
        & "$PSScriptRoot\build.ps1"
    }
    if (-not $running) {
        if (-not (Test-Path -LiteralPath $python)) {
            & uv.exe venv --python 3.12 (Join-Path $homeDir 'venv')
            if ($LASTEXITCODE -ne 0) { throw 'Python 環境初始化失敗。' }
        }
        & $python -c "import importlib.util as u, sys; sys.exit(int(not all(u.find_spec(k) for k in ['fastapi','uvicorn','psycopg','openpyxl','cryptography','pwdlib','argon2','defusedxml','PIL','qrcode'])))"
        if ($LASTEXITCODE -ne 0) {
            & uv.exe pip install --python $python -r '.\backend\requirements.txt'
            if ($LASTEXITCODE -ne 0) { throw '後端依賴安裝失敗。' }
        }
        if (-not (Test-Path -LiteralPath $dbEnv)) {
            throw "找不到 $dbEnv。請先恢復原本的本機資料庫密鑰，不要重建已有的資料卷。"
        }
        # Avoid a shell-level PG_PASS overriding the project-specific file.
        $env:PG_PASS = $null
        Write-Host '正在檢查本機 PostgreSQL…'
        & docker.exe compose -f .\compose.yaml --env-file $dbEnv up -d --wait db
        if ($LASTEXITCODE -ne 0) { throw '無法連接資料庫。請確認 Docker Desktop 已啟動。' }
        if ($School) {
            & $python (Join-Path $backend 'school_db.py')
            if ($LASTEXITCODE -ne 0) { throw '無法確認正式資料庫，請核對 school.env 和資料卷。' }
        }
        Write-Host '正在啟動教務服務…'
        $log = Join-Path $homeDir 'api-error.log'
        $proc = Start-Process -FilePath $python -ArgumentList $command -WorkingDirectory $backend `
            -PassThru -WindowStyle Hidden -RedirectStandardError $log `
            -RedirectStandardOutput (Join-Path $homeDir 'api.log')
        Save-EduProcessRecord $proc
        $ready = $false
        for ($i = 0; $i -lt 90; $i++) {
            if ($proc.HasExited) { break }
            if (Test-EduLocalApi) { $ready = $true; break }
            Start-Sleep -Milliseconds 500
        }
        Save-EduProcessRecord $proc
        if (-not $ready) { throw "排課服務尚未就緒，請檢查 $log。" }
    }
    Write-Host "教務系統已就緒  $url/"
    if (-not $NoBrowser) { Start-Process "$url/" }
} finally {
    Pop-Location
}
