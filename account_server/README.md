# Metis Account Service

最小化的多人注册 / 登录账号服务，供 Metis 桌面客户端通过 `ACCOUNT_SERVER_URL` 调用。
只负责账号（邮箱 + 密码）和登录会话（30 天），不保存任何作品、知识库或 AI Key。

## 本地运行

```powershell
.\.venv\Scripts\python.exe -m uvicorn server:app --app-dir account_server --host 127.0.0.1 --port 8100
```

首次启动会自动创建 `account_server/accounts.db`（SQLite）。也可以设置 `ACCOUNT_DB_PATH` 指定数据库位置。

## Docker 部署

```powershell
cd account_server
docker build -t metis-account .
docker run -d --name metis-account -p 127.0.0.1:8100:8100 -v metis-account-data:/data metis-account
```

生产环境请放在 HTTPS 反向代理后面（Nginx / Caddy / 云负载均衡），只允许 HTTPS 访问。

## 接口

- `GET /health`
- `POST /api/v1/auth/register` `{"email","password","name"}` → `{"token","user"}`
- `POST /api/v1/auth/login` `{"email","password"}` → `{"token","user"}`
- `GET /api/v1/auth/me`（`Authorization: Bearer <token>`）→ `{"user"}`
- `POST /api/v1/auth/logout`（`Authorization: Bearer <token>`）

## 让桌面客户端使用它

构建桌面端前设置环境变量（或 GitHub Actions 仓库变量 `METIS_ACCOUNT_SERVER_URL`）：

```powershell
$env:METIS_ACCOUNT_SERVER_URL = 'https://accounts.example.com'
python scripts/build-electron-runtime.py
```

打包时会在资源目录写入 `account.json`，Electron 启动后台时自动设置
`ACCOUNT_SERVER_URL` 与 `ACCOUNT_REQUIRED=true`。不设置时应用保持本机免登录模式。

也可以不重新打包：在桌面端用户数据目录（Windows：`%APPDATA%\Metis\home\account.json`；
macOS：`~/Library/Application Support/Metis/home/account.json`）放置：

```json
{ "url": "https://accounts.example.com", "required": true }
```

然后重启应用。
