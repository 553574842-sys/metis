# Metis 多平台抓取学习接入规划

| 属性 | 内容 |
|---|---|
| 文档类型 | 设计规划。P0 底座与 P1 播客另开实现 PR；本文按 2027-01-01 开源调研更新为免费方案 |
| 日期 | 2027-01-01 |
| 范围 | 在现有抖音 / 小红书抓取学习之上，规划 YouTube、B站、X/Twitter、Instagram、TikTok、微信公众号、小宇宙、Apple Podcasts、Reddit |
| 代码基线 | `main` 当前提交；对照 2026-11-28「Clarify unimplemented Xiaohongshu platform access」 |
| 产品约束 | 沿用 PRD：私人知识库、不采集评论与互动指标、不绕过登录/验证码/封禁、解析成功后删除原视频、来源链接长期保留 |

本文先核对现有抖音 / 小红书链路实际能做什么，再提出共享适配器，最后给出九个平台的接入方案、分期顺序和界面改动。价格、配额与条款以 2026 年底至 2027 年初公开文档为准，接入前需再核一次。

---

## 1. 结论摘要

1. **小红书并非仍停留在 11 月 28 日的「未实现」。** 当天 README 写明：站内搜索、真实账号作品抓取、链接自动采集都没有可用接入。之后 `feat/xhs-browser-collector` 实现了本机浏览器采集，并于 2026-12-26 随工作台改版进入 `main`。当前代码已有登录、主页扫描、图文/视频详情、媒体下载、贴链接采集、收藏/专辑同步和 MCP。**站内搜索仍未实现。** 默认配置仍是 Mock；真实采集要打开 `ADAPTER_XHS_MODE=browser` 与 `PLATFORM_REQUESTS_ENABLED`。仓库内测试以契约和夹具为主，不能代替本轮实机复验。
2. **抖音真实采集已落地，但能力不对称。** 本机浏览器可扫主页、取详情、下媒体；官方 CLI 可同步**当前授权账号自己的收藏**并优先取文本。2026-12-05 记录显示，他人视频的官方文本后来返回「只能查自己的视频」，系统记为 `CLI_TEXT_OWN_ONLY` 并回退媒体采集。夜间限量批次只接受抖音。
3. **现有 `PlatformAdapter` 协议可以复用，调度却是双平台硬编码。** `adapter_for()` 非抖音即小红书；链接采集、人工导入、媒体域名白名单、设置页、收件箱来源链接都按这两个平台写死。新增平台前必须先做注册表重构，并补上 `audio` 内容类型。
4. **只使用免费路径，并复用许可证宽松的开源项目。** 不接入付费 API，包括 X 按量计费接口。随仓库捆绑的依赖只用 Unlicense、MIT、BSD、ISC 一类宽松许可证；不捆绑 GPL/AGPL 项目（gallery-dl、yutto、Bili23、RSSHub）。已停止维护或收到律师函的项目不采用：MediaCrawler、bilibili-api、bilibili-API-collect、BBDown、snscrape、twikit。
5. **负责人已决定：** B站、TikTok、Instagram、Reddit 使用与抖音相同的本机浏览器会话。项目独立登录，不逆向签名，遇到验证码或验证页即停止，不采集评论。负责人接受相应平台条款风险。
6. **建议顺序：** P0 注册表与音频管线 → P1 Apple Podcasts 与小宇宙 → 其后按免费开源包装接入 YouTube、B站、TikTok、Instagram、X、Reddit、公众号单篇。

---

## 2. 现有链路：端到端实际能力

### 2.1 2026-11-28 说明与今日代码的差距

2026-11-28 提交只改了 README，没有改采集代码。当时的表述是准确的：模拟测试只覆盖本机流程，真实小红书抓取没有可用接入。

当前 `main` 已包含后续实现，README 也改成「已实现本机浏览器采集」。因此评估现状必须以代码为准，不能沿用 11 月 28 日的 README 句子。`docs/ADAPTER_CAPABILITIES.md` 前半仍保留更早的 `not_tested` 记录，后半才写到抖音浏览器实测；小红书浏览器能力没有同步进该文档，文档落后于代码。

### 2.2 适配器形状

`backend/app/adapters.py` 定义 `PlatformAdapter` 协议：

