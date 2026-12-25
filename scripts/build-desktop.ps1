param(
    [Parameter(Mandatory)][string]$BrainRoot
)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $compiler)) { throw '缺少本机 .NET Framework C# 编译器。' }
$build = Join-Path $taskRoot 'desktop\build'
$output = Join-Path $taskRoot 'dist'
New-Item -ItemType Directory -Path $build, $output -Force | Out-Null
$paths = Join-Path $build 'paths.txt'
@($taskRoot, $BrainRoot, (Get-Command pwsh).Source) | Set-Content -LiteralPath $paths -Encoding utf8NoBOM
$exe = Join-Path $output '神经元知识库.exe'
$framework = Split-Path -Parent $compiler
$sdkVersion = '1.0.4258.31'
$sdk = Join-Path $taskRoot ('desktop\packages\Microsoft.Web.WebView2.' + $sdkVersion)
if (-not (Test-Path -LiteralPath (Join-Path $sdk 'lib\net462\Microsoft.Web.WebView2.Core.dll'))) {
    throw '缺少 WebView2 SDK。请从 NuGet 官方下载并验证 Microsoft.Web.WebView2 1.0.4258.31，再解压到 desktop/packages。'
}
$arguments = @('/nologo', '/target:winexe', '/platform:x64', '/optimize+', '/codepage:65001',
    ('/win32manifest:' + (Join-Path $taskRoot 'desktop\app.manifest')),
    ('/out:' + $exe), ('/reference:' + (Join-Path $framework 'System.Windows.Forms.dll')),
    ('/reference:' + (Join-Path $framework 'System.Drawing.dll')),
    ('/reference:' + (Join-Path $framework 'System.Web.Extensions.dll')),
    ('/reference:' + (Join-Path $sdk 'lib\net462\Microsoft.Web.WebView2.Core.dll')),
    ('/reference:' + (Join-Path $sdk 'lib\net462\Microsoft.Web.WebView2.WinForms.dll')),
    ('/resource:' + (Join-Path $sdk 'lib\net462\Microsoft.Web.WebView2.Core.dll') + ',Microsoft.Web.WebView2.Core'),
    ('/resource:' + (Join-Path $sdk 'lib\net462\Microsoft.Web.WebView2.WinForms.dll') + ',Microsoft.Web.WebView2.WinForms'),
    ('/resource:' + (Join-Path $sdk 'runtimes\win-x64\native\WebView2Loader.dll') + ',CreatorAtlas.WebView2Loader'),
    ('/resource:' + (Join-Path $taskRoot 'scripts\desktop-bootstrap.ps1') + ',CreatorAtlas.Bootstrap'),
    ('/resource:' + $paths + ',CreatorAtlas.Paths'), (Join-Path $taskRoot 'desktop\Launcher.cs'),
    (Join-Path $taskRoot 'desktop\DesktopWindow.cs'), (Join-Path $taskRoot 'desktop\CustomChrome.cs'),
    (Join-Path $taskRoot 'desktop\BackgroundServices.cs'))
& $compiler @arguments
if ($LASTEXITCODE -ne 0) { throw 'EXE 编译失败。' }
[PSCustomObject]@{ exe = $exe; bytes = (Get-Item -LiteralPath $exe).Length; sha256 = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash } | ConvertTo-Json -Compress
