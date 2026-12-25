param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$')]
    [string]$Repository,
    [datetime]$DailyAt = '23:30'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$pythonw = Join-Path $projectRoot '.venv\Scripts\pythonw.exe'
$syncScript = Join-Path $PSScriptRoot 'sync-metis-knowledge.py'
$taskName = 'MetisKnowledgeSync'

# Establish the first GitHub snapshot before scheduling subsequent runs.
& $python -X utf8 $syncScript --github $Repository
if ($LASTEXITCODE -ne 0) { throw 'Metis knowledge sync failed. No scheduled task was registered.' }

$action = New-ScheduledTaskAction -Execute $pythonw -WorkingDirectory $projectRoot `
    -Argument ('-X utf8 "{0}" --github {1}' -f $syncScript, $Repository)
$trigger = New-ScheduledTaskTrigger -Daily -At $DailyAt
$options = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 15)
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $options `
    -Principal $principal -Description 'Sync Metis knowledge to a private GitHub repository.' -Force | Out-Null
Get-ScheduledTaskInfo -TaskName $taskName | Select-Object TaskName, NextRunTime, LastTaskResult