| 方法 | 作用 |
|---|---|
| `validate_creator` | 校验主页并解析平台、创作者 ID、规范化 URL |
| `list_creator_works` | 按游标分页列出作品 ID |
| `fetch_work_detail` | 取标题、正文、话题、类型、发布时间 |
| `obtain_authorized_media` | 返回媒体地址列表，供下载器使用 |
| `normalize_source_url` | 把分享文案解析成作品 ID |
| `classify_error` | 把异常收成稳定错误码 |

实现分层：

- `MockAdapter`：`example.invalid/mock/{douyin\|xiaohongshu}/...` 虚构分页与正文。
- `RestrictedAdapter`：真实模式但未启用时抛 `ACCESS_NOT_CONFIGURED`。
- `DouyinAdapter` / `XiaohongshuAdapter`：开关打开且 mode 为 `browser` 时，转给 `BrowserDouyinAdapter` / `BrowserXhsAdapter`。
- `adapter_for(platform)`：`mode == mock` 用 Mock；否则抖音走抖音适配器，**其余一律走小红书适配器**。

`parse_profile()` 只识别抖音 `/user/`、小红书 `/user/profile/`、收藏页 `?tab=fav`、专辑 `/board/<id>`，以及 Mock 主页。其它域名直接报错。

内容入库前经过 `content_whitelist`，只保留平台、作品 ID、原文链接、标题、正文、话题、发布时间、内容类型、作者。评论、点赞、播放量在进入数据库和模型前丢弃。

### 2.3 抖音：已实现与边界

**浏览器采集（`backend/app/douyin.py` + `scripts/douyin-browser.cjs`）**

- 独立 Playwright 会话，登录脚本 `scripts/douyin-login.cjs` 打开有头 Edge/Chrome，检测到 `sessionid` 后把 storage state 存到 `runtime/douyin-session.json`。不读取用户日常浏览器配置。
- 采集进程默认无头；拦截评论/弹幕类路径；只接受 `douyin.com` 及其子域的正常页面响应。
- 支持 `list`（创作者作品分页）和 `detail`（单条视频或图文）。
- 短链 `v.douyin.com` 由服务端有限次跟随跳转，校验最终路径中的作品 ID。
- 媒体下载不转发浏览器 Cookie；只允许抖音 CDN 域名和公网地址。

**官方 CLI（`backend/app/douyin_cli.py`）**

- 扫码授权后读取当前账号收藏，每轮最多约 30 条，可继续更早分页。
- `processing_mode=text` 时优先官方文本；文本过短、乱码或接口失败则回退下载与转写。
- 官方文本存为独立证据 `official_text:0`，不覆盖发布文案。
- 不能列出任意作者的全部历史作品，也不能替代原视频下载。他人视频文本权限不稳定。

**其它抖音专用路径**

- 夜间批次 `night_batch.py` 只接受已启用浏览器采集的真实抖音账号，每批最多 10 条视频。
- 作品页有「抖音收藏同步」；设置页可授权 CLI。
- 手机收件箱与飞书学习技能目前只接受抖音链接；收件箱回写来源时把作品 ID 拼成抖音 URL。

文档记载的实测范围：单条公开视频取流并完成转写/入库；登录后主页分页可续扫。游客历史分页、图文端到端、容器多进程、登录长期有效性仍标为未充分验证。授权字段在能力矩阵里继续是 `not_tested`：网页可访问不等于官方 API 授权。

### 2.4 小红书：已实现与仍缺

**已在 `main` 的代码路径**

| 能力 | 实现位置 | 状态 |
|---|---|---|
| 项目独立登录会话 | `scripts/xhs-login.cjs`，以 `/api/sns/web/v2/user/me` 的 `guest === false` 确认登录 | 已实现；游客也会拿到 `web_session`，不能只看 Cookie 是否存在 |
| 创作者主页扫描与分页 | `xhs-browser.cjs` 的 `list`，首页来自页面 hydration，后续页来自滚动触发的 `user_posted` | 已实现 |
| 笔记详情 | `detail`；详情页要 `xsec_token`，token 只复用列表响应或用户分享链接里的值 | 已实现；缺 token 时报 `XHS_NOTE_TOKEN_MISSING` |
| 图文原图 / 视频地址 | 详情归一化后交给 `downloads.capture_media` | 已实现；CDN 含 `xhscdn.com` |
| 贴链接采集 | `pipeline.enqueue_link_capture` 识别 `xiaohongshu.com` / `xhslink.com` | 已实现 |
| 自己的收藏与专辑 | `collect` / `board` / `boards`；`xhs_favorites.py` 与作品页「小红书收藏同步」 | 已实现 |
| 会话检查 | `GET /api/v1/xhs/session` | 已实现 |
| MCP | `scripts/xhs-mcp.cjs`：登录状态、专辑、扫描、贴链接、详情、知识检索、问答 | 已实现；采集仍由本机 Metis 执行 |
| 有头采集 | 无头会触发风控（脚本注释写明错误 300012），默认有头 | 已实现 |
| 站内搜索 | 无 | **未实现** |
| 默认开启真实采集 | `.env.example` 仍为 `ADAPTER_XHS_MODE=mock` | 默认关闭 |

