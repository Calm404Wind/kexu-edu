#requires -Version 5.1
param([switch]$Rebuild, [switch]$Stop, [ValidateRange(0,256)][int]$Workstations = 0)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'EduTimetableDev'
$trial = Join-Path $root 'portal-preview'
$recordPath = Join-Path $trial 'api-process.json'
$python = Join-Path $root 'venv\Scripts\python.exe'
$backend = Join-Path $PSScriptRoot 'backend'
$url = 'http://127.0.0.1:8793'
$command = '-m uvicorn main:app --host 127.0.0.1 --port 8793 --no-proxy-headers --no-access-log'

function Test-PortalPreview {
    try {
        $state = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 2 -UseBasicParsing
        return ($state.app -eq 'edu-local' -and $state.portal_preview -eq $true -and $state.version -eq '2.0')
    } catch { return $false }
}

function Save-PortalProcessRecord([System.Diagnostics.Process]$Launcher) {
    # On Windows the venv launcher can create a separate child interpreter.
    $instances = @($Launcher)
    $children = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($Launcher.Id) AND Name='python.exe'"
    foreach ($child in $children) {
        if ($child.CommandLine -like "*$command*") {
            $instances += Get-Process -Id $child.ProcessId -ErrorAction SilentlyContinue
        }
    }
    $records = foreach ($instance in $instances) {
        if ($instance -and -not $instance.HasExited) {
            [pscustomobject]@{
                pid = $instance.Id
                started = $instance.StartTime.ToUniversalTime().ToFileTimeUtc().ToString()
                path = $instance.Path
            }
        }
    }
    if ($records) {
        @{root = $PSScriptRoot; command = $command; processes = @($records)} |
            ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $recordPath -Encoding UTF8
    }
}

function Stop-PortalPreview {
    if (Test-Path -LiteralPath $recordPath) {
        $record = Get-Content -LiteralPath $recordPath -Encoding UTF8 -Raw | ConvertFrom-Json
        if ($record.root -ne $PSScriptRoot -or $record.command -ne $command) {
            throw '啟動記錄與此專案不符，已保留原程序。'
        }
        $targets = @()
        foreach ($instance in $record.processes) {
            $proc = Get-Process -Id ([int]$instance.pid) -ErrorAction SilentlyContinue
            if (-not $proc -or $proc.StartTime.ToUniversalTime().ToFileTimeUtc().ToString() -ne $instance.started) {
                continue
            }
            $details = Get-CimInstance Win32_Process -Filter "ProcessId=$($proc.Id)"
            if ($proc.Name -ne 'python' -or $proc.Path -ne $instance.path -or $details.CommandLine -notlike "*$command*") {
                throw '無法確認試用服務，已保留原程序。'
            }
            $targets = @($proc) + $targets
        }
        foreach ($target in $targets) {
            if (-not $target.HasExited) {
                Stop-Process -InputObject $target -ErrorAction SilentlyContinue
                if (-not $target.WaitForExit(5000)) { throw '試用程序仍在停止中。' }
            }
        }
    }
    if (Get-NetTCPConnection -LocalPort 8793 -State Listen -ErrorAction SilentlyContinue) {
        throw '8793 仍有其他程序使用，未停止該程序。'
    }
    if (Test-Path -LiteralPath $recordPath) { Remove-Item -LiteralPath $recordPath }
    Write-Host '課序 V2.0 試用服務已停止。共用 PostgreSQL 及所有資料仍保留。'
}

if ($Stop) { Stop-PortalPreview; return }
$env:EDU_DAILY = '0'
$env:EDU_DB = 'edu_trial_portal'
$env:EDU_PORT = '8793'
$env:EDU_PREVIEW_DESKS = "$Workstations"
$env:EDU_LAN_IP = $null
$env:EDU_ALLOW_NET = $null
$env:EDU_HOST = $null
$env:PG_PASS = $null
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
if (!(Test-Path -LiteralPath $python) -or !(Test-Path -LiteralPath "$root\local.env")) {
    throw '缺少原有課序本機環境，請先依 README.md 設定。原有資料卷請保留原密鑰。'
}
& $python -c "import qrcode,openpyxl,fastapi,PIL,psycopg,psycopg_pool,pwdlib,uvicorn"
if ($LASTEXITCODE -ne 0) {
    & uv.exe pip install --python $python -r "$backend\requirements.txt"
    if ($LASTEXITCODE -ne 0) { throw '試用服務依賴安裝失敗。' }
}
& docker.exe compose -f "$PSScriptRoot\compose.yaml" --env-file "$root\local.env" up --no-recreate -d --wait db
if ($LASTEXITCODE -ne 0) { throw '請先啟動 Docker Desktop，再重新開啟試用服務。' }
$running = Test-PortalPreview
if (-not $running -and (Get-NetTCPConnection -LocalPort 8793 -State Listen -ErrorAction SilentlyContinue)) {
    throw '8793 已被其他服務使用。'
}
$index = Join-Path $trial 'dist\index.html'
$needsBuild = $Rebuild -or -not (Test-Path -LiteralPath $index)
if (-not $needsBuild) {
    $stamp = (Get-Item -LiteralPath $index).LastWriteTimeUtc
    $changed = Get-ChildItem -LiteralPath "$PSScriptRoot\frontend" -Recurse -File |
        Where-Object { $_.LastWriteTimeUtc -gt $stamp } | Select-Object -First 1
    $needsBuild = $null -ne $changed
}
if ($needsBuild) { & "$PSScriptRoot\build.ps1" -PortalPreview }
if ($running) { Write-Host "$url/"; return }
& $python "$backend\portal_preview.py"
if ($LASTEXITCODE -ne 0) { throw '無法確認獨立試用資料庫，未啟動服務。' }
$launcher = Start-Process -FilePath $python -WorkingDirectory $backend -WindowStyle Hidden -PassThru `
    -ArgumentList $command -RedirectStandardOutput "$trial\api.log" -RedirectStandardError "$trial\api-error.log"
Save-PortalProcessRecord $launcher
for ($i = 0; $i -lt 40; $i++) {
    if ($launcher.HasExited) { break }
    if (Test-PortalPreview) {
        Save-PortalProcessRecord $launcher
        Write-Host "課序 V2.0 本機試用已就緒  $url/"
        if ($Workstations) { Write-Host "$url/workstations" }
        return
    }
    Start-Sleep -Milliseconds 300
}
throw "服務尚未就緒，請檢查 $trial\api-error.log"
