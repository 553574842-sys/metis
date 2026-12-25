param([Parameter(Mandatory=$true)][string]$Source, [Parameter(Mandatory=$true)][string]$Target, [Parameter(Mandatory=$true)][string]$DatabaseUrl)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $taskRoot
& .\.venv\Scripts\python.exe scripts/manage.py restore --source $Source --target $Target --database-url $DatabaseUrl
if ($LASTEXITCODE -ne 0) { throw '恢复失败，原数据库与原素材未覆盖。' }