登录与采集都要求用户在弹出的浏览器里完成。遇到验证、限流、空响应、结构变化时停止，不把失败写成成功。评论和弹幕请求被拦截。

测试：`backend/tests/test_xhs.py`、`test_xhs_favorites.py`、`scripts/xhs-browser.test.cjs`、`xhs-mcp.test.cjs` 覆盖解析、开关、token 缓存和 MCP 契约。这些测试不访问真实小红书。README 写「已完成真实平台初步验证」，本规划未重新做实机抓取，接入新平台前应把小红书实机结果补进 `ADAPTER_CAPABILITIES.md`。

### 2.5 采集之后：归一化、存储、解析、检索、界面

真实作品进入同一条管线，与平台无关的部分已经存在：

```text
添加主页 / 贴链接 / 收藏同步 / 人工导入
        ↓
scan 或 capture 作业
        ↓
适配器取详情 → 白名单字段写入 works
        ↓
downloads 下载图片或临时视频（Mock 用本地生成素材）
        ↓
analyze：视频抽音轨 ASR、抽关键帧；图片 OCR 与视觉描述
        ↓
结构化知识 + 原文摘录校验 → knowledge_items + embeddings
        ↓
作品页、知识检索、问答、日报；视频可再走技能库 / 爆款拆解
```

要点：

- 作品状态仍是待采集、采集中、待解析、解析中、已完成、失败待重试。
- 去重键是 `(platform, platform_work_id)`。`platform` 列是 `String(20)`，`xiaohongshu` 已占 11 字符，`apple_podcasts` 为 14，目前还能放下，但新平台标识应预留加宽。
- `content_type` 现用 `video` / `image` / `text`。下载器只接受 video 与 image。播客需要 `audio`：可复用现有「抽音轨 → 按时长切片 → ASR」，但 `prepare_video` 会强制抽关键帧，不能直接套在纯音频上。
- 视频解析成功并入库后删除临时原视频；图片、封面、关键帧长期保留。播客音频应按同一原则：转写成功后删除临时音频，保留 shownotes、封面和转写。
- 字幕：现有管线**没有**独立字幕轨。抖音可选用官方文本；否则一律 ASR。小红书视频同样走 ASR。
- 知识检索按平台、账号、日期过滤。前端 `platformName()` 只认识抖音和小红书，其它值会原样显示。
- 学习队列在作品资料库顶部（`LearningQueue.tsx`）。专题学习记录里的来源链接拼装仍按抖音作品 ID 处理。
- 人工导入只接受 `douyin` 与 `xiaohongshu`。
- 桌面 Electron 打包会带上抖音/小红书登录与采集脚本，以及 Playwright。新平台若走浏览器或 yt-dlp，要同步改 `scripts/build-electron-runtime.py`。
- 技能库（视频技能）只处理 `content_type == video`。播客不应误入视频技能抽取。

### 2.6 登录与设置界面

- `platform_auth.py` 只登记抖音、小红书两个登录脚本。
- `GET /platforms/status` 固定返回这两个平台。
- 设置页「平台」卡片写死浏览器通道和「启用采集」开关；抖音额外有收藏 CLI 授权。
- 总览页 `PlatformAuthGuide` 在未登录时提示登录小红书、抖音，以及抖音收藏授权。
- 点击登录会把对应 adapter mode 设为 `browser` 并打开 `PLATFORM_REQUESTS_ENABLED`。

### 2.7 能力对照

