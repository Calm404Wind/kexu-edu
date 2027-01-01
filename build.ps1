#requires -Version 5.1
param([switch]$FormsPreview, [switch]$PortalPreview)
$ErrorActionPreference = 'Stop'
if ($FormsPreview -and $PortalPreview) { throw 'Select one preview only.' }
$source = Join-Path $PSScriptRoot 'frontend'
$stage = Join-Path $env:LOCALAPPDATA 'EduTimetableDev\frontend'
if ($FormsPreview) { $stage = Join-Path $env:LOCALAPPDATA 'EduTimetableDev\forms-preview' }
if ($PortalPreview) { $stage = Join-Path $env:LOCALAPPDATA 'EduTimetableDev\portal-preview' }
$env:VITE_FORMS_PREVIEW = if ($FormsPreview) { '1' } else { '0' }
$env:VITE_PORTAL_PREVIEW = if ($PortalPreview) { '1' } else { '0' }
$files = @('package.json', 'package-lock.json', 'vite.config.js', 'index.html', 'src')
foreach ($item in $files) {
    if (-not (Test-Path -LiteralPath (Join-Path $source $item))) {
        throw "缺少前端檔案 frontend\$item，請確認專案已完整下載。"
    }
}
New-Item -ItemType Directory -Path $stage -Force | Out-Null
$hash = (Get-FileHash -LiteralPath (Join-Path $source 'package-lock.json')).Hash
$stamp = Join-Path $stage '.installed-lock'
$install = -not (Test-Path -LiteralPath (Join-Path $stage 'node_modules\.bin\vite.cmd'))
if (Test-Path -LiteralPath $stamp) {
    $install = $install -or ((Get-Content -LiteralPath $stamp -Raw).Trim() -ne $hash)
} elseif (Test-Path -LiteralPath (Join-Path $stage 'package-lock.json')) {
    $install = $install -or ((Get-FileHash -LiteralPath (Join-Path $stage 'package-lock.json')).Hash -ne $hash)
} else {
    $install = $true
}
foreach ($item in $files) {
    Copy-Item -LiteralPath (Join-Path $source $item) -Destination $stage -Recurse -Force
}
Push-Location -LiteralPath $stage
try {
    if ($install) {
        & npm.cmd ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw '前端依賴安裝失敗。請檢查 Node.js、npm 及網路。' }
    }
    Set-Content -LiteralPath $stamp -Encoding Ascii -Value $hash
    # Keep one generation of hashed chunks for open preview tabs switching
    # modules during a local upgrade. Never carry over HTML or user files.
    if ($PortalPreview) {
        $assets = Join-Path $stage 'dist\assets'
        $inventory = Join-Path $stage '.portal-current-assets'
        $previous = @{}
        if (Test-Path -LiteralPath $assets) {
            $names = if (Test-Path -LiteralPath $inventory) { Get-Content -LiteralPath $inventory } else {
                Get-ChildItem -LiteralPath $assets -File -Name
            }
            foreach ($name in $names) {
                if ($name -notmatch '^[\w.-]+-[\w-]{8,}\.(js|css)$') { continue }
                $file = Join-Path $assets $name
                if (Test-Path -LiteralPath $file -PathType Leaf) {
                    $previous[$name] = [IO.File]::ReadAllBytes($file)
                }
            }
        }
    }
    & npm.cmd run build
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath '.\dist\index.html')) {
        throw '前端組建失敗，請檢查上方錯誤。'
    }
    if ($FormsPreview) {
        & "$env:LOCALAPPDATA\EduTimetableDev\venv\Scripts\python.exe" "$PSScriptRoot\backend\forms_examples.py"
        if ($LASTEXITCODE -ne 0) { throw 'Sample generation failed.' }
    }
    if ($PortalPreview) {
        Get-ChildItem -LiteralPath $assets -File -Name | Set-Content -LiteralPath $inventory -Encoding UTF8
        foreach ($name in $previous.Keys) {
            $file = Join-Path $assets $name
            if (-not (Test-Path -LiteralPath $file)) { [IO.File]::WriteAllBytes($file, $previous[$name]) }
        }
        & "$env:LOCALAPPDATA\EduTimetableDev\venv\Scripts\python.exe" -B "$PSScriptRoot\backend\portal_preview.py" --examples
        if ($LASTEXITCODE -ne 0) { throw 'Portal preview sample generation failed.' }
    }
} finally {
    Pop-Location
}
