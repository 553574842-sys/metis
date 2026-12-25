$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $taskRoot
& .\.venv\Scripts\python.exe scripts/manage.py backup
if ($LASTEXITCODE -ne 0) { throw '备份失败，请检查后台通知。' }