| 项目 | 抖音 | 小红书 |
|---|---|---|
| Mock 全链路 | 可用 | 可用 |
| 默认真实采集 | 关闭 | 关闭 |
| 本机浏览器主页扫描 | 已实现 | 已实现（11-28 时尚无） |
| 单条链接采集 | 已实现 | 已实现 |
| 图文与视频 | 已实现 | 已实现 |
| 官方文本 | CLI，收藏与自己的视频较稳；他人视频文本不稳定 | 无对等官方接口 |
| 自己的收藏同步 | CLI | 浏览器收藏/专辑 |
| 站内搜索 | 未做 | 未做 |
| 评论/互动 | 按 PRD 不采集 | 同左 |
| 失败策略 | 验证、限流、登录失效即停 | 同左，另有 xsec_token 缺失 |

---

## 3. 共享平台适配器架构

当前协议已经够用，缺的是注册、能力声明和媒体类型。建议在实现任何新平台之前先做这一层，并把抖音、小红书迁进去，行为保持不变。

### 3.1 注册表

用平台 ID 注册，禁止再写 `if platform == 'douyin' else xiaohongshu`。

```text
PlatformSpec
  id, display_name, hosts, url_patterns
  auth_kind: none | api_key | oauth | browser_session | cli
  content_types: text | image | video | audio
  capabilities: lookup, list, detail, media, transcript, link_capture, favorites
  adapter factory
  media_hosts, referer
```

`parse_profile`、`enqueue_link_capture`、人工导入、设置读写、`/platforms/status`、能力矩阵都从注册表生成。未知平台返回明确错误，不得落到小红书适配器。

### 3.2 适配器仍实现同一协议

每个平台一个适配器，内部可以组合多种取数方式，但对管线只暴露协议方法。建议增加可选方法，缺省为空：

- `fetch_transcript(work_ref)`：平台字幕、RSS `podcast:transcript`、官方文本。没有则返回空，由分析阶段 ASR。
- `session_status()`：给设置页显示未配置 / 已登录 / 已过期 / 需人工验证。
- `coverage_note`：列表结束只表示「平台本轮返回末页」，不表示历史完整。现有扫描已使用该语义，新平台沿用。

列表项至少包含 `platform_work_id` 与 `content_type`。详情必须带回可核对的 `original_url`，服务端不拼接未经验证的深链。

### 3.3 取数方式分级

每个平台在能力矩阵里标明实际使用的级别，界面按级别展示，避免把「能打开网页」写成「已获官方授权」。

| 级别 | 含义 | 适用 |
|---|---|---|
| A 官方 API / 公开目录 | 开发者密钥、OAuth、iTunes Lookup、发布者 RSS | YouTube 元数据、X、Reddit、Instagram Business Discovery、Apple Podcasts、小宇宙 RSS |
| B 用户提交的公开链接 | 只取用户给出的单篇/单集，不枚举全站 | 公众号文章、单条视频链接 |
| C 本机普通浏览器会话 | 与现有抖音/小红书相同：项目独立登录、不逆向签名、不破解验证码、评论请求拦截 | B站、TikTok、Instagram、Reddit；公众号单篇在普通 HTTP 被拦时 |
| D 免费开源工具包装 | 适配器只做薄包装。依赖可选、版本固定、许可证记入注册表 | yt-dlp、feedparser、youtube-transcript-api、twscrape、instaloader、TikTok-Api、PRAW |
| E 人工导入 | 用户提供有权使用的文本、图片、音视频 | 所有平台的兜底 |

不使用付费 API，也不使用按次计费的第三方数据接口。GPL/AGPL 工具不作为捆绑依赖。

### 3.4 媒体与音频

- 下载器的域名白名单改为按平台注册，继续拒绝非 HTTPS、内网地址、Cookie 转发和超限文件。
- 新增 `content_type=audio`：保存封面为长期素材；音频进入临时目录；`prepare_audio` 只转码、切片、ASR，不抽关键帧。
- 若 RSS 或平台提供可用逐字稿，写入独立 `WorkTextSource`，分析阶段可跳过 ASR；质量标记为未逐句核对。
- 视频平台若只能合法拿到元数据和简介，允许 `processing_mode=text` 先入库，画面与语音标为未获取，不假装已经看过视频。

### 3.5 作业与失败

