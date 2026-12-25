param([string]$ExePath = (Join-Path ([Environment]::GetFolderPath('Desktop')) '神经元知识库.exe'))
$ErrorActionPreference = 'Stop'
$taskExe = (Resolve-Path -LiteralPath $ExePath).Path
$taskStartup = [Environment]::GetFolderPath('Startup')
$taskShortcutPath = Join-Path $taskStartup '神经元知识库后台.lnk'
$taskShell = New-Object -ComObject WScript.Shell
$taskShortcut = $taskShell.CreateShortcut($taskShortcutPath)
$taskShortcut.TargetPath = $taskExe
$taskShortcut.Arguments = '--background'
$taskShortcut.WorkingDirectory = Split-Path -Parent $taskExe
$taskShortcut.WindowStyle = 7
$taskShortcut.Description = '登录 Windows 后准备知识库，后台服务退出时自动恢复。'
$taskShortcut.Save()
[Runtime.InteropServices.Marshal]::ReleaseComObject($taskShell) | Out-Null
[pscustomobject]@{ shortcut = $taskShortcutPath; executable = $taskExe; arguments = '--background' } | ConvertTo-Json -Compress
