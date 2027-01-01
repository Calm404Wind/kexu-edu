#requires -Version 5.1
# Standard input: one validated JPEG. Standard output: UTF-8 JSON array of lines.
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('zh-Hans-CN','zh-Hant-TW','en-US')]
    [string] $Language
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
        $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -like 'IAsyncOperation*'
} | Select-Object -First 1

function Receive-OcrOperation($Operation, [Type] $ResultType) {
    $jobTask = $asTask.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
    $jobTask.GetAwaiter().GetResult()
}

$lang = [Windows.Globalization.Language]::new($Language)
if (-not ([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages.LanguageTag -contains $Language)) {
    exit 12
}
$reader = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
if ($null -eq $reader) { exit 12 }
$bytes = [IO.MemoryStream]::new()
try {
    [Console]::OpenStandardInput().CopyTo($bytes)
    $bytes.Position = 0
    $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($bytes)
    $decoder = Receive-OcrOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Receive-OcrOperation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result = Receive-OcrOperation ($reader.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    $lines = @($result.Lines | ForEach-Object { $_.Text })
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    [Console]::Out.Write((ConvertTo-Json -InputObject $lines -Compress))
} finally {
    if ($null -ne $bitmap) { $bitmap.Dispose() }
    if ($null -ne $stream) { $stream.Dispose() }
    $bytes.Dispose()
}
