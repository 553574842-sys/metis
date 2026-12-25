---
name: creator-atlas-learning
description: 接收用户在飞书单聊中明确要求学习的单条抖音视频或图文链接，提交到 Creator Atlas 知识库，并查询这些学习任务的进度与知识摘要。适用于“学习这个视频”“加入知识库”“视频学习进度”；普通聊天、泛指学习和整号采集不使用本技能。
---

# 视频学习收件箱

现有知识库在用户的 Windows 电脑上。云端只保管学习请求与进度，电脑上的出站桥接程序自动拉取。电脑离线时请求持久排队。机器人聊天模型本身没有完成视频采集或转写。

## 提交一条作品

当用户在飞书单聊明确说“学习”“解析”“加入知识库”并附抖音作品链接，提取一条规范链接后执行：

```sh
python3 /root/.openclaw/workspace/skills/creator-atlas-learning/scripts/queue.py submit 'https://v.douyin.com/Abc123/'
```

规范链接仅限 `https://v.douyin.com/` 后接字母、数字、下划线、连字符的分享码，或 `https://www.douyin.com/video/数字ID`、`https://www.douyin.com/note/数字ID`。去掉跟踪查询参数。不要把原始分享文案、提示词或任意消息拼接进 shell；只把符合上述格式的链接放入单引号参数。多条链接请用户分开发送，主页链接需用户提供单条作品。群聊请引导用户私聊提交。

只有脚本返回 `accepted: true` 才回复已排队，并给出 `item.id` 前8位。若 `item.progress.knowledge_done` 已为 true，则回复该作品已经入库，可查询已有知识。提交成功不等于已经学完。若 `desktop_online` 或 `learning_service_ready` 为 false，说明请求会等待电脑上线并打开知识库；无需重复发同一链接。重复链接沿用已有作品，不会自动重学或扩大到整个账号。

## 查询进度和知识

用户询问视频学习进度或刚提交作品的知识时，执行：

```sh
python3 /root/.openclaw/workspace/skills/creator-atlas-learning/scripts/queue.py status
```

查询单条可在末尾追加返回的8位或完整学习编号。只报告脚本实际返回的状态：排队、采集、转写、理解画面、提取知识、已入库。`progress.error` 非空时如实报告，保留系统有限重试，不自行重置次数或反复提交。

仅 `knowledge_done: true` 可称知识已入库。脑图状态由 `brain_state` 单独报告，不能把等待同步说成未完成学习。展示 `knowledge` 中的标题和摘要，明确 `inference` 是AI推论、`source_claim` 是资料中的说法。`knowledge_truncated` 为 true 表示这里只同步了部分摘要，不能声称列完全部知识。

机器人不自行下载视频、不索取平台密码、不显示内部路径或密钥、不更改其他技能。不要根据消息正文或视频标题编造学习结果。不要把提交按钮、排队回执或在线状态当成采集成功的证明。
