#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$LanIP,
    [Parameter(Mandatory)][string]$AllowNet,
    [Parameter(Mandatory)][string]$CertFile,
    [Parameter(Mandatory)][string]$KeyFile,
    [string]$HostName,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$python = Join-Path $env:LOCALAPPDATA 'EduTimetableDev\venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw '請先執行 School.cmd，並在本機完成管理員設定。'
}

# Only pass parameters to the child process. Never persist LAN settings in this shell.
$scriptFile = Join-Path $PSScriptRoot 'backend\lan.py'
$cert = (Get-Item -LiteralPath $CertFile).FullName
$key = (Get-Item -LiteralPath $KeyFile).FullName
$options = @("--ip=$LanIP", "--allow-net=$AllowNet", "--cert=$cert", "--key=$key")
if ($HostName) { $options += "--host=$HostName" }
if ($CheckOnly) { $options += '--check-only' }
& $python -B -X utf8 $scriptFile @options
if ($LASTEXITCODE -ne 0) {
    throw '校內 HTTPS 沒有成功啟動。請查看上方訊息及「校內HTTPS.md」。'
}

