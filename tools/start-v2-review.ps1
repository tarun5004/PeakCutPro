<# Manual foreground launcher for an isolated V2 review, never the installed application's data. #>
[CmdletBinding()]
param(
    [string]$PythonPath = 'C:\pcstudio\.venv\Scripts\python.exe',
    [string]$DataFolder = 'C:\pcstudio\v2-evaluation\ui-smoke-data',
    [string]$ModelFolder = 'C:\pcstudio\v2-evaluation\models',
    [ValidateRange(1024, 65535)][int]$Port = 8766
)
$ErrorActionPreference = 'Stop'
$sourceRoot = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw 'Review Python environment is missing. Follow docs/deployment/LOCAL_SETUP.md first.'
}
$reviewDataPath = [IO.Path]::GetFullPath($DataFolder)
$marker = Join-Path $reviewDataPath '.peakcut-v2-review-fixture'
if ((Test-Path -LiteralPath $reviewDataPath) -and
    (Get-ChildItem -LiteralPath $reviewDataPath -Force | Select-Object -First 1) -and
    -not (Test-Path -LiteralPath $marker -PathType Leaf)) {
    throw 'Refusing a nonempty folder without the review marker. Choose a separate empty data folder.'
}
New-Item -ItemType Directory -Path $reviewDataPath -Force | Out-Null
if (-not (Test-Path -LiteralPath $marker)) {
    'Isolated V2 review fixture. Not production data.' | Set-Content -LiteralPath $marker
}
$settings = @{
    PEAKCUT_DATA=$reviewDataPath; PEAKCUT_MODELS=$ModelFolder
    PEAKCUT_STORAGE_FILE=(Join-Path $reviewDataPath 'storage.json')
    DATABASE_URL=''; PEAKCUT_HOST='127.0.0.1'; PEAKCUT_PORT="$Port"
    PEAKCUT_PUBLIC_URL="http://127.0.0.1:$Port"; PEAKCUT_ACCOUNTS='0'
    PEAKCUT_FETCH_MODEL='0'; PEAKCUT_UPDATE_CHECK='0'; PEAKCUT_AUTO_RELOAD='0'
    PEAKCUT_ASR_URL=''; PEAKCUT_AI_PROVIDER='ollama'; PEAKCUT_AI_MODELS='test-model'
    PEAKCUT_AI_BASE_URL='http://127.0.0.1:9/v1'; PEAKCUT_AI_KEY=''; PEAKCUT_AI_KEY_FILE=''
    GEMINI_API_KEY=''; GOOGLE_API_KEY=''; OPENAI_API_KEY=''
    GOOGLE_CLIENT_ID=''; GOOGLE_CLIENT_SECRET=''; GOOGLE_CLIENT_FILE=''
}
$previous = @{}
foreach ($name in $settings.Keys) {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
    [Environment]::SetEnvironmentVariable($name, $settings[$name], 'Process')
}
Push-Location $sourceRoot
try {
    Write-Host "Review dashboard: http://127.0.0.1:$Port/app"
    Write-Host "Fixture data: $reviewDataPath"
    Write-Host 'AI uses an unavailable loopback stand-in: no real clip AI calls. Ctrl+C stops this review server.'
    & $PythonPath -m studio.server
    $reviewExit = $LASTEXITCODE
} finally {
    Pop-Location
    foreach ($name in $settings.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
}
if ($null -ne $reviewExit -and $reviewExit -ne 0) { throw "Review server exited with code $reviewExit." }
