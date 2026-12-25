$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $taskRoot
& .\.venv\Scripts\python.exe -m pytest backend/tests --junitxml=docs/backend-tests.xml
if ($LASTEXITCODE -ne 0) { throw '后端测试失败' }
Push-Location frontend
try { npm.cmd run test -- --reporter=json --outputFile=../docs/frontend-tests.json; if ($LASTEXITCODE -ne 0) { throw '前端测试失败' }; npm.cmd run build; if ($LASTEXITCODE -ne 0) { throw '前端构建失败' } } finally { Pop-Location }
& .\.venv\Scripts\python.exe scripts/test-report.py
Write-Output 'Mock 测试与构建通过；真实平台、云端消费、Tailscale 与异盘备份未由此验证。'
