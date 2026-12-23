# Metis · Creator Knowledge Library for Douyin and Xiaohongshu

[简体中文](README.md) · English

[Watch the 72-second product walkthrough (MP4)](https://github.com/553574842-sys/metis/releases/download/v0.1.0-preview/Metis-72.mp4)

**Keep learning from the creators you follow on Douyin and Xiaohongshu, and apply what you learn to your own projects.**

Build a collection organized by creator. Metis analyzes narration and visuals in videos, as well as text and images in posts. It extracts viewpoints, methods, and examples while keeping links to the original work and supporting evidence.

Search across creators, topics, and formats. When you have a question, find relevant material, compare approaches, and check the original work before applying what you learned.

> **Xiaohongshu status**: A local-browser collector following the same route as Douyin is implemented (creator-profile scans with pagination, image/video note detail, media download, capture from links, favorites capture), using a project-owned login session without reverse-engineering platform signatures. Initial live-platform verification is done (login, scans, detail and media download); collection runs in a headed browser window and stops on platform verification or restrictions. To enable: run `node scripts/xhs-login.cjs chrome` (or msedge) to sign in, set `ADAPTER_XHS_MODE=browser` and `PLATFORM_REQUESTS_ENABLED=true` in `.env`, then restart. **Capturing your own favorites**: paste your favorites page link (`…/user/profile/<your-id>?tab=fav`) in Creators → Add to capture all collected notes, or a favorites album link (`…/board/<id>`) to capture one album; `GET /api/v1/xhs/boards` lists the signed-in account's albums. Live platform search is still not implemented, and manual import remains available. An MCP server (`scripts/xhs-mcp.cjs`) exposes these capabilities to Claude Code / Codex / Cursor; see "Use from AI agents (MCP)" below.

## Using Metis

1. **Works Library (作品资料库).** Browse works by creator or select **手动导入素材** to import videos, images, or text you have permission to use.
2. **Learning Progress (学习进度).** See which works are queued, processing, or complete. Failed jobs show a reason.
3. **AI Knowledge Center (AI 知识中心).** Search by keyword or question. Follow a citation to review the source and its supporting evidence.

## Windows preview

[Download the Windows x64 portable package](https://github.com/553574842-sys/metis/releases/download/v0.1.0-preview/Metis-Windows-x64.zip)

1. Extract the entire ZIP to a folder you can write to.
2. Double-click `Metis.cmd` and wait for your browser to open.
3. Open a sample work, search for a term from it in the AI Knowledge Center, and follow a result back to its source.

The first launch creates a local library with fictional samples. You can explore them offline without registration or an API key. Keep the launcher window open while using Metis. Closing it stops the service. Start it again from the same folder to access your saved material. The app interface is currently in Chinese.

## Import your own material

In the Windows preview, import local Douyin videos, Xiaohongshu posts, or other material through **手动导入素材**. Add the original URL when you have it. Automatic collection from links and the Personal Brain integration require separate setup.

To analyze your own material with AI, launch Metis once, then close the launcher. Open the generated `.env` file and use `.env.example` to configure your provider, models, and API key. Set `CLOUD_CALLS_ENABLED=true` and restart. Metis sends material to the provider you configure, and that provider's charges apply.

## Use from AI agents (MCP)

Metis ships an MCP server (`scripts/xhs-mcp.cjs`, stdio, no npm dependencies) that exposes Xiaohongshu capture and knowledge retrieval as tools for MCP-capable agents such as Claude Code, Codex, and Cursor:

| Tool | Purpose |
| --- | --- |
| `xhs_login_status` | Check whether the project-owned Xiaohongshu login session is valid |
| `xhs_list_boards` | List the signed-in account's favorites albums |
| `xhs_scan_creator` | Capture a creator profile, your favorites page (`?tab=fav`), or a favorites album (`/board/<id>`) |
| `xhs_capture_link` | Capture a single note link into the library |
| `xhs_get_detail` | Read a stored work, or a live note by link or 24-char ID |
| `xhs_search_knowledge` | Search analyzed knowledge items |
| `xhs_ask` | Ask a question and get an answer with citations |

Prerequisites:

1. Metis is running on this machine, by default at `http://127.0.0.1:8000`. The MCP server and Xiaohongshu browser collectors ship with the source tree (run `.\scripts\init.ps1`, then `.\scripts\start.ps1`); the `v0.1.0-preview` portable package does not include these scripts.
2. `.env.local` has `LOCAL_PASSWORDLESS=true` (used by the MCP server), plus `ADAPTER_XHS_MODE=browser` and `PLATFORM_REQUESTS_ENABLED=true`.
3. Run `node scripts/xhs-login.cjs chrome` (or `msedge`) once on this machine and sign in to Xiaohongshu in the headed browser window. The platform blocks headless sign-in, so this step is manual.

Configuration (replace the path with your Metis folder; use forward slashes on Windows):

- **Claude Code**: `claude mcp add metis-xhs -- node D:\path\to\metis\scripts\xhs-mcp.cjs`, or a project `.mcp.json`:

```json
{"mcpServers": {"metis-xhs": {"command": "node", "args": ["D:/path/to/metis/scripts/xhs-mcp.cjs"], "env": {"METIS_URL": "http://127.0.0.1:8000"}}}}
```

- **Cursor**: add the same JSON to `~/.cursor/mcp.json` (or `.cursor/mcp.json` in a project).
- **Codex**: add to `~/.codex/config.toml`:

```toml
[mcp_servers.metis-xhs]
command = "node"
args = ["D:/path/to/metis/scripts/xhs-mcp.cjs"]
env = { METIS_URL = "http://127.0.0.1:8000" }
```

Optional environment variables: `METIS_URL` (default `http://127.0.0.1:8000`) and `METIS_PASSWORD` (admin password from `.env`, only needed when local passwordless access is off).

Capture still runs in a headed browser on your computer inside the Metis service; the agent only starts tasks and reads results, and favorites can only be read from the signed-in account.

## Local data

Metis stores knowledge and imported material in `data/` and configuration in `.env` and `.env.local`. Close Metis before backing up or moving the folder. The release package contains the app, runtime dependencies, and fictional samples. See `python/LICENSE.txt`, `ffmpeg/LICENSE`, and `ffmpeg/README.txt` for bundled notices.

## Source and terms

You may use and modify Metis and share standalone copies for free under the license terms. You and your team may use Metis as an internal tool, including for paid client work. Resale, integration into a commercial product or service supplied to others, and paid hosting require prior written permission. Third-party components retain their own licenses. [License](LICENSE) · [简体中文译文](LICENSE.zh-CN.md)

### Run from source

Install Python 3.12, Node.js, and FFmpeg and add them to PATH. In Windows PowerShell, run these commands from the repository root:

```powershell
.\scripts\init.ps1 -Demo
.\scripts\start.ps1
```

[Open your local Metis workspace](http://127.0.0.1:8000).

