# 国内 MiniMax 与本机中文向量

用户已选择国内开放平台 API Key、本机 Embedding。MiniMax 处理文字抽取、问答、比较、日报、关键帧 / 原图理解和音频转写；本机 FastEmbed 使用 `BAAI/bge-small-zh-v1.5` 生成 512 维向量。向量处理不向 MiniMax 或其他向量服务发送文字。

本次只验证接口契约和本机向量运行。尚未输入真实 MiniMax Key，未进行真实云端调用，没有产生 API 费用。抖音 / 小红书自动采集接入仍需独立解决。

## 在本机填写密钥

在 `D:\Metis` 的终端中运行：

```powershell
.\.venv\Scripts\python.exe scripts/configure-minimax.py
```

输入国内开放平台 API Key，输入不会回显。脚本只修改 `.env.local` 中的 AI 配置，保留数据库、媒体路径、本机免密和其他设置；本次脚本不会调用任何云端 API。默认保持 Mock 并关闭付费开关。

确认要允许后续云端解析及费用后，运行：

```powershell
.\.venv\Scripts\python.exe scripts/configure-minimax.py --enable-paid-calls
```

该参数将 `AI_PROVIDER` 改为 `minimax`，并开启 `CLOUD_CALLS_ENABLED`。配置保存后重启本地服务才能生效。随后在资料库选择已保存的人工文字资料，点击“重新分析保存的资料”，先验证一条。语音及画面分析需要自行导入有权使用的视频 / 图片；分享链接的文字不能替代视频内容。

如果本机模型缓存未就绪，先运行：

```powershell
.\.venv\Scripts\python.exe scripts/manage.py prepare-embeddings
```

仅该准备命令下载公开模型文件。正常服务使用离线加载，模型缺失时直接报错。模型保存在 `data/models`，不纳入内容素材备份；恢复后可重新准备。

## 接口与校验

- 文本 / 视觉使用 `/v1/chat/completions`；JSON 输出经过本地解析、知识 Schema、原文摘录和来源引用校验。未采用没有文档依据的 JSON Schema 请求参数。
- 语音使用 `/v1/speech_to_text`，模型 `asr-1.0`；不调用语音合成接口。
- 响应中的思考内容、用量和外部错误正文不作为知识或日志保存。HTTP 200 内的业务错误仍按错误码分类；密钥 / 余额错误停止自动重试。
- MiniMax 与本机向量均已实现配置入口，原有 OpenAI / Mock 路径保留。本机向量模型以 `local-fastembed:` 标识，和旧的 Mock 哈希向量区分。配置维度不一致时拒绝提交，不删除旧数据。
- 当前 SQLite 支持新旧向量同库存放；实际 PostgreSQL 的索引性能需要在相应维度配置和真实容器环境中另行验证。
- 此处的 `MiniMax-M3`、`asr-1.0` 来自本次官方文档核验；实际账号模型权限、账单和输出质量仍需真实 Key 实测。

## 官方资料（2026-10-15 核验）

- [MiniMax 国内接入与多模态格式](https://platform.minimax.cn/docs/api-reference/text-openai-api)
- [MiniMax 语音识别](https://platform.minimax.io/docs/api-reference/speech-to-text)
- [MiniMax Responses 格式定义](https://platform.minimax.io/docs/api-reference/text/api/openapi-responses.json)
- [MiniMax 错误代码](https://platform.minimax.io/docs/api-reference/errorcode)
- [FastEmbed 支持模型与维度](https://qdrant.github.io/fastembed/examples/Supported_Models/)