继续使用现有扫描游标、租约、10 分钟 / 30 分钟 / 1 小时重试。新增错误码保持稳定，例如 `PLATFORM_API_KEY_MISSING`、`PLATFORM_QUOTA_EXCEEDED`、`PLATFORM_TRANSCRIPT_UNAVAILABLE`、`MEDIA_DOWNLOAD_NOT_PERMITTED`。配额用尽按 `Retry-After` 或次日配额重置等待，不当作普通网络错误连打。

浏览器采集维持单进程串行。官方 API 平台可以与浏览器队列分开，避免一个平台的登录窗口堵住 RSS 拉取。

### 3.6 建议的代码落点（实施阶段，本轮不改）

| 区域 | 改动 |
|---|---|
| `backend/app/adapters.py` | 注册表、通用 URL 识别、能力矩阵按注册表输出 |
| `backend/app/platforms/` | 每平台一个模块；现有 `douyin.py`、`xhs.py` 迁入或挂到注册表 |
| `downloads.py` / `media.py` | 平台 CDN 表；`audio` 下载与 `prepare_audio` |
| `pipeline.py` | 链接识别走注册表；文本模式不再写死抖音官方 CLI |
| `platform_auth.py` / `settings_store.py` | 按 `auth_kind` 分支，而不是两个平台名 |
| `models.py` | 必要时加宽 `platform`；`content_type` 增加 `audio` |
| 前端 | 平台名、图标、筛选、设置卡片、采集框占位符改为读注册表 |
| 收件箱 / 飞书技能 / MCP | 来源链接用作品已保存的 `original_url`，停止按抖音 ID 拼接 |

---

## 4. 九个平台接入方案

共同规则：只走免费路径；不采集评论与互动数；不绕过付费墙、登录墙、验证码；用户指定账号或链接才跟踪；失败显示原因。开源调研核对日期为 2027-01-01。工作量：S 为解析与入库，M 为要接浏览器会话或开源工具并补测试，L 为风控强或覆盖不稳定。

捆绑依赖只接受宽松许可证。yt-dlp 需要 ffmpeg，以及可用的 JS 运行时；桌面版可使用 Electron 自带的 Node。

### 4.1 总表

| 平台 | 推荐方法 | 可得内容 | 认证与费用 | 反爬 / 稳定性 | 许可证与协议 | 工作量 |
|---|---|---|---|---|---|---|
| Apple Podcasts | iTunes Lookup 取 `feedUrl`，再用 feedparser（BSD）或 podcastparser（ISC）解析 RSS | 节目与单集标题、shownotes、封面、enclosure 音频；部分 feed 带 `podcast:transcript`；否则 ASR | 免费，无需登录 | 低。RSS 可能被发布者截断 | 音频版权归节目方 | S |
| 小宇宙 | 公开节目页 `__NEXT_DATA__`（单集、`media.xyzcdn.net` 音频、shownotes）；若有官方 RSS `feed.xyzfm.space` 则优先 RSS | 标题、shownotes、封面、音频。页面和 RSS 都不保证逐字稿，无文稿则 ASR | 免费，无需登录 | 低到中。无 RSS 时以公开页实际给出的单集为准，不把未展示的历史当成已覆盖 | 与播客相同 | S |
| YouTube | yt-dlp（Unlicense，按调研固定 2026.12.12）读取频道列表、视频和字幕。字幕失败时用 youtube-transcript-api（MIT） | 标题、简介、字幕或自动字幕、音视频。无字幕则 ASR | 免费。公开内容通常不必登录 | 中。依赖 yt-dlp 跟进站点变化 | 不使用付费转写接口。YouTube 条款限制自动下载，负责人按私人学习使用并接受该风险 | M |
| Reddit | 本机浏览器会话读取公开 `.json` / RSS，方式同抖音。服务器匿名请求已出现 403/429。可选 PRAW（BSD-2）加免费 script OAuth 应用 | 帖子标题、正文、外链、图片、视频。评论不入库 | 免费。浏览器会话或用户自己的免费 OAuth 应用 | 中。匿名接口会被拦截 | 不走付费或需商务审批的数据合同 | M |
| 微信公众号 | 用户粘贴单篇公开链接，按 jackwener/wechat-article-to-markdown（MIT，Camoufox）的思路读取正文 | 标题、作者、公众号名、时间、正文、图片 | 免费。单篇公开链接 | 中。验证页出现即停止 | 不部署 we-mp-rss。wechat-article-exporter 已于 2026-07-30 停止，历史列表不做 | 单篇 M；按号历史不做 |
| X / Twitter | twscrape（MIT，v0.22.0）读取已登录 Cookie `auth_token` / `ct0`。视频用 yt-dlp | 帖文、作者、时间、图片、视频。无字幕则 ASR | 免费，但需要用户自己的登录 Cookie | 中到高，有封号风险 | 不使用付费 X API | M |
| B站 | 本机浏览器会话，方式同抖音。yt-dlp 可作空间列表和视频的辅助；字幕需要登录 Cookie | 标题、简介、分 P、封面、视频；登录后才可能有字幕。弹幕不采集 | 免费。项目独立登录 | 高。存在 412 / -352 风控，遇到即停止 | 不使用已停更或收到律师函的 bilibili-api、BBDown、yutto、Bili23 | L |
| TikTok | 本机浏览器会话，方式同抖音。yt-dlp 读取用户页、视频和字幕；失败时回退 TikTok-Api（MIT，Playwright） | 描述、封面、字幕、视频。无字幕则 ASR | 免费。项目独立登录 | 高 | 不使用付费接口 | L |
| Instagram | 本机浏览器会话，方式同抖音。yt-dlp 只稳定覆盖单条公开帖；主页提取器当前不可用。可选 instaloader（MIT，4.16.2），需要 `sessionid`，且不稳定 | 说明文字、图片、视频。无字幕则 ASR | 免费。项目独立登录 | 高 | 不使用付费 Graph 配额作为前提 | L |

