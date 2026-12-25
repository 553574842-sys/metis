param([Parameter(Mandatory)][string]$AtlasRoot, [Parameter(Mandatory)][string]$BrainRoot, [switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $AtlasRoot
try {
    $configText = & (Join-Path $AtlasRoot '.venv\Scripts\python.exe') -c "import sys,json;sys.path.insert(0,'backend');from app.config import settings;print(json.dumps({'enabled':settings.reflection_enabled,'provider':settings.reflection_provider,'model':settings.reflection_text_model,'url':settings.reflection_base_url}))"
    if ($LASTEXITCODE -ne 0) { throw '无法读取深入学习配置。' }
    $config = $configText | ConvertFrom-Json
    if (-not $config.enabled -or $config.provider -ne 'local') { return }
    if ($config.url.TrimEnd('/') -ne 'http://127.0.0.1:1234/v1') { return }
    $cli = Join-Path $BrainRoot '.runtime\LM Studio\resources\app\.webpack\lms.exe'
    $loaded = @(& $cli ps --json | ConvertFrom-Json)
    $current = $loaded | Where-Object identifier -eq $config.model
    if ($current -and $current.modelKey -ne 'existing-model') { throw '深入学习模型别名由其他模型占用。' }
    if (-not $current) {
        if ($CheckOnly) { throw '深入学习模型尚未加载。' }
        & $cli load existing-model --identifier $config.model --context-length 8192 --gpu max --parallel 1 --no-speculative-draft-mtp --yes
        if ($LASTEXITCODE -ne 0) { throw '深入学习模型加载失败；现有脑图模型保持运行。' }
    }
} finally { Pop-Location }
