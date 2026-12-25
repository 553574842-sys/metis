# API v1

基础地址：`/api/v1`。除 `/health/live`、`/auth/login` 与受本机访问检查保护的 `/auth/local` 外所有接口均需认证。自动生成完整契约在 `openapi.json`；建立会话后可访问 `/api/v1/openapi.json`。

## 浏览器与 Agent 认证

本机启用 `LOCAL_PASSWORDLESS=true` 时，网页自动 POST `/auth/local` 建立 HttpOnly 会话与 CSRF Cookie，不要求输入密码。此入口只接受直接回环连接、回环 Host 和同源请求；远程地址、转发头及 Agent Bearer 不能使用。免密生成的 `local_session` 也仅能从本机直接使用。

`POST /auth/login` 接收 `{ "password": "本机初始化密码" }`；设置 HttpOnly 会话 Cookie 与 CSRF Cookie。所有修改请求带 `X-CSRF-Token`。`GET /auth/me` 查询当前作用域；`POST /auth/logout` 撤销会话。

后台 `POST /system/api-keys` 接收 `{ "name": "个人助手" }`，仅首次返回 Key。Agent 通过 `Authorization: Bearer YOUR_API_KEY` 使用。Key 可读作品、账号、报告及检索知识，可 POST 问答 / 比较；不允许触发采集、导入、修改账号、读取系统机密或新建 Key。`POST /system/api-keys/{id}/revoke` 后立刻拒绝访问。

## 核心接口

| 操作 | 接口 |
|---|---|
| 总览 | GET `/overview` |
| 添加 / 列账号 | POST / GET `/creators` |
| CSV / 文本导入 | POST `/creators/import`，JSON `{ "text": "platform,profile_url,..." }` |
| 账号详情 | GET `/creators/{id}` |
| 停止 / 恢复 / 扫描 | POST `/creators/{id}/stop`、`/resume`、`/scan?scan_type=history` |
| 扫描游标记录 | GET `/creators/{id}/scans` |
| 作品列表 | GET `/works?q=&creator_id=&platform=&state=&date_from=&date_to=&limit=30&offset=0` |
| 作品详情 | GET `/works/{id}` |
| 人工导入 | POST `/works/import`，multipart：`platform,title,body_text,original_url,rights_statement,creator_id,platform_work_id,files` |
| 已保存资料重分析 | POST `/works/{id}/reanalyze` |
| 受保护素材 | GET `/assets/{id}` |
| 混合检索 | GET `/knowledge/search?q=RAG&platform=&creator_id=&date_from=&date_to=&topic=&limit=20&offset=0` |
| 知识证据 | GET `/knowledge/items/{id}` |
| 问答 | POST `/knowledge/ask`：`question,filters` |
| 比较 | POST `/knowledge/compare`：`question,creator_ids,filters` |
| 关联 | GET `/knowledge/relations?item_id=` |
| 日报 | GET `/reports/daily`、`/reports/daily/{YYYY-MM-DD}` |
| 生成 / 更新日报 | POST `/reports/daily/{YYYY-MM-DD}/generate` |
| 运维 | GET `/system/health`、`/jobs`、`/alerts`、`/storage`、`/backups`、`/adapters` |
| 作业尝试记录 | GET `/system/jobs/{id}/attempts` |
| 告警已读 / 解决 | POST `/system/alerts/{id}/read?resolve=true` |
| 执行备份 | POST `/system/backups`，目标使用配置，接口不接受任意文件路径 |

问答 filters 支持 `platforms,creator_ids,date_from,date_to,topic`。知识返回 `knowledge_item_id,work_id,creator,platform,source_url,evidence_excerpt,relevance,source_mode,analysis_mode,claim_kind`。问答没有证据时 `status=insufficient_evidence`，Mock 输出 `status=mock`。无来源的人工导入显示来源待补充，不伪造 URL。

失败格式：`{ "error": { "code": "错误码", "message": "脱敏错误", "retryable": false, "request_id": "UUID" } }`。后台 API、素材 URL、失败响应不返回磁盘绝对路径或密钥。

## 手机收件箱

独立前缀 `/api/inbox`，配对后仅限收件权限，不能用手机凭据调用管理员 API。Cookie 为 `atlas_inbox`（HttpOnly），写操作须带同源 Origin 和 `atlas_inbox_csrf` Cookie 对应的 `X-CSRF-Token`。远程访问仅接受配置的私有 HTTPS 主机，所有 API 响应禁止缓存。

| 功能 | 路径 |
| --- | --- |
| 一次性配对 | POST `/api/inbox/pair`，JSON `{ "code": "8位数字", "name": "我的 iPhone" }`；限速且配对码只用一次 |
| 当前连接 | GET `/api/inbox/me` |
| 提交作品 | POST `/api/inbox/submissions`，JSON `{ "share_text": "抖音链接或完整分享文案" }`；已有作品不重复解析 |
| 收件记录 | GET `/api/inbox/submissions?offset=0`，每页 20 条 |
| 进度与知识 | GET `/api/inbox/submissions/{work_id}`，只显示当前成功解析版本的知识 |
| 断开本机配对 | POST `/api/inbox/disconnect` |

配对管理仅允许电脑直接本地访问并持有管理员会话：POST `/api/v1/inbox/pairings` 生成 10 分钟一次性配对码，GET `/api/v1/inbox/devices` 查看连接地址与设备，POST `/api/v1/inbox/devices/{id}/revoke` 撤销设备。普通 Agent API Key 和手机凭据均无配对管理权限。
