# Metis Desktop（Windows / macOS）

Electron 桌面壳：启动内嵌的 FastAPI 后端，在独立窗口里打开工作台，支持 Windows 与 macOS。

## 架构

- **本地数据 + 云端账号**
  - 作品、知识库、AI 配置、抖音 / 小红书登录会话都保存在用户本机：
    - Windows：`%APPDATA%\Metis\home`
    - macOS：`~/Library/Application Support/Metis/home`
  - 账号注册 / 登录走云端 `account_server`（`ACCOUNT_SERVER_URL`），本地后端代为保存 token 并换取本地会话，浏览器/前端拿不到云端 token。
- 首次启动自动生成 `.env` / `.env.local`、SQLite 数据库，并写入 Mock 演示数据。
- 设置页（左侧「偏好设置」）可配置 AI 模型、抖音 / 小红书登录和查看当前账号。

## 本地开发运行

需要 Python 3.12+、Node.js 22+，并先在项目根目录执行过 `scripts/init.ps1` 创建 `.venv` 与前端依赖：

```powershell
cd desktop/electron
npm install
npm start
```

开发模式直接使用项目根目录的 `.venv` 与 `scripts/metis-portable.py`，使用项目根目录作为数据目录（与网页开发一致）。Windows 下会复用系统 Edge；macOS 默认使用 Chrome（可在「偏好设置 → 平台登录」里切换）。

## 构建安装包

```powershell
# 1. 构建前端
cd frontend; npm run build; cd ..

# 2. 准备 Electron 运行目录（可选 --ffmpeg 指定 ffmpeg/bin 所在目录）
python scripts/build-electron-runtime.py --ffmpeg .\ffmpeg

# 3. 用 PyInstaller 打包后端
pip install pyinstaller==6.16.0
pyinstaller --noconfirm --clean --distpath desktop/electron/runtime --workpath desktop/electron/build/pyinstaller desktop/electron/metis-backend.spec

# 4. 打包 Electron
cd desktop/electron
npm install
npm run dist:win   # 或 npm run dist:mac
```

产物输出到 `dist/desktop-runtime/`。

**注意**：macOS 的 dmg/zip 必须在 macOS 上构建；Windows 的 nsis/zip 在 Windows 上构建。
仓库已提供 GitHub Actions 工作流 `.github/workflows/desktop.yml`，推送 `desktop-v*` 标签或手动触发即可分别在 Windows 和 macOS 机器上构建。可在仓库 Variables 设置 `METIS_ACCOUNT_SERVER_URL` 指定打包进去的账号服务地址。

## 账号服务

见 `account_server/README.md`。未配置 `ACCOUNT_SERVER_URL` 时保持本机免登录模式；配置后在首次打开时显示注册 / 登录界面。

## 抖音 / 小红书登录

- 「偏好设置 → 平台登录」点击登录按钮会弹出有头浏览器窗口，用用户自己的账号扫码或输入密码。
- 登录状态保存在本地 `runtime/*-session.json`，页面显示已登录 / 未登录 / 等待登录。
- 采集依赖系统安装的 Microsoft Edge 或 Google Chrome。若使用「内置 Chromium」，需先下载浏览器（开发时可执行 `npx playwright install chromium`，打包版使用 `PLAYWRIGHT_BROWSERS_PATH` 指向的目录）。
- 平台可能要求验证码或限制访问，程序会明确提示失败原因，不绕过平台验证。