### 4.2 Apple Podcasts

**做法。** 用户粘贴 `podcasts.apple.com/.../id<数字>` 或 RSS。服务端调用 `https://itunes.apple.com/lookup?id=` 读取 `feedUrl`、节目名、作者、封面。然后拉取该 RSS，用 feedparser 解析，GUID 作为单集身份。Lookup 的最近单集接口只作补充，完整列表以 RSS 为准。

**内容。** `content_type=audio`。shownotes 进 `body_text`。若存在 `podcast:transcript`，下载 VTT/SRT/纯文本并作为官方文本；否则下载 enclosure，切片 ASR。封面长期保存。不抓听众评论。

**增量。** 每 24 小时重拉 RSS，只处理新 GUID。发布者删减 feed 时，不把「feed 里消失」解释为需要回源重爬。

**风险。** 低。注意 Lookup 频率、RSS 体积和音频域名跳转，下载仍走公网 HTTPS 校验。单集超过现有 4 小时上限时，沿用「需分段后手动导入」。

### 4.3 小宇宙

**做法。** 用户粘贴 `xiaoyuzhoufm.com/podcast/<id>`、单集页或 `feed.xyzfm.space` RSS。有官方 RSS 时与 Apple Podcasts 共用解析。没有 RSS 时读取公开节目页的 `__NEXT_DATA__`，取出单集、shownotes 和 `media.xyzcdn.net` 音频地址。页面没有给出的历史不补爬。

**内容。** 音频、标题、shownotes、封面。对外 RSS 的 shownotes 可能被截断，详情里保留「简介可能不完整」。小宇宙页面上的文稿若需额外打开单集页，放到第二步，且只处理用户已订阅的节目，频率要低。无文稿则 ASR。

**不要做的。** 不调用创作者后台的未授权列表接口；不把第三方「小宇宙转 RSS」公共服务当作必选依赖。

### 4.4 YouTube

**做法。** 用 yt-dlp 读取用户指定频道的上传列表和单条视频，并尽量取得字幕。字幕不可用时再试 youtube-transcript-api。仍没有文本时，下载音频走现有 ASR。yt-dlp 作为可选依赖，版本固定，许可证为 Unlicense。需要 ffmpeg；部分解析需要 JS 运行时。

**不做的。** 不接付费转写。不把直播中的内容入库。失败时保留链接，允许人工导入。

### 4.5 Reddit

**做法。** 用户指定 subreddit 或用户主页。本机独立浏览器会话打开公开列表，读取页面给出的 `.json` 或 RSS。服务器直接匿名请求在调研中返回 403/429，因此不把匿名 HTTP 当作主路径。可选 PRAW，使用用户自己申请的免费 script 应用。

**内容。** 标题、正文、外链、图片和 Reddit 视频。评论不请求。

### 4.6 微信公众号

