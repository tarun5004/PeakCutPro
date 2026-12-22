<# Manual foreground launcher for an isolated V2 review, never the installed application's data. #>
[CmdletBinding()]
param(
    [string]$PythonPath = 'C:\pcstudio\.venv\Scripts\python.exe',
    [string]$DataFolder = 'C:\pcstudio\v2-evaluation\ui-smoke-data',
    [string]$ModelFolder = 'C:\pcstudio\v2-evaluation\models',
    [ValidateRange(1024, 65535)][int]$Port = 8766
)
$ErrorActionPreference = 'Stop'
function New-PeakCutReviewFixture {
    param([Parameter(Mandatory)][string]$ParentFolder)
    $parentPath = [IO.Path]::GetFullPath($ParentFolder)
    $marker = Join-Path $parentPath '.peakcut-v2-review-fixture'
    if ((Test-Path -LiteralPath $parentPath) -and
        (Get-ChildItem -LiteralPath $parentPath -Force | Select-Object -First 1) -and
        -not (Test-Path -LiteralPath $marker -PathType Leaf)) {
        throw 'Refusing a nonempty folder without the review marker. Choose a separate empty review parent.'
    }
    New-Item -ItemType Directory -Path $parentPath -Force | Out-Null
    if (-not (Test-Path -LiteralPath $marker)) {
        'Owned review parent. Each invocation uses a fresh child; preserve previous fixtures.' | Set-Content -LiteralPath $marker
    }
    $child = Join-Path $parentPath ('run-' + [guid]::NewGuid().ToString('N'))
    # No -Force: even an unexpected name collision must fail rather than reuse existing data.
    New-Item -ItemType Directory -Path $child | Out-Null
    return $child
}
$sourceRoot = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw 'Review Python environment is missing. Follow docs/deployment/LOCAL_SETUP.md first.'
}
$reviewDataPath = New-PeakCutReviewFixture -ParentFolder $DataFolder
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
    Write-Host 'Fresh empty fixture: previous AI settings and queued jobs are not loaded. AI starts with an unavailable loopback stand-in.'
    Write-Host 'Saving real AI settings in this review can enable calls during this run. Ctrl+C stops the server; all review folders are preserved.'
    & $PythonPath -m studio.server
    $reviewExit = $LASTEXITCODE
} finally {
    Pop-Location
    foreach ($name in $settings.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
}
if ($null -ne $reviewExit -and $reviewExit -ne 0) { throw "Review server exited with code $reviewExit." }
