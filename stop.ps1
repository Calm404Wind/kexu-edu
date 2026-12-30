#requires -Version 5.1
$ErrorActionPreference = 'Stop'
$homeDir = Join-Path $env:LOCALAPPDATA 'EduTimetableDev'
$recordFile = Join-Path $homeDir 'api-process.json'
$dbEnv = Join-Path $homeDir 'local.env'
$command = '-m uvicorn main:app --host 127.0.0.1 --port 8790 --no-access-log'
if (Get-NetTCPConnection -LocalPort 8791 -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalAddress -ne '127.0.0.1' }) {
    throw '校內埠 8791 仍有監聽。先到校內服務視窗按 Ctrl+C，之後再停本機。'
}
if (Test-Path -LiteralPath $recordFile) {
    $record = Get-Content -LiteralPath $recordFile -Encoding UTF8 -Raw | ConvertFrom-Json
    if ($record.command -eq "$command --no-proxy-headers") { $command = $record.command }
    if ($record.root -ne $PSScriptRoot -or $record.command -ne $command) {
        throw '此啟動記錄屬於其他專案，未停止任何程序。'
    }
    # 先核對 PID、啟動時間、路徑和命令，再依序停止子程序及 venv 啟動器。
    $targets = @()
    foreach ($instance in $record.processes) {
        $proc = Get-Process -Id ([int]$instance.pid) -ErrorAction SilentlyContinue
        if (-not $proc) { continue }
        if ($proc.StartTime.ToUniversalTime().ToFileTimeUtc().ToString() -ne $instance.started) { continue }
        $details = Get-CimInstance Win32_Process -Filter "ProcessId=$($proc.Id)"
        if ($proc.Path -ne $instance.path -or $proc.Name -ne 'python' -or $details.CommandLine -notlike "*$command*") {
            throw '啟動記錄不符，已保留原程序。'
        }
        $targets = @($proc) + $targets
    }
    foreach ($target in $targets) {
        if (-not $target.HasExited) {
            Stop-Process -InputObject $target -ErrorAction SilentlyContinue
            if (-not $target.WaitForExit(5000)) { throw '排課程序尚未停止，請稍後再試。' }
        }
    }
}
if (Get-NetTCPConnection -LocalPort 8790 -State Listen -ErrorAction SilentlyContinue) {
    throw '8790 連接埠仍有人使用，為避免影響其他服務，已保留資料庫。'
}
if (Test-Path -LiteralPath $recordFile) { Remove-Item -LiteralPath $recordFile }
if (-not (Test-Path -LiteralPath $dbEnv)) { throw "找不到本機設定 $dbEnv。" }
$env:PG_PASS = $null
& docker.exe compose -f "$PSScriptRoot\compose.yaml" --env-file $dbEnv stop db
if ($LASTEXITCODE -ne 0) { throw '無法確認本機資料庫的停止狀態，請檢查 Docker Desktop。' }
Write-Host '教務服務及資料庫已停止。已有資料仍保留在原資料卷。'