**自己的账号。** 若用户运营已认证公众号，可用官方「已发布列表 / 文章详情」导入自己的文章。个人主体与未认证账号的相关接口权限已收回，不能作为通用方案。该路径读不到别人的号。

**他人文章。** 用户粘贴 `https://mp.weixin.qq.com/s/...` 短链。按 wechat-article-to-markdown 的公开文章读取思路取得标题、公众号名、时间和正文。遇到验证、已删除、仅粉丝可见或付费即停止。不破解验证码。

**账号历史。** 免费条件下不可行。wechat-article-exporter 已停止维护，不部署 we-mp-rss。用户可批量粘贴文章链接。

**图片。** 微信图片有防盗链。下载失败时保留正文，图片标为未获取，允许用户补传，不把失败文章标成已完成。

### 4.7 X / Twitter

**做法。** 不使用付费 X API。用 twscrape 读取用户指定账号的帖文，登录态来自用户自己的 Cookie。带视频的帖文再用 yt-dlp 取视频。只收该账号自己发布的帖，不收评论区。互动数丢弃。

**风险。** Cookie 失效或账号受限时停止，并提示重新登录。

### 4.8 B站

**做法。** 与抖音相同：项目独立浏览器登录，读取用户指定 UP 主的公开投稿和单条视频。不逆向签名，不破解验证码。yt-dlp 可作为列表和取流的辅助；字幕在未登录时通常不可用，登录 Cookie 只来自项目会话。遇到 412、-352 或验证页即停止。

多 P 视频用 `bvid` 加分 P 标识区分。不捆绑 yutto、Bili23、BBDown，也不使用已停更的 bilibili-api。

### 4.9 TikTok

**做法。** 与抖音相同的本机浏览器会话，读取用户指定账号和单条视频。yt-dlp 负责用户页、视频和字幕；yt-dlp 失败时再试 TikTok-Api。无字幕则 ASR。国际站与抖音采集器分开实现。

### 4.10 Instagram

**做法。** 与抖音相同的本机浏览器会话，读取用户指定主页和单条公开帖。yt-dlp 目前只适合单条帖子，主页列表以浏览器会话为准。instaloader 仅作可选补充，需要用户会话，且可能失效。

---

## 5. 分期与界面

### 5.1 实施顺序

| 阶段 | 内容 | 完成标准 |
|---|---|---|
| P0 底座 | 平台注册表；去掉「非抖音即小红书」；`audio` 类型与 `prepare_audio`；下载域名按平台注册；前端平台名/筛选改为注册表；来源链接改用已存 URL | 抖音、小红书回归通过；未知平台被拒绝而不是误走小红书 |
| P1 播客 | Apple Podcasts（Lookup + RSS）与小宇宙（公开页或 RSS）；设置卡片无需登录 | 能添加节目、增量更新、下载音频、有逐字稿则直接使用，否则 ASR |
| P2 免费视频源 | YouTube：yt-dlp 与字幕回退 | 频道可扫描，字幕或 ASR 能入库 |
| P3 浏览器会话 | B站、TikTok、Instagram、Reddit，方式同抖音 | 独立登录、验证即停、不采评论 |
| P4 其余免费路径 | X 用 twscrape；公众号只做用户提交的单篇链接 | 不接付费 API；公众号不做历史列表 |

P1 放在最前，因为公开 RSS 和播客页不需要登录，并能直接进入已有音频管线。

每一期都保留人工导入。新平台在真实样本跑通前，能力矩阵保持 `not_tested` 或 `limited`，不写「已支持全量历史」。

### 5.2 界面改动

**平台选择**

- 添加创作者：根据粘贴的 URL 自动识别平台，并显示平台名；无法识别时列出已启用平台，而不是只提示抖音/小红书格式。
- 作品库、知识库的平台筛选改为注册表中的已启用平台。
- 采集链接框按识别结果显示「将采集：某平台 · 某类型」。
- 人工导入的平台下拉包含全部已登记平台，并允许「其他 / 仅本地资料」。

**授权设置**

设置页按认证类型显示不同卡片，而不是每张卡片都放「登录浏览器」：

