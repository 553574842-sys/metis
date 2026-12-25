param(
    [Parameter(Mandatory)][string]$AtlasRoot,
    [Parameter(Mandatory)][string]$BrainRoot,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$runtime = Join-Path $AtlasRoot 'runtime\desktop-launcher'
New-Item -ItemType Directory -Path $runtime -Force | Out-Null
$runId = (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + $PID
$started = [Collections.Generic.List[int]]::new()
$headers = @{ 'Cache-Control' = 'no-cache' }

function Status([string]$Message) { [Console]::WriteLine('STATUS|' + $Message) }
function PortBusy([int]$Port) {
    $probe = [Net.Sockets.TcpClient]::new()
    try { $probe.Connect('127.0.0.1', $Port); return $true }
    catch [Net.Sockets.SocketException] { return $false }
    finally { $probe.Dispose() }
}
function Health([string]$Kind) {
    try {
        if ($Kind -eq 'atlas') {
            $value = Invoke-RestMethod 'http://127.0.0.1:8000/health/live' -NoProxy -TimeoutSec 5
            return $value.status -eq 'alive'
        }
        $value = Invoke-RestMethod 'http://127.0.0.1:8001/health' -NoProxy -TimeoutSec 12
        return $value.registry -eq 'ready' -and $value.model_server -eq 'reachable' -and $value.neo4j -eq 'ready' -and
            $value.models -contains 'personal-brain-llm' -and $value.models -contains 'personal-brain-embedding'
    } catch { return $false }
}
function WaitHealth([string]$Kind, [int]$Seconds = 120) {
    $until = [DateTime]::UtcNow.AddSeconds($Seconds)
    do {
        if (Health $Kind) { return }
        Start-Sleep -Seconds 1
    } while ([DateTime]::UtcNow -lt $until)
    throw '本机服务尚未就绪，请查看启动日志后重试。'
}
function EnsureBuild([string]$Root, [string]$Name) {
    $frontend = Join-Path $Root 'frontend'
    $index = Join-Path $frontend 'dist\index.html'
    $inputs = @(Get-ChildItem -LiteralPath (Join-Path $frontend 'src') -File -Recurse)
    $inputs += @(Get-ChildItem -LiteralPath $frontend -File | Where-Object { $_.Name -match '^(package(-lock)?\.json|.*config.*|index\.html)$' -and $_.Name -notlike '*.tsbuildinfo' })
    $latest = ($inputs | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1).LastWriteTimeUtc
    $stale = -not (Test-Path -LiteralPath $index)
    if (-not $stale) { $stale = $latest -gt (Get-Item -LiteralPath $index).LastWriteTimeUtc }
    if ($stale) {
        if ($CheckOnly) { throw ($Name + '界面需要重新构建。') }
        Status ('正在构建最新' + $Name + '界面…')
        $npm = Join-Path (Split-Path -Parent (Get-Command node).Source) 'npm.cmd'
        if (-not (Test-Path -LiteralPath $npm)) { throw '找不到本机 npm，无法构建最新界面。' }
        Push-Location -LiteralPath $frontend
        try {
            & $npm run build *> (Join-Path $runtime ($runId + '-' + $Name + '-build.log'))
            if ($LASTEXITCODE -ne 0) { throw ($Name + '新版界面构建失败，已有后台服务保持运行。') }
        } finally { Pop-Location }
    }
    return $index
}
function StartApi([string]$Root, [string]$Module, [int]$Port, [string]$Name) {
    if (PortBusy $Port) { throw ('端口 ' + $Port + ' 已被占用，未启动或停止占用该端口的程序。') }
    $arguments = @('-m', 'uvicorn', $Module, '--host', '127.0.0.1', '--port', "$Port", '--no-access-log')
    if ($Name -eq 'atlas') { $arguments += @('--app-dir', 'backend') }
    $process = Start-Process -FilePath (Join-Path $Root '.venv\Scripts\python.exe') -ArgumentList $arguments -WorkingDirectory $Root -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtime ($runId + '-' + $Name + '.out.log')) -RedirectStandardError (Join-Path $runtime ($runId + '-' + $Name + '.err.log'))
    $started.Add($process.Id)
    if ($Name -eq 'atlas') { $process.Id | Set-Content -LiteralPath (Join-Path $AtlasRoot 'runtime\server.pid') }
}
function VerifyBuild([string]$Index, [string]$BaseUrl, [string]$Prefix) {
    $html = [IO.File]::ReadAllText($Index)
    $response = Invoke-WebRequest ($BaseUrl + '?desktop=' + (Get-Item -LiteralPath $Index).LastWriteTimeUtc.Ticks) -NoProxy -Headers $headers -TimeoutSec 15
    if ($response.Content -ne $html) { throw '服务返回的界面与当前构建不一致。' }
    $pattern = '(?:src|href)="(' + [regex]::Escape($Prefix) + 'assets/[a-zA-Z0-9._-]+\.(?:js|css))"'
    $assets = [regex]::Matches($html, $pattern)
    if (-not $assets.Count) { throw '无法确认当前界面的构建版本。' }
    $records = @()
    foreach ($asset in $assets) {
        $url = $asset.Groups[1].Value
        $file = Join-Path (Split-Path -Parent $Index) ('assets\' + ($url -split '/')[-1])
        $temporary = Join-Path $runtime ($runId + '-' + [Guid]::NewGuid().ToString('N') + '.asset')
        try {
            Invoke-WebRequest ('http://127.0.0.1:' + ([Uri]$BaseUrl).Port + $url) -NoProxy -Headers $headers -TimeoutSec 30 -OutFile $temporary
            $hash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
            if ($hash -ne (Get-FileHash -LiteralPath $temporary -Algorithm SHA256).Hash) { throw '服务返回的资源与最新构建不一致。' }
            $records += @{ url = $url; sha256 = $hash }
        } finally {
            if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary }
        }
    }
    return @{ index = $Index; assets = $records; verified = $true }
}

$startupGate = [Threading.Mutex]::new($false, 'Local\CreatorAtlas.ServiceStartup')
$startupAcquired = $false
try {
    Status '连接本机后台，等待已有启动检查完成…'
    try { $startupAcquired = $startupGate.WaitOne([TimeSpan]::FromMinutes(5)) }
    catch [Threading.AbandonedMutexException] { $startupAcquired = $true }
    if (-not $startupAcquired) { throw '已有后台启动检查仍未完成，请稍后再打开。' }
    Status '检查本机项目与最新界面…'
    foreach ($root in @($AtlasRoot, $BrainRoot)) {
        if (-not (Test-Path -LiteralPath (Join-Path $root '.venv\Scripts\python.exe'))) { throw '找不到项目运行环境，请恢复原项目目录。' }
    }
    $node = Split-Path -Parent (Get-Command node -ErrorAction SilentlyContinue).Source
    $ffmpeg = Split-Path -Parent (Get-Command ffmpeg -ErrorAction SilentlyContinue).Source
    $env:PATH = $node + ';' + $ffmpeg + ';' + $env:PATH
    $atlasIndex = EnsureBuild $AtlasRoot '知识库'
    $brainIndex = EnsureBuild $BrainRoot '神经元'
    $atlasReady = Health 'atlas'
    $brainReady = Health 'brain'
    if ($CheckOnly -and (-not $atlasReady -or -not $brainReady)) { throw '有本机服务尚未运行；检查模式不会启动服务。' }
    if (-not $brainReady) {
        Status '准备本机模型和图数据库…'
        & (Join-Path $BrainRoot 'scripts\start-models.ps1') *> (Join-Path $runtime ($runId + '-models.log'))
        & (Join-Path $BrainRoot 'scripts\start-neo4j.ps1') *> (Join-Path $runtime ($runId + '-neo4j.log'))
        if (-not (PortBusy 8001)) {
            Status '启动神经元知识库…'
            StartApi $BrainRoot 'brain.api:app' 8001 'brain'
        }
        WaitHealth 'brain'
    }
    try {
        & (Join-Path $AtlasRoot 'scripts\start-reflection-model.ps1') -AtlasRoot $AtlasRoot -BrainRoot $BrainRoot -CheckOnly:$CheckOnly *> (Join-Path $runtime ($runId + '-reflection-model.log'))
    } catch { Status '深入学习模型暂未就绪；可继续查看资料，后台稍后重试。' }
    if (-not $atlasReady) {
        Status '启动采集与知识服务…'
        if (-not (Health 'atlas')) { StartApi $AtlasRoot 'app.main:app' 8000 'atlas' }
        WaitHealth 'atlas'
    }
    $feishuConfig = Join-Path $AtlasRoot 'runtime\feishu-bridge.json'
    if (-not $CheckOnly -and (Test-Path -LiteralPath $feishuConfig)) {
        try {
            $feishu = Get-Content -LiteralPath $feishuConfig -Raw -Encoding utf8 | ConvertFrom-Json
            if ($feishu.enabled -eq $true) {
                Status '连接飞书学习收件箱…'
                $bridge = Join-Path $AtlasRoot 'scripts\feishu-bridge.py'
                Start-Process -FilePath (Join-Path $AtlasRoot '.venv\Scripts\python.exe') -ArgumentList @('"' + $bridge + '"') -WorkingDirectory $AtlasRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtime ($runId + '-feishu.out.log')) -RedirectStandardError (Join-Path $runtime ($runId + '-feishu.err.log')) | Out-Null
            }
        } catch { Status '飞书连接未启动，知识库可继续使用；请检查连接配置。' }
    }
    Status '核对最新界面资源…'
    $atlasBuild = VerifyBuild $atlasIndex 'http://127.0.0.1:8000/learning' '/'
    $brainBuild = VerifyBuild $brainIndex 'http://127.0.0.1:8001/panel/' '/panel/'
    $revision = (Get-Item -LiteralPath $brainIndex).LastWriteTimeUtc.Ticks
    $result = @{ ready = $true; checked_at = [DateTime]::UtcNow.ToString('o'); started_process_ids = $started.ToArray(); atlas = $atlasBuild; brain = $brainBuild; brain_url = "http://127.0.0.1:8001/panel/?dataset=creator_atlas&desktop_build=$revision"; atlas_url = 'http://127.0.0.1:8000/learning' }
    $result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $runtime 'last-check.json') -Encoding utf8
    Status '知识库已就绪，已有学习任务继续运行。'
    exit 0
} catch {
    @{ ready = $false; checked_at = [DateTime]::UtcNow.ToString('o'); error = $_.Exception.Message; started_process_ids = $started.ToArray() } | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $runtime 'last-check.json') -Encoding utf8
    Status ('启动未完成：' + $_.Exception.Message)
    exit 1
} finally {
    if ($startupAcquired) { $startupGate.ReleaseMutex() }
    $startupGate.Dispose()
}
