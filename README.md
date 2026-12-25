# Metis · 抖音 / 小红书创作者知识库

Windows x64 用户可以下载便携包，解压后双击 `Metis.cmd`。首次打开使用虚构示例和独立的本机数据目录。见 [Windows 便携版说明](docs/METIS_PORTABLE.md)。

根据 [原始 PRD](docs/PRD.md) 实现的单人私有知识工作台。React / Vite / Tailwind + FastAPI；正式部署使用 PostgreSQL / pgvector、Redis、Celery / Beat 和 FFmpeg。

**当前验证范围：本机 Mock 全链路。** 模拟资料使用 `example.invalid` 来源与虚构账号，并在页面持续标记。真实抖音 / 小红书自动采集尚未验证，生产适配器会如实返回访问待配置；可导入自己有权使用的文字、图片和视频。云端 Provider 代码已实现，但未使用真实凭据或产生 API 费用。Docker、Tailscale、真实异盘 / NAS 备份需要在实际环境验收。

> **小红书能力现状**：已实现与抖音相同路线的本机浏览器采集（创作者主页扫描与分页、图文/视频笔记详情、媒体下载、贴链接采集、收藏夹采集），通过项目独立登录会话访问，不逆向平台签名。已完成真实平台初步验证（登录、扫描、详情与媒体下载）；采集使用有头浏览器窗口，遇到平台验证或限制会停止。启用方式：运行 `node scripts/xhs-login.cjs chrome`（或 msedge）完成登录，在 `.env` 中设置 `ADAPTER_XHS_MODE=browser` 与 `PLATFORM_REQUESTS_ENABLED=true` 后重启。**采集自己的收藏夹**：在「账号管理 → 添加账号」粘贴你的收藏页链接（`…/user/profile/你的ID?tab=fav`）采集全部收藏，或粘贴收藏专辑链接（`…/board/ID`）采集单个收藏夹；`GET /api/v1/xhs/boards` 可列出已登录账号的收藏专辑。站内搜索仍未实现，也可继续手动导入素材。也可通过 MCP Server（`scripts/xhs-mcp.cjs`）在 Claude Code / Codex / Cursor 等 agent 中使用，见下文「在 AI Agent（MCP）中使用」。

## 本机快速启动

需要 Python 3.12+、Node.js 22.12+、FFmpeg。PowerShell 在项目目录运行：

```powershell
.\scripts\init.ps1 -Demo
.\scripts\start.ps1
```

