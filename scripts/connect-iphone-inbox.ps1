param([switch]$Enable, [ValidateRange(1,65535)][int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$inboxRoot = Split-Path -Parent $PSScriptRoot
$tailscaleCli = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
if (-not (Test-Path -LiteralPath $tailscaleCli)) { throw '请先安装官方 Tailscale Windows 客户端。' }
$statusText = & $tailscaleCli status --json 2>$null
try { $tailState = $statusText | ConvertFrom-Json } catch { throw 'Tailscale 服务尚未就绪，请先启动客户端。' }
if ($tailState.BackendState -ne 'Running') {
    [pscustomobject]@{ready=$false;state=$tailState.BackendState;next='请在电脑 Tailscale 客户端登录，与 iPhone 使用同一个账号。'} | ConvertTo-Json -Compress
    exit 2
}
$dnsName = $tailState.Self.DNSName.TrimEnd('.')
if ($dnsName -notmatch '^[a-z0-9-]+\.[a-z0-9.-]+\.ts\.net$') { throw '没有可核对的 Tailscale HTTPS 地址，请检查 MagicDNS 设置。' }
$baseUrl = 'https://' + $dnsName
$serveText = & $tailscaleCli serve status --json 2>$null
try { $serveState = $serveText | ConvertFrom-Json } catch { throw '无法核对当前 Serve 配置，未修改任何共享服务。' }
if ($serveState.AllowFunnel -and @($serveState.AllowFunnel.PSObject.Properties | Where-Object { $_.Value -eq $true }).Count) {
    throw '当前设备启用了公网 Funnel；学习收件箱要求私有访问，请先核对已有配置。未修改共享服务。'
}
$target = 'http://127.0.0.1:' + $Port
$handler = $null
if ($serveState.TCP) {
    $existingTcp = $serveState.TCP.PSObject.Properties['443']
    if ($existingTcp -and $existingTcp.Value.HTTPS -ne $true) {
        throw '443 已有非 HTTPS 的 Serve 服务，未修改该服务。'
    }
}
if ($serveState.Web) {
    $otherHttps = @($serveState.Web.PSObject.Properties | Where-Object { $_.Name -match ':443$' -and $_.Name -ne ($dnsName + ':443') })
    if ($otherHttps.Count) { throw '443 已有其他主机名的 Serve 服务，未覆盖。' }
    $webEntry = $serveState.Web.PSObject.Properties[$dnsName + ':443']
    if ($webEntry -and $webEntry.Value.Handlers) {
        $handlers = @($webEntry.Value.Handlers.PSObject.Properties)
        if ($handlers.Count -gt 1 -or ($handlers.Count -eq 1 -and ($handlers[0].Name -ne '/' -or $handlers[0].Value.Proxy -ne $target))) {
            throw 'HTTPS 443 已有其他 Serve 路由，未覆盖。请先决定为收件箱使用哪个地址。'
        }
        if ($handlers.Count -eq 1) { $handler = $handlers[0].Value }
    }
}
if ($Enable) {
    if (-not $handler) {
        & $tailscaleCli serve --bg --https=443 $target
        if ($LASTEXITCODE -ne 0) { throw 'Serve 未启用。若客户端要求启用 HTTPS，请完成其官方设置后重试。' }
    }
    $verifyText = & $tailscaleCli serve status --json
    $verifiedServe = $verifyText | ConvertFrom-Json
    if ($verifiedServe.AllowFunnel -and @($verifiedServe.AllowFunnel.PSObject.Properties | Where-Object { $_.Value -eq $true }).Count) {
        throw '核对到公网 Funnel 配置，未写入私有手机连接地址。'
    }
    $verifiedEntry = $verifiedServe.Web.PSObject.Properties[$dnsName + ':443']
    $verifiedHandler = if ($verifiedEntry) { $verifiedEntry.Value.Handlers.PSObject.Properties['/'] } else { $null }
    if (-not $verifiedHandler -or $verifiedHandler.Value.Proxy -ne $target) {
        throw '私有路由未通过核对，未写入手机连接地址。'
    }
    $recordPath = Join-Path $inboxRoot 'runtime\inbox-connection.json'
    @{url=$baseUrl;configured_at=[DateTime]::UtcNow.ToString('o');mode='private-tailscale-serve'} | ConvertTo-Json | Set-Content -LiteralPath $recordPath -Encoding utf8
}
[pscustomobject]@{ready=[bool]($handler -or $Enable);state=$tailState.BackendState;phone_url=($baseUrl+'/inbox');private=$true} | ConvertTo-Json -Compress
