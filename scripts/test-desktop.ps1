$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$fixture = Join-Path $taskRoot ('runtime\desktop-tests-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $fixture -Force | Out-Null
$script = Join-Path $PSScriptRoot 'desktop-bootstrap.ps1'
$tokens = $null
$parseErrors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($script, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw 'Bootstrap parse failed.' }
$functions = $ast.FindAll({ param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] }, $true)
foreach ($function in $functions) { Invoke-Expression $function.Extent.Text }
$runtime = Join-Path $fixture 'logs'
New-Item -ItemType Directory -Path $runtime -Force | Out-Null
$runId = 'fixture'
$headers = @{ 'Cache-Control' = 'no-cache' }
$CheckOnly = $false
$frontend = Join-Path $fixture 'frontend'
New-Item -ItemType Directory -Path (Join-Path $frontend 'src'), (Join-Path $frontend 'dist') -Force | Out-Null
'{"scripts":{"build":"node build.cjs"}}' | Set-Content -LiteralPath (Join-Path $frontend 'package.json') -Encoding utf8NoBOM
'const fs=require("node:fs");fs.writeFileSync("dist/index.html","<!doctype html><title>latest fixture</title>");fs.writeFileSync("build-count.txt",String(Number(fs.existsSync("build-count.txt")?fs.readFileSync("build-count.txt","utf8"):0)+1));' | Set-Content -LiteralPath (Join-Path $frontend 'build.cjs') -Encoding utf8NoBOM
'fixture' | Set-Content -LiteralPath (Join-Path $frontend 'src\main.ts') -Encoding utf8NoBOM
'old fixture' | Set-Content -LiteralPath (Join-Path $frontend 'dist\index.html') -Encoding utf8NoBOM
[IO.File]::SetLastWriteTimeUtc((Join-Path $frontend 'dist\index.html'), [DateTime]::UtcNow.AddMinutes(-2))
$index = EnsureBuild $fixture 'fixture'
if ($index -isnot [string] -or [IO.File]::ReadAllText($index) -notmatch 'latest fixture') { throw 'Stale build was not regenerated.' }
$indexAgain = EnsureBuild $fixture 'fixture'
if ([IO.File]::ReadAllText((Join-Path $frontend 'build-count.txt')) -ne '1') { throw 'Current build was unnecessarily rebuilt.' }
$integrityRejected = $false
try { VerifyBuild $index 'http://127.0.0.1:8001/panel/' '/panel/' | Out-Null }
catch { $integrityRejected = $_.Exception.Message -eq '服务返回的界面与当前构建不一致。' }
if (-not $integrityRejected) { throw 'Mismatched served content was not rejected.' }

$missing = Join-Path $fixture 'missing-project'
& (Get-Command pwsh).Source -NoProfile -NonInteractive -File $script -AtlasRoot $missing -BrainRoot $missing
if ($LASTEXITCODE -ne 1) { throw 'Missing project preflight must fail.' }
$negative = Get-Content -LiteralPath (Join-Path $missing 'runtime\desktop-launcher\last-check.json') -Raw -Encoding utf8 | ConvertFrom-Json
if ($negative.ready -or @($negative.started_process_ids).Count) { throw 'Invalid configuration started a service.' }

function ServicePids {
    $result = @{}
    foreach ($port in @(8000, 8001, 1234, 7687)) {
        $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction Stop | Select-Object -First 1
        $result["$port"] = $listener.OwningProcess
    }
    return $result
}
function BrowserWindowPids {
    return @(Get-Process -Name msedge,chrome,firefox -ErrorAction SilentlyContinue |
        Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero } | Select-Object -ExpandProperty Id | Sort-Object)
}
$before = ServicePids
$browserBefore = BrowserWindowPids
$occupiedRejected = $false
try { StartApi $fixture 'unused:app' 8000 'fixture' }
catch { $occupiedRejected = $_.Exception.Message -like '端口 8000 已被占用*' }
if (-not $occupiedRejected) { throw 'Occupied port must not be replaced.' }
$exe = Join-Path $taskRoot 'dist\神经元知识库.exe'
foreach ($mode in @('--prepare-only', '--check', '--ui-check')) {
    $process = Start-Process -FilePath $exe -ArgumentList @($mode) -WindowStyle Hidden -PassThru
    if (-not $process.WaitForExit(180000)) { throw ('Desktop check timed out: ' + $mode) }
    $process.Refresh()
    if ($process.ExitCode -ne 0) { throw ('EXE failed: ' + $mode) }
    $ready = Get-Content -LiteralPath (Join-Path $taskRoot 'runtime\desktop-launcher\last-check.json') -Raw -Encoding utf8 | ConvertFrom-Json
    if (-not $ready.ready -or @($ready.started_process_ids).Count) { throw 'Running services were not reused.' }
}
$after = ServicePids
foreach ($key in $before.Keys) { if ($before[$key] -ne $after[$key]) { throw 'A running service was replaced.' } }
$browserAfter = BrowserWindowPids
$newBrowsers = @($browserAfter | Where-Object { $_ -notin $browserBefore })
if ($newBrowsers.Count) { throw 'Desktop check opened an external browser window.' }
$native = Get-Content -LiteralPath (Join-Path $taskRoot 'docs\desktop-native-verification.json') -Raw | ConvertFrom-Json
$report = @{ checked_at = [DateTime]::UtcNow.ToString('o'); passed = @('bootstrap syntax', 'stale build regenerated', 'current build reused', 'mismatched served build rejected', 'missing project starts no services', 'occupied port preserved', 'EXE prepare/check successful', 'native UI check successful', 'no new external browser window', 'all four service PIDs unchanged'); native_passed = $native.passed; service_pids = $after; external_browser_window_pids_before = $browserBefore; external_browser_window_pids_after = $browserAfter; exe_sha256 = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash; exe_bytes = (Get-Item -LiteralPath $exe).Length; cold_start_after_windows_reboot_verified = $false }
$report | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $taskRoot 'docs\desktop-launcher-verification.json') -Encoding utf8
$report | ConvertTo-Json -Depth 4
