#requires -Version 5.1
$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot 'frontend'
$stage = Join-Path $env:LOCALAPPDATA 'EduTimetableDev\frontend'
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
    & npm.cmd run build
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath '.\dist\index.html')) {
        throw '前端組建失敗，請檢查上方錯誤。'
    }
} finally {
    Pop-Location
}
