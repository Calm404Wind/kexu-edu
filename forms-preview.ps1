#requires -Version 5.1
param([switch]$Rebuild)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'EduTimetableDev'
$trial = Join-Path $root 'forms-preview'
$python = Join-Path $root 'venv\Scripts\python.exe'
$backend = Join-Path $PSScriptRoot 'backend'
$url = 'http://127.0.0.1:8792'
$env:EDU_DAILY = '0'
$env:EDU_DB = 'edu_trial_forms'
$env:EDU_PORT = '8792'
$env:EDU_LAN_IP = $null
$env:EDU_ALLOW_NET = $null
$env:EDU_HOST = $null
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
function Test-FormsPreview {
    try {
        $result = Invoke-RestMethod -Uri "$url/api/health" -UseBasicParsing -TimeoutSec 3
        return ($result.app -eq 'edu-local' -and $result.forms_preview -eq $true)
    } catch { return $false }
}
if ($Rebuild -or !(Test-Path -LiteralPath "$trial\dist\index.html")) {
    & "$PSScriptRoot\build.ps1" -FormsPreview
}
if (Test-FormsPreview) { Write-Host "$url/"; return }
if (Get-NetTCPConnection -LocalPort 8792 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Port 8792 is already occupied.'
}
if (!(Test-Path -LiteralPath $python) -or !(Test-Path -LiteralPath "$root\local.env")) {
    throw 'This preview requires the existing local project setup.'
}
& $python -c "import qrcode,openpyxl,fastapi,PIL,psycopg"
if ($LASTEXITCODE -ne 0) {
    & uv.exe pip install --python $python -r "$backend\requirements.txt"
    if ($LASTEXITCODE -ne 0) { throw 'Dependencies could not be installed.' }
}
& docker.exe compose -f "$PSScriptRoot\compose.yaml" --env-file "$root\local.env" up --no-recreate -d --wait db
if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL is unavailable.' }
& $python "$backend\forms_preview.py"
if ($LASTEXITCODE -ne 0) { throw 'Could not initialize independent preview.' }
$proc = Start-Process -FilePath $python -WorkingDirectory $backend -WindowStyle Hidden -PassThru -ArgumentList '-m uvicorn main:app --host 127.0.0.1 --port 8792 --no-proxy-headers --no-access-log' -RedirectStandardOutput "$trial\api.log" -RedirectStandardError "$trial\api-error.log"
for ($i=0; $i -lt 25; $i++) {
    if ($proc.HasExited) { break }
    if (Test-FormsPreview) { Write-Host "$url/"; return }
    Start-Sleep -Milliseconds 300
}
throw "Preview unavailable. Check $trial\api-error.log"
