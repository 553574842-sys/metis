param([switch]$ExerciseRecovery)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$taskExe = Join-Path ([Environment]::GetFolderPath('Desktop')) '神经元知识库.exe'
$taskState = Join-Path $taskRoot 'runtime\desktop-launcher\background-status.json'
$taskReportPath = Join-Path $taskRoot 'outputs\desktop-recovery-20261026\verification.json'

function Ready {
    try {
        $atlas = Invoke-RestMethod 'http://127.0.0.1:8000/health/live' -NoProxy -TimeoutSec 3
        $brain = Invoke-RestMethod 'http://127.0.0.1:8001/health' -NoProxy -TimeoutSec 12
        return $atlas.status -eq 'alive' -and $brain.registry -eq 'ready' -and $brain.model_server -eq 'reachable' -and $brain.neo4j -eq 'ready'
    } catch { return $false }
}
function WaitReady {
    $deadline = [DateTime]::UtcNow.AddSeconds(180)
    while ([DateTime]::UtcNow -lt $deadline) {
        if (Ready) { return }
        Start-Sleep -Seconds 2
    }
    throw '后台未能在限定时间内恢复。'
}
function ServicePids {
    $result = @{}
    foreach ($port in @(8000,8001,7687,1234)) {
        $result["$port"] = (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction Stop | Select-Object -First 1).OwningProcess
    }
    return $result
}
function DataCounts {
    Push-Location -LiteralPath $taskRoot
    try {
        $result = @'
import json, sqlite3
from pathlib import Path
conn=sqlite3.connect(Path('data/atlas.db').resolve().as_uri()+'?mode=ro',uri=True)
print(json.dumps({'running':conn.execute("select count(*) from processing_jobs where state='running'").fetchone()[0], 'works':conn.execute('select count(*) from works').fetchone()[0], 'knowledge':conn.execute('select count(*) from knowledge_items').fetchone()[0]}))
'@ | & (Join-Path $taskRoot '.venv\Scripts\python.exe') -
        if ($LASTEXITCODE -ne 0) { throw '只读数据检查失败。' }
        return $result | ConvertFrom-Json
    } finally { Pop-Location }
}

$taskShell = New-Object -ComObject WScript.Shell
$taskShortcut = $taskShell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Startup')) '神经元知识库后台.lnk'))
if ($taskShortcut.TargetPath -ne $taskExe -or $taskShortcut.Arguments -ne '--background') { throw '登录启动项未指向后台模式。' }
[Runtime.InteropServices.Marshal]::ReleaseComObject($taskShell) | Out-Null
WaitReady
$before = ServicePids
$state = Get-Content -LiteralPath $taskState -Raw | ConvertFrom-Json
$background = Get-CimInstance Win32_Process -Filter "ProcessId = $($state.pid)"
if ($background.ExecutablePath -ne $taskExe -or $background.CommandLine -notmatch '--background') { throw '后台进程身份不符。' }
if (([DateTime]::UtcNow - ([DateTime]$state.seen_at).ToUniversalTime()).TotalSeconds -gt 180) { throw '后台心跳过期。' }
$duplicate = Start-Process -FilePath $taskExe -ArgumentList '--background' -WindowStyle Hidden -PassThru
if (-not $duplicate.WaitForExit(15000) -or $duplicate.ExitCode -ne 0) { throw '重复后台进程没有安全退出。' }
$prepare = Start-Process -FilePath $taskExe -ArgumentList '--prepare-only' -WindowStyle Hidden -PassThru
if (-not $prepare.WaitForExit(60000) -or $prepare.ExitCode -ne 0) { throw '已有服务的再次打开检查失败。' }
$warm = ServicePids
foreach ($port in $before.Keys) { if ($before[$port] -ne $warm[$port]) { throw '再次打开时重启了正常服务。' } }
$counts = DataCounts
$recovered = $false
$skipped = $null
if ($ExerciseRecovery) {
    if ($counts.running) { $skipped = '有正在执行的作业，未进行服务退出测试。' }
    else {
        $owner = Get-CimInstance Win32_Process -Filter "ProcessId = $($warm['8000'])"
        $recorded = [int](Get-Content -LiteralPath (Join-Path $taskRoot 'runtime\server.pid'))
        if ($owner.CommandLine -notmatch 'uvicorn app\.main:app' -or
            ($owner.ProcessId -ne $recorded -and $owner.ParentProcessId -ne $recorded)) { throw '8000 进程不属于启动器记录，未停止。' }
        Stop-Process -Id $owner.ProcessId -ErrorAction Stop
        WaitReady
        $after = ServicePids
        if ($after['8000'] -eq $warm['8000']) { throw '未观察到 API 自动恢复。' }
        foreach ($port in @('8001','7687','1234')) { if ($after[$port] -ne $warm[$port]) { throw '恢复 API 时改变了其他服务。' } }
        $recovered = $true
    }
}
$afterCounts = DataCounts
if ($afterCounts.works -ne $counts.works -or $afterCounts.knowledge -ne $counts.knowledge) { throw '检查期间数据数量发生变化，需要单独核对。' }
$report = @{ checked_at = [DateTime]::UtcNow.ToString('o'); startup_shortcut_verified = $true; background_pid = $state.pid;
    duplicate_background_exits = $true; warm_open_preserves_services = $true; controlled_api_exit_recovered = $recovered;
    recovery_test_skipped = $skipped; data_counts_preserved = $true; service_pids = (ServicePids); actual_windows_reboot_verified = $false }
$report | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $taskReportPath -Encoding utf8
$report | ConvertTo-Json -Depth 4
