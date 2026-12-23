# Metis · 抖音和小红书创作者知识库

简体中文 · [English](README.en.md)

[观看 72 秒产品流程演示（MP4）](https://github.com/553574842-sys/metis/releases/download/v0.1.0-preview/Metis-72.mp4)

**持续学习你关注的抖音博主和小红书创作者，把他们视频和图文里的做法用到自己的项目里。**

你可以按创作者积累作品。Metis 分析视频里的讲解和画面，以及图文里的文字和图片，整理出作者讲了什么、用了哪些方法、有哪些例子。知识条目保留作品出处和解析依据，方便你日后回查。

收藏和学习可以跨不同账号、主题和内容形式。遇到实际问题时，你可以按关键词或问题找回学过的内容，比较不同创作者的观点和做法，再查原作品判断哪些适合用在手头的任务里。

> **小红书能力现状**：已实现与抖音相同路线的本机浏览器采集（创作者主页扫描与分页、图文/视频笔记详情、媒体下载、贴链接采集、收藏夹采集），通过项目独立登录会话访问，不逆向平台签名。已完成真实平台初步验证（登录、扫描、详情与媒体下载）；采集使用有头浏览器窗口，遇到平台验证或限制会停止。启用方式：运行 `node scripts/xhs-login.cjs chrome`（或 msedge）完成登录，在 `.env` 中设置 `ADAPTER_XHS_MODE=browser` 与 `PLATFORM_REQUESTS_ENABLED=true` 后重启。**采集自己的收藏夹**：在「账号管理 → 添加账号」粘贴你的收藏页链接（`…/user/profile/你的ID?tab=fav`）采集全部收藏，或粘贴收藏专辑链接（`…/board/ID`）采集单个收藏夹；`GET /api/v1/xhs/boards` 可列出已登录账号的收藏专辑。站内搜索仍未实现，也可继续手动导入素材。也可通过 MCP Server（`scripts/xhs-mcp.cjs`）在 Claude Code / Codex / Cursor 等 agent 中使用，见下文「在 AI Agent（MCP）中使用」。

## 打开 Metis 后怎么用

1. **作品资料库**。按创作者查看积累下来的作品，也可以点「手动导入素材」添加有权使用的视频、图片或文字。
2. **学习进度**。查看哪些作品还在处理，哪些已经学完，失败时查看原因。
3. **AI 知识中心**。按关键词或问题找学过的内容。想判断一条结论靠不靠谱，可以顺着引用看对应的作品和依据。

## 下载 Windows 预览版

[下载 Windows x64 便携包](https://github.com/553574842-sys/metis/releases/download/v0.1.0-preview/Metis-Windows-x64.zip)

1. 把 ZIP 完整解压到你有写入权限的文件夹。
2. 双击 `Metis.cmd`，等浏览器自动打开。
3. 先打开一份示例作品，再到「AI 知识中心」搜作品里的关键词，试着从知识条目回到作品。

首启会创建本地资料库和虚构示例。示例可以离线体验，无需注册或填密钥。使用中请保留启动窗口。关闭窗口会停止服务，下次从同一文件夹启动，可以继续使用已有资料。

## 学习自己的抖音和小红书素材

当前 Windows 预览版通过「手动导入素材」添加抖音视频、小红书图文或其他本地资料。有原作品链接的话，可以随素材一起填写。**贴链接自动采集和神经元脑图需要另行接入。**

要用 AI 分析自己的素材，先启动一次 Metis，再关闭启动窗口。打开解压目录生成的 `.env`，参照同目录的 `.env.example` 填写模型服务、模型名和密钥，将 `CLOUD_CALLS_ENABLED` 设为 `true`，然后重新启动。分析时，待处理内容会发给你配置的模型服务，费用按该服务计费。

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

## 资料和配置存在哪里

程序把知识和素材保存在解压目录的 `data/`，把本机配置保存在 `.env` 和 `.env.local`。备份或迁移前先退出程序。发布包内只有程序、运行依赖和虚构示例。

随包许可和构建说明见 `python/LICENSE.txt`、`ffmpeg/LICENSE` 和 `ffmpeg/README.txt`。

## 源码和使用条款

Metis 源码公开。你可以免费使用、修改和分享独立版本，也可以把 Metis 当作你或团队的内部工具，用来辅助工作和付费客户项目。转售 Metis、将它集成到对外商业产品或服务，以及提供收费托管，需要事先取得书面授权。完整条款见 [LICENSE](LICENSE) · [简体中文译文](LICENSE.zh-CN.md)。第三方组件适用各自的许可证。

### 从源码启动

准备 Python 3.12、Node.js、FFmpeg，并将它们加入 PATH。在 Windows PowerShell 中进入仓库根目录，执行：

```powershell
.\scripts\init.ps1 -Demo
.\scripts\start.ps1
```

打开 [本机工作台](http://127.0.0.1:8000)。日常体验可直接使用上面的 Windows 便携包。