首次安装会下载依赖、构建前端、迁移数据库，再创建 3 个虚构演示账号。浏览器打开 [http://localhost:8000](http://localhost:8000) 或 [http://127.0.0.1:8000](http://127.0.0.1:8000)，本机直接进入工作台，无需输入密码。本机初始化配置在 `.env.local` 设置 `LOCAL_PASSWORDLESS=true`；远程、代理访问和 Agent API 继续认证。`.env` 的管理员密码仅供需要密码登录的访问方式使用；不要分享 `.env`。

若 Python 没有加入 PATH：

```powershell
.\scripts\init.ps1 -Python 'C:\你的Python目录\python.exe' -Demo
```

本机开发启动使用持久化 SQLite 和本地任务执行器，以便没有 Docker 时完成 Mock 演示；这条开发路径不替换 PRD 的 PostgreSQL / pgvector + Redis / Celery 正式技术架构。本机 SQLite 词项哈希向量仅验证检索管线，无法证明真实模型的语义质量。

## 正式 Docker 部署

安装 Docker Desktop 并启用 WSL2 后端，先运行初始化脚本生成 `.env`，然后：

```powershell
docker compose config
docker compose up -d --build
docker compose ps
```

网页默认只绑定 `127.0.0.1:8000`。数据库与 Redis 没有向宿主机发布端口。容器自动运行 Alembic 初始迁移；只运行一个 Beat。所有服务使用重启策略，Windows 登录时自动启动 Docker Desktop 需由使用者在实际设备上设置和验收。

加入演示账号可在页面使用 `fixtures/sample_import.csv`；完整演示种子也可运行：

```powershell
docker compose exec api python /srv/scripts/manage.py demo
```

Compose 使用 `.env` 与容器环境，忽略本机 `.env.local`。不要把本机 SQLite 文件直接当作 PostgreSQL 数据库。两种部署使用独立数据库与相同业务契约。

## 使用流程

1. **账号管理**：指定主页或批量导入名单，扫描历史样例并保存分页进度。停止跟踪需要确认，历史知识完整保留。
2. **作品资料库**：按平台、账号、日期和六种状态筛选；查看正文、原图、关键帧、转写、OCR、解析与失败原因。手动导入要求素材权利声明。
3. **AI 知识中心**：中文分词与向量混合检索；问答、跨账号比较和关联都有原文依据。没有匹配资料时返回证据不足。
4. **每日分析报告**：每天按时区一份主报告，重复生成增加版本；无新增时明确写暂无新增。未完成作品计入覆盖说明。
5. **系统运行监控**：检查服务、重试、平台能力、后台通知、存储、备份；创建与撤销只读 Agent Key。

### 深入学习

启用 `REFLECTION_ENABLED=true`、`REFLECTION_PROVIDER=configured` 后，新的真实作品解析成功会自动排队做二次文字分析，使用现有 `AI_PROVIDER` 和 `AI_TEXT_MODEL`，增加文字模型调用。主题不限；输出包括前提与局限、可迁移规律、竞争解释、未执行的小实验，有实际依据时再联系个人目标。知识详情中的“深入学习”支持给旧资料补学、编辑已确认的背景，以及结合新背景生成新版本。

二次结果独立保存在 `learning_reflections`，原知识和原文逐字保留。结果明确标为待验证的 AI 推论，保留来源与生成时的背景，可被搜索和问答引用；它没有自动联网核实，也不代表实验已经执行。神经元同步单独排队并核验来源。已有旧资料不会因开启开关而全部重跑。部署前执行 `python scripts/manage.py migrate`，正常备份同时保留二次结果和 `data/learning-context.json`。

## 在 AI Agent（MCP）中使用

Metis 自带 MCP Server `scripts/xhs-mcp.cjs`（stdio、零 npm 依赖），把小红书采集和知识库检索暴露成工具，Claude Code、Codex、Cursor 等支持 MCP 的 agent 配一行即可调用：

| 工具 | 作用 |
| --- | --- |
| `xhs_login_status` | 检查项目独立的小红书登录会话是否有效 |
| `xhs_list_boards` | 列出已登录账号的收藏专辑（收藏夹） |
| `xhs_scan_creator` | 采集创作者主页、我的收藏页（`?tab=fav`）或收藏专辑（`/board/<id>`） |
| `xhs_capture_link` | 采集单条笔记链接并入库分析 |
| `xhs_get_detail` | 查看 Metis 作品详情，或实时读取一条笔记的标题、正文与媒体地址 |
| `xhs_search_knowledge` | 在知识库中检索知识条目 |
| `xhs_ask` | 向知识库提问并返回带引用的回答 |

前提：

1. 本机已启动 Metis，默认地址 `http://127.0.0.1:8000`。MCP Server 与小红书浏览器采集脚本随源码提供（先 `.\scripts\init.ps1`，再 `.\scripts\start.ps1`）；`v0.1.0-preview` 便携包不包含这些脚本。
2. `.env.local` 中 `LOCAL_PASSWORDLESS=true`（MCP 默认走本机免密），并已设置 `ADAPTER_XHS_MODE=browser`、`PLATFORM_REQUESTS_ENABLED=true`。
3. 在本机运行一次 `node scripts/xhs-login.cjs chrome`（或 `msedge`），在弹出的有头浏览器窗口里完成小红书登录。平台风控不允许无头登录，这一步需要本人操作，无法由 agent 代劳。

配置（把路径换成你的 Metis 目录，Windows 下建议用正斜杠）：

- **Claude Code**：`claude mcp add metis-xhs -- node D:\path\to\metis\scripts\xhs-mcp.cjs`，或在项目 `.mcp.json` 中：

```json
{"mcpServers": {"metis-xhs": {"command": "node", "args": ["D:/path/to/metis/scripts/xhs-mcp.cjs"], "env": {"METIS_URL": "http://127.0.0.1:8000"}}}}
```

- **Cursor**：把同样的 JSON 写入 `~/.cursor/mcp.json`（或项目 `.cursor/mcp.json`）。
- **Codex**：在 `~/.codex/config.toml` 中：

```toml
[mcp_servers.metis-xhs]
command = "node"
args = ["D:/path/to/metis/scripts/xhs-mcp.cjs"]
env = { METIS_URL = "http://127.0.0.1:8000" }
```

可选环境变量：`METIS_URL`（默认 `http://127.0.0.1:8000`）、`METIS_PASSWORD`（本机免密不可用时填 `.env` 里的管理员密码）。

采集仍由 Metis 服务在你的电脑上以有头浏览器运行，agent 只负责发起任务和读取结果；收藏夹只能读取当前登录账号自己的数据。例如可以对 agent 说：「用 xhs_list_boards 看看我的收藏专辑，再用 xhs_scan_creator 采集『巴黎机位』」。

## 界面设计（Apple HIG）

工作台与收件箱采用 Apple HIG 风格的语义设计令牌（`frontend/src/apple.css`）：SF Pro / 苹方优先字体与 MiSans / HarmonyOS Sans 回退、分组卡片（连续圆角 28、同心嵌套）、语义色与深色/增强对比/减少透明度和减少动态适配、每页一个着色主操作、标准开关、整行可点击作品列表与胶囊按钮。待办与调研记录见 `docs/APPLE_UI_UPGRADE_TODO.md`。

## 爆款拆解（hook-lab）

作品解析完成后，可在“作品与解析资料 → AI 分析”中使用“爆款拆解”（也可调用 `GET/POST /api/v1/works/{id}/hook-lab`）。拆解框架借鉴 [hook-lab](https://github.com/hongfamonvAI/hook-lab)（MIT）：输出 Hook 类型与强度、脚本分段结构、风格标签、2-3 个爆款原因、3 个改写方向，以及每个方向的小红书 / 视频号适配，同时列出分析边界。拆解结果独立保存在 `hook_lab_analyses`，不改写原文和知识条目；默认使用已配置文字模型（Mock 来源使用本地 Mock 拆解，不产生费用），可通过 `HOOK_LAB_ENABLED=false` 关闭。未采集互动数据时不会编造播放、点赞、评论、转发或互动率。小红书收藏/收藏专辑与抖音官方收藏里的新作品在解析完成后会自动排队爆款拆解（`FAVORITES_AUTO_HOOK_LAB=false` 可关闭）；视频作品会把完整语音转写文案写入拆解结果并在面板中展示，图文笔记保存完整正文。作品资料库顶部提供「小红书收藏同步」面板：检查登录会话、读取收藏专辑、一键同步我的收藏或指定专辑、查看最近一次扫描新增数量与拆解进度，并可在界面切换自动拆解开关；作品列表会显示「已拆解 / 拆解中」标记。

## 真实云端 AI

配置 `AI_PROVIDER=openai`、`AI_API_KEY`、`AI_TEXT_MODEL`、`AI_VISION_MODEL`、`AI_ASR_MODEL`、`AI_EMBEDDING_MODEL` 与 `AI_EMBEDDING_DIMENSION`，完成数据传输权限核验后，显式开启 `CLOUD_CALLS_ENABLED=true` 并重启。模型名全部由用户配置，不使用未经验证的默认收费模型。

国内 MiniMax 与本机中文向量的配置、隐藏输入密钥及首次调用步骤见 [MINIMAX_SETUP.md](docs/MINIMAX_SETUP.md)。该路径的配置脚本默认关闭付费调用；MiniMax 云端能力仍需真实 Key 实测。

此开关会授权项目按照配置发送导入资料并调用可能收费的 API。没有自动费用估算或用户确认的月预算。Mock 来源始终使用 Mock Provider，避免把虚构账号内容发到真实云端或当成真实观点。人工导入与自动采集来源分开标记，解析模式也单独显示。

Provider 支持音频转写、关键帧 / 原图 OCR 与视觉描述、结构化知识抽取、Embedding 与带引用回答。长视频音频分成不超过 10 分钟的片段；转写起止位置为片段级，未声称逐词时间戳。关键帧结合固定间隔与镜头变化，参数可配置。输出在身份、Schema、引用归属和原文摘录校验通过后入库。

真实 API 实际权限、输出质量、区域可用性、账单与数据政策**未验收**。实现参考 [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)、[file transcription](https://developers.openai.com/api/docs/guides/speech-to-text) 与 [embeddings](https://developers.openai.com/api/docs/guides/embeddings)。

## 业务保证与边界

- 不获取评论接口；持久化、模型输入与日志使用内容字段白名单，不保存任何互动指标。
- 平台 + 可靠作品 ID 去重；没有 ID 不凭标题合并。来源地址保留用户提供值，缺失时展示来源待补充。
- 24 小时检查时间、扫描游标、作业、租约、重试和解析版本持久化。
- 可恢复失败在 10 分钟、30 分钟、1 小时后额外重试 3 次；要求更久等待时尊重限制；权限失败阻断。耗尽后下一正常周期才恢复尝试。
- 知识与向量、解析成功状态在同一事务提交后才派发原视频清理；删除限制到所属作品的临时目录。图片、封面和关键帧长期保留。
- 原视频已删除后，只能重新分析保存的资料；保留旧解析版本。
- 只有后台异常通知，没有任何外部邮件或系统推送。
- 所有业务 API 与素材访问需要会话或有效密钥；会话带 CSRF 与登录尝试限制；API Key 仅保存哈希，默认只读。

## 测试与交付文档

```powershell
.\scripts\smoke-test.ps1
cd frontend
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD\..\runtime\playwright-browsers"
npx.cmd playwright install chromium
npm.cmd run test:e2e
```

端到端测试使用隔离数据库、固定的测试专用密码与虚构资料，测试默认不会操作主知识库。备份恢复测试也使用独立新目录与空数据库。测试结果见 [测试报告](docs/TEST_REPORT.md)，另有 [Windows 指南](README_WINDOWS.md)、[API](docs/API.md)、[数据库](docs/DATA_SCHEMA.md)、[接入能力](docs/ADAPTER_CAPABILITIES.md) 和 [安全说明](docs/SECURITY.md)。
