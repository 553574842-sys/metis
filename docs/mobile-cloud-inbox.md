# iPhone 随时提交学习任务

部署日期：2026-10-27（香港时间）。

手机入口：<https://203.0.113.10/learn/>。直接 HTTPS 连接云服务器，不依赖 Tailscale、抖音小号或开发者认证。

## 首次设置

1. 在 iPhone Safari 打开手机入口，输入电脑提供的一次性 8 位配对码。
2. 配对后可以粘贴抖音分享文案并点击“加入学习队列”，先验证手机连通。
3. 展开页面底部“配置 iPhone「学习这个视频」快捷指令”，按页面步骤创建快捷指令。专用授权值只在手机页面查看和复制，不发到聊天中。
4. 后续操作是：抖音复制链接 → 运行“学习这个视频” → 查看通知回执。也可将此快捷指令绑定到 iPhone 的轻点背面或支持机型的操作按钮。

页面同时显示最近 10 次提交、电脑后台是否就绪、学习阶段及已有知识摘要。云端摘要可能被截断，完整知识及证据仍保存在电脑知识库。

配对码 30 分钟有效、只能使用一次。设备授权 90 天有效，可由电脑通过 SSH 撤销。浏览器退出只清除浏览器凭据，已复制到快捷指令的授权仍有效。

## 后台行为

- 接收服务开机自启。只有队列写入提交成功后才返回“已收到”；断网或服务失败应重试。
- 电脑离线时只保存链接和队列，电脑后台上线后由现有飞书桥接程序领取任务。
- 复用飞书既有云端队列和本机采集、转写、知识提炼、脑图同步链路；重复原始链接复用既有记录。
- 链接收件无需抖音会话；后续采集仍可能遇到登录、人工验证、内容失效或限流。
- iPhone 快捷指令需要用户首次授权并主动触发。尚未在用户的真实 iPhone 上验证，也未确认抖音当前版本能否直接向系统分享菜单传入链接。

## 运维

源文件：`integrations/mobile-inbox/`。云端只读程序：`/opt/creator-atlas-mobile/`。

服务：`creator-atlas-mobile.service`，监听 `127.0.0.1:8794`，由既有 nginx HTTPS 站点的 `/learn/` 路由转发。其他站点路由保留。

设备授权数据库：`/var/lib/creator-atlas-mobile/devices.db`，只存授权与配对码的哈希。云端原队列：`/root/.openclaw/workspace/.creator-atlas/inbox.db`，未替换。

在服务器生成配对码：

```sh
python3 /opt/creator-atlas-mobile/server.py pair --auth-db /var/lib/creator-atlas-mobile/devices.db
```

撤销所有手机和快捷指令授权（仅在明确需要时运行）：

```sh
python3 /opt/creator-atlas-mobile/server.py revoke-all --auth-db /var/lib/creator-atlas-mobile/devices.db
```

部署脚本先备份原 nginx 配置和 SQLite 队列；备份位于 `/root/.creator-atlas-mobile-backups/`。校验 nginx 和接收服务成功后才启用路由。接收程序因原队列位于 root 私有目录而以 root 运行，systemd 限制写入目录、能力、进程数和内存；没有提供管理命令执行接口。

本地验证：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s integrations/mobile-inbox -p test_server.py -v
```

`verify_live.py` 会生成并使用一个配对码、重启接收服务、重复提交一条已有完成记录并撤销该测试设备；会替换尚未使用的配对码，运行前确认当前没有等待手机输入的配对码。它不会提交新作品或关闭学习后台。

实测证据：`outputs/mobile-inbox-20261027/verification.json`。包括 HTTPS 验证、未授权拒绝、重复消息复用、服务重启后队列与设备授权保留、测试授权撤销以及原队列条数不变。