| 认证类型 | 界面 |
|---|---|
| 无需登录（Apple Podcasts、小宇宙、YouTube 公开内容） | 启用开关、所用开源工具是否可用、最近一次失败原因 |
| 浏览器会话或用户 Cookie（抖音、小红书、B站、TikTok、Instagram、Reddit、X） | 登录按钮或 Cookie 是否已保存，以及最近一次验证失败 |
| 可选免费 OAuth（Reddit 的 PRAW） | 仅在用户选择时显示，不作为默认前提 |
| 官方 CLI（抖音收藏） | 保持现有二维码授权 |

密钥只存本机，界面只显示是否已设置。未启用的平台不出现在总览的「待登录」清单里。

**分平台状态**

每个平台显示：未启用、待配置、可用、受限、需人工验证、配额用尽、审批中。作品失败原因使用同一套状态，避免只显示「采集失败」。YouTube 文本模式的作品显示「声画未获取」。播客显示「已用逐字稿」或「已 ASR」。

**学习队列**

队列行增加平台图标与内容类型（视频 / 图文 / 文章 / 音频）。音频任务的阶段文案用「转写音频」，不用「转写视频音轨」。

**收件箱与 Agent**

手机收件箱、飞书技能在 P0 之后按注册表接受新平台链接。在对应适配器完成前，新平台链接应明确拒绝并说明原因，避免误送到抖音解析。

### 5.3 验收时要留下的记录

每个平台至少用一条用户有权处理的真实样本，记录：识别、列表或单篇、字段白名单、媒体或「未获取」原因、转写来源、检索能否引用原文、失败是否可理解。Mock 通过不能代替这一步。价格、配额、审批状态写进该平台的验收备注，并注明核对日期。

---

## 6. 明确不在本轮实施的事项

- 不在本规划提交中实现九个平台的采集代码。
- 不接入付费 API，包括 X 按量接口和需商务合同的数据接口。
- 不捆绑 GPL/AGPL 采集器，不采用已停止维护或已被律师函指向停更的项目。
- 不采集评论、弹幕和互动指标。
- 不为绕过验证码、签名或登录限制编写对抗逻辑。
- 不在未完成 P0 前并行铺开多个平台，否则每个平台都会复制一套双平台硬编码。

---

## 7. 参考

- 仓库：`backend/app/adapters.py`、`douyin.py`、`xhs.py`、`pipeline.py`、`downloads.py`、`media.py`、`platform_auth.py`、`docs/ADAPTER_CAPABILITIES.md`、`docs/douyin-cli.md`、README 中的小红书说明。
- 2027-01-01 开源调研：yt-dlp（Unlicense）、youtube-transcript-api（MIT）、twscrape（MIT）、instaloader（MIT）、TikTok-Api（MIT）、feedparser（BSD）、podcastparser（ISC）、PRAW（BSD-2）、wechat-article-to-markdown（MIT）。
- 明确不采用：gallery-dl、yutto、Bili23、RSSHub（GPL/AGPL）；MediaCrawler、bilibili-api、bilibili-API-collect、BBDown、snscrape、twikit、wechat-article-exporter、we-mp-rss。
- Apple iTunes Lookup 与 Podcasting 2.0 `podcast:transcript`。
- 小宇宙公开节目页与 `feed.xyzfm.space` RSS。

## 8. 范围调整：只同步自己的收藏（P5）

账号类平台默认不再扫描他人主页或时间线，以降低封号风险。代码保留，由 `creator_profile_sync_enabled` 控制，默认关闭，界面隐藏添加他人主页。单条作品链接粘贴仍然可用。

| 平台 | 自己的收藏来源 | 说明 |
|---|---|---|
| 抖音 | 官方 CLI 收藏 | 既有能力，作为默认路径 |
| 小红书 | 自己的收藏与专辑 | 既有能力，作为默认路径 |
| YouTube | `:ytfav` 与 `:ytwatchlater` | 需要用户自己的 Cookie 文件 |
| B站 | 自己的收藏夹与稍后再看 | 登录会话加 yt-dlp |
| X | 书签 | twscrape bookmarks |
| Instagram | 保存的帖子 | 登录浏览器；可选 instaloader |
| TikTok | 收藏页 | 以登录浏览器读取可见作品为准，实机稳定性待确认 |
| Reddit | 自己保存的帖子 | `/user/me/saved.json`，可选 PRAW |
| Apple Podcasts / 小宇宙 / 公众号 | 用户指定的节目或单篇链接 | 不涉及账号批量抓取，保持原样 |

每次同步低流量、串行、有间隔。遇到验证、登录失效、风控或限流时停止。
