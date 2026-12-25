param(
    [ValidateRange(1024, 65535)]
    [int] $Port = 8765,
    [string] $Runtime = 'C:\pcstudio',
    [string] $Models = 'C:\peakcut\data\models',
    [switch] $Open
)

$ErrorActionPreference = 'Stop'
$checkout = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $Runtime '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "PeakCutPro's Python environment was not found at $python."
}
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
    throw "Local port $Port is already in use. Stop that server before starting PeakCutPro."
}

$data = Join-Path $Runtime 'data'
$logs = Join-Path $Runtime 'runlogs'
New-Item -ItemType Directory -Path $data, $logs -Force | Out-Null
$timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$stdout = Join-Path $logs "$timestamp-out.log"
$stderr = Join-Path $logs "$timestamp-err.log"
$url = "http://127.0.0.1:$Port"
$settings = @{
    PEAKCUT_DATA = $data
    PEAKCUT_HOST = '127.0.0.1'
    PEAKCUT_PORT = "$Port"
    PEAKCUT_PUBLIC_URL = $url
    DATABASE_URL = 'sqlite:///' + ((Join-Path $data 'peakcut.db').Replace('\', '/'))
    PYTHONUTF8 = '1'
    PYTHONIOENCODING = 'utf-8'
}
if (Test-Path -LiteralPath $Models -PathType Container) {
    $settings.PEAKCUT_MODELS = $Models
}

$previous = @{}
try {
    foreach ($name in $settings.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $settings[$name], 'Process')
    }
    $server = Start-Process -FilePath $python -ArgumentList '-m', 'studio.server' -WorkingDirectory $checkout `
        -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
} finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
}

$deadline = (Get-Date).AddSeconds(60)
do {
    if ($server.HasExited) {
        throw "PeakCutPro exited. Check $stderr."
    }
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri "$url/healthz" -TimeoutSec 2
        if ($response.StatusCode -eq 200) {
            Write-Output "PeakCutPro is running at $url/app (PID $($server.Id))."
            if ($Open) { Start-Process "$url/app" }
            return
        }
    } catch {
        Start-Sleep -Milliseconds 600
    }
} while ((Get-Date) -lt $deadline)
throw "PeakCutPro did not answer within 60 seconds. Check $stdout and $stderr."
