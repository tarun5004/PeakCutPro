$ErrorActionPreference = 'Stop'
$scriptPath = Join-Path (Get-Location) 'tools/start-v2-review.ps1'
$tokens = $null; $parseErrors = $null
$tree = [Management.Automation.Language.Parser]::ParseFile($scriptPath, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw 'Launcher syntax failed.' }
$helper = $tree.Find({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'New-PeakCutReviewFixture' }, $true)
if (-not $helper) { throw 'Missing pure fixture preparation helper.' }
# Execute only the trusted local function definition, never the launcher body.
Invoke-Expression $helper.Extent.Text
$root = Join-Path (Get-Location) ('.superpowers/v2-audit/launcher-fixture-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $root | Out-Null
'owned test fixture' | Set-Content (Join-Path $root '.peakcut-v2-review-fixture')
$ai = Join-Path $root 'ai.json'; $queued = Join-Path $root 'queued-job.json'
'{"provider":"fake-provider","key":"not-a-real-key"}' | Set-Content $ai
'{"status":"queued","fixture":true}' | Set-Content $queued
$beforeAI = [IO.File]::ReadAllBytes($ai); $beforeJob = [IO.File]::ReadAllBytes($queued)
$first = New-PeakCutReviewFixture $root
$second = New-PeakCutReviewFixture $root
if ($first -eq $second) { throw 'Invocations reused a child folder.' }
foreach ($child in @($first, $second)) {
    if ([IO.Path]::GetDirectoryName($child) -ne $root) { throw 'Child escaped fixture parent.' }
    if (Get-ChildItem -LiteralPath $child -Force | Select-Object -First 1) { throw 'New child is not empty.' }
}
if ([Convert]::ToBase64String($beforeAI) -ne [Convert]::ToBase64String([IO.File]::ReadAllBytes($ai))) { throw 'Old AI bytes changed.' }
if ([Convert]::ToBase64String($beforeJob) -ne [Convert]::ToBase64String([IO.File]::ReadAllBytes($queued))) { throw 'Old queued job bytes changed.' }
Write-Output 'PASS: syntax; two unique empty children; old AI/job bytes preserved. No launcher body or server executed.'
Write-Output "Retained ignored verification fixtures: $root"
