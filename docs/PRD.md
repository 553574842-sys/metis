# 抖音 / 小红书创作者 AI 知识库与自动分析系统

**开发级产品需求文档（PRD）V1.0｜可交付 AI 编程 Agent**

| 文档属性 | 内容 |
|---|---|
| 文档版本 | V1.0 |
| 编制日期 | 2026-10-13 |
| 交付用途 | 指导 AI 编程 Agent 完成架构落地、数据库、后端、采集适配器、AI 解析、前端、部署与测试 |
| 项目性质 | 仅本人私人使用的持续更新知识库，不训练或微调基础模型 |
| 覆盖平台 | 抖音、小红书 |
| 主要知识领域 | AI、编程、商业、游戏开发；并非只能处理这四类内容 |
| 已确认阶段 | 01 项目方向、02 采集与跟踪规则、03 技术架构 |
| 本文范围 | 阶段 04：把已确认产品要求转化为可执行工程规范 |
| 文档状态 | 开发执行稿；**不代表平台采集权限、云端模型可用性或端到端运行已经验证** |

> **给编程 Agent 的优先级说明**：本文第 2 章“冻结需求”具有最高优先级；第 3 章之后的接口、表结构、默认参数和测试策略是为了落实这些要求的工程设计。当技术实现遇到矛盾时，**不得私自改变冻结需求**。只能在不改变需求的条件下调整代码，记录工程变更。未验证的第三方接口不得伪造结果；未配置真实 API 凭据时，必须可以运行 Mock / Demo 流程。不能越过平台访问权限或规避反爬限制。

---

## 1. 产品定义与交付范围

### 1.1 产品目标

系统允许用户单个添加或批量导入指定的抖音、小红书创作者，首次尽可能归档其历史公开作品，之后每 24 小时检查新作品。对于允许访问的作品，获取图文、视频等内容，使用云端 AI API 完成转写、OCR、关键帧和画面理解，抽取知识点、观点、思维方式、表达风格、操作步骤与跨账号知识关联，构建可检索、可引用来源、可每日汇总的个人知识库。

**用户所说的“让 AI 学习”，此处特指：**归档内容 → AI 解析 → 结构化知识提取 → 向量/关键词检索 → RAG 问答及分析，**不包含**把素材用于模型参数训练或微调。

### 1.2 目标用户与规模

- 仅一位私人使用者，不提供面向公众的账号注册、团队协作或商业内容分发。
- 初始规划管理 **11–50 个**指定创作者账号，平台分布可混合。
- 设备：现有 Windows 电脑长期运行。电脑关机、休眠、容器未启动或网络断开期间无法执行定时任务；恢复运行后继续未完成任务。
- 入口：电脑网页、同一局域网的手机网页、外网手机远程访问、供其他 AI Agent 调用的 API。
- 最终交付：**完整开发级 PRD + 可运行的完整项目代码**。本文件是 PRD 交付物，**不是**代码已完成的声明。

### 1.3 明确不做

- 不进行基础模型训练或微调。
- 不自动同步抖音或小红书“我关注的全部账号”；只跟踪用户在本系统指定的账号。
- **不采集、分析或存储**评论、回复、评论数量、点赞数、收藏数、分享数、播放量等互动内容和互动指标。
- 不主动重新检查已归档旧作品的正文修改、删除状态。
- 不长期保留原始视频文件；视频仅临时用于 AI 解析。
- 不提供向公众直接开放的无认证 Web 或 API 服务。
- 不保证绕过平台限制获得所有作品；不绕过登录权限、验证码、封禁、限流、付费墙或其他访问控制。
- 不在未配置和授权云端模型 API 时自行产生实际付费。

### 1.4 产品完成的定义

在 Mock 环境能从添加账号到每日知识报告完成全链路演示；在获得合法可用的账号访问条件及云端模型配置后，能对**实际允许访问**的作品运行同样流程。平台侧无法访问时，应清楚显示受限、失败原因及覆盖范围，而不是冒充成功。

---

## 2. 冻结需求总表（禁止自行改变）

> 本章为此前多轮逐项确认结果的整合。出现新旧版本冲突时，以最新确认的版本为准，例如 **02.2.1 V0.2** 替代 V0.1 中“长期保留原视频”的旧规则。以下条目是最终有效要求。

### 2.1 AI 学习方向（模块 01）

- **A｜个人 AI 知识库与自动分析。**
- 作品内容通过云端 AI 理解，积累可以检索、比较、引用的知识；不进行模型微调训练。

### 2.2 账号跟踪与停止跟踪（模块 02.1，已冻结）

- **账号跟踪范围：B，我指定的部分账号。**
- **账号同步规则：A，独立监控名单，平台取关不影响跟踪。**
- **停止跟踪后的数据处理：A，保留历史知识并允许 AI 继续检索。**
- 只在用户于系统内主动停止跟踪时停止获取该账号的新内容。
- 停止跟踪后保留已归档内容、AI 分析记录和知识索引，继续支持检索。
- 先前提出的“暂停跟踪”与“移除账号”是否为两个独立业务操作**尚未作为单独规则确认**；实现必须保证已有的“停止跟踪且保留知识”语义，不能默认将停止等同于清空或删除。

### 2.3 作品内容（模块 02.2.1 V0.2，已冻结）

| 数据类型 | 规则 |
|---|---|
| 视频 | 临时获取原始视频用于解析；**解析成功且结果入库后删除本地原始视频** |
| 视频基本信息 | 保留封面、时长，以及能依法获取的作品基础信息 |
| 图文 | 长期保存每张合法获取的原始图片和图片顺序 |
| 文字 | 标题、正文、描述、话题标签 |
| 音频语义 | 解析视频中的语音、背景音轨信息；长期保存语音转写等 AI 解析结果 |
| 作品元数据 | 作品 ID、原作品链接、发布时间、所属账号 |
| 视频语义 | 语音转写、画面关键帧、画面内容描述及画面内 OCR |
| 图片语义 | 图片 OCR 与图像内容理解结果 |
| 数据关联 | 原始素材与 AI 解析结果之间的对应关系 |
| 来源链接 | **每条作品长期保留原平台链接，在检索、AI 回答和详情界面可见、可跳转** |

- 首次添加账号时，尽可能获取其全部历史**公开且有权获取**的作品。
- 新发布作品按同标准采集和解析。
- 原始图片、关键帧、AI 解析结果长期保留；原视频解析成功入库后删除。
- 不能访问、已经删除或没有权限的作品记录缺失/受限状态，不绕过限制。
- 外部平台原链接可能失效，系统仍保存来源字符串和当时归档的出处；不凭空拼接未经验证的链接。

### 2.4 评论与互动数据（模块 02.2.2，已冻结）

**A｜完全不采集互动数据。**不访问专门用于获取评论/回复的接口；不采集、不分析、不存储评论文本、回复文本及点赞、收藏、分享、播放、评论数等指标。即使上游返回的数据包包含上述指标，也应在数据进入持久化、日志、云端 AI 请求之前剔除。

### 2.5 历史采集、增量更新与去重（模块 02.2.3，已冻结）

- **新作品检查频率：C，每 24 小时检查一次。**
- **历史采集中断续传与去重：A，自动断点续传与自动去重。**
- 按账号持久化扫描与作品处理进度；重启后从未完成任务继续。
- 作品状态严格覆盖以下六类：**待采集、采集中、待解析、解析中、已完成、失败待重试**。
- 主要去重依据：**平台标识 + 作品 ID**；短链与长链指向同一作品时只保留一条逻辑作品；历史扫描与增量扫描重叠时不重复入库；失败重试沿用同一作品记录；不同平台发布的相同视频先按两条不同作品处理。
- 没有可靠作品 ID 时不得仅凭标题相同认定重复。
- 已归档作品不主动复查正文变更或删除；增量列表中仅为判断是否新作而遇到旧作品，不得自动进行旧作品正文重新采集。

### 2.6 失败重试（模块 02.2.3.3，已冻结）

**B｜快速自动重试：首次失败后依次等待 10 分钟、30 分钟、1 小时，最多额外重试 3 次；仍失败则留待下一正常检查周期处理。**

| 错误类型 | 确认行为 |
|---|---|
| 网络超时 / 连接中断 | 自动重试 |
| 平台临时服务异常 | 延迟后重试 |
| 平台明确限流 / 限制访问 | 尊重限制并暂停，不绕过限制；如要求更长等待时间，则服从限制 |
| AI 解析失败 | 保留已完成的前置步骤和进度，重新解析 |
| 视频 / 图片不可获取 | 保留失败原因，允许在可恢复时处理 |
| 作品已删除 / 无权限 | 记录不可获取，不无限重试 |

保留作品 ID、原链接、错误原因、处理状态和重试记录。该重试序列仅适用于允许继续访问且具备恢复可能的任务；不能把鉴权失败、权限拒绝、验证码或封禁当成可无限重试的网络错误。

### 2.7 后台异常告警（已冻结）

- 告警触发：**B｜重要异常告警**。严重异常（如账号不可继续访问、采集服务停止、数据库无法写入）以及**单条作品重试 3 次后仍失败**需要告警。
- 临时故障后成功恢复不主动告警，但所有异常应保留日志。
- 通知渠道：**A｜仅系统后台通知**。不发送电子邮件、Windows 桌面通知、飞书、企业微信或其他外部推送。

### 2.8 一次性确认的运行、分析与交付要求

| 序号 | 最终要求 |
|---|---|
| 1 | 11–50 个监控账号 |
| 2 | 单个添加 + 批量导入 |
| 3 | 合法授权的官方接口及获准网页访问均可，必要时允许人工导入 |
| 4 | 不需要主动复查旧作品的修改或删除 |
| 5 | 现有 Windows 电脑长期运行 |
| 6 | 云端 AI API 解析 |
| 7 | 月度 API 预算暂时不用考虑；**不是无限额、也不是授权实际消费** |
| 8 | 可用存储空间未知，运行时检测 |
| 9 | 本机 + 第二硬盘/NAS 备份 |
| 10 | 允许 Python、Docker、WSL2 等必要开发环境 |
| 11 | 均衡解析语音、关键帧及画面 |
| 12 | 知识点、创作者观点/思维/表达风格、教程步骤、跨账号关联与观点比较：全部需要 |
| 13 | 中文分析 + 保留原文 |
| 14 | 每日报告 |
| 15 | 电脑网页 + 局域网手机 + 外网手机 + 其他 AI Agent API |
| 16 | 仅本人私人使用 |
| 17 | 完整开发级 PRD + 可运行完整项目代码 |
| 专注领域 | AI、编程、商业、游戏开发 |

---

## 3. 已确认系统技术架构（阶段 03 V0.1）

| 层级 | 已确认技术 | 主要职责 |
|---|---|---|
| 语言 | Python 3.12+、TypeScript | 后端与前端 |
| 前端 | React + Vite + Tailwind CSS | 响应式管理界面 |
| API | FastAPI | REST/OpenAPI、身份认证、查询和管理 |
| 内容获取 | 官方授权接口 + 获准的网页访问 + 人工导入；Playwright 作为浏览器自动化工具候选 | 可替换抖音/小红书适配器 |
| 队列 | Celery + Redis | 异步任务、自动重试、任务分工 |
| 调度 | Celery Beat | 每 24 小时检查、每日分析报告 |
| 媒体预处理 | FFmpeg | 音频分离、关键帧、媒体元信息 |
| 数据存储 | PostgreSQL + pgvector | 作品、任务、知识及向量索引 |
| 中文检索 | 中文分词与 PostgreSQL | 关键词/全文与语义混合检索 |
| 知识问答 | RAG + 结构化知识关联 | 带来源引用的问答与比较 |
| AI Provider | 可替换的云端 AI 适配层 | ASR、视觉解析、知识提取、Embedding |
| 本地运行 | Docker Compose + WSL2 | Windows 开发与持续运行 |
| 远程访问 | Tailscale（优先 Serve / 私有 tailnet） | 外网手机安全访问 |
| 备份 | 本地文件 + 第二块硬盘/NAS | 长期数据保护 |

**第三方依赖边界：**模型名、云端供应商、账号平台访问凭证、网页结构都可能变化。所有 Provider、Adapter 都通过统一协议和环境配置替换；不能把某个平台的非公开接口或一个开源爬虫项目当成稳定官方契约。

### 3.1 组件关系

```mermaid
flowchart TD
    UI[React Web / 手机浏览器] --> API[FastAPI]
    AGENT[外部 AI Agent] --> API
    API --> PG[(PostgreSQL + pgvector)]
    API --> REDIS[(Redis)]
    BEAT[Celery Beat] --> REDIS
    REDIS --> CRAWL[采集 Worker]
    REDIS --> ANALYZE[AI 解析 Worker]
    CRAWL --> ADAPTER[抖音 / 小红书 / 人工导入适配器]
    ADAPTER --> DISK[本地媒体临时区和图片库]
    CRAWL --> PG
    ANALYZE --> FFMPEG[FFmpeg]
    ANALYZE --> CLOUD[云端多模态 AI API]
    ANALYZE --> PG
    ANALYZE --> DISK
    PG --> REPORT[日报 / RAG 服务]
    REPORT --> API
    DISK --> BACKUP[第二硬盘或 NAS 备份]
    PG --> BACKUP
```

### 3.2 不把外部爬虫实现绑定为主系统

外部工具可以用于调查适配可行性，但在许可证、平台授权、持续可用性、数据最小化等验证前，不能直接作为生产依赖。特别是 MediaCrawler 公开代码使用 **NON-COMMERCIAL LEARNING LICENSE**，实际是否允许拟议用法必须单独核验。代码不得照搬或通过更换包装规避许可证。账号采集层必须是可替换插件，必要时退化为手动导入或“访问受限”。

---

## 4. 核心用户旅程与业务规则

### 4.1 首次初始化

1. 用户在 Windows 上完成 Docker/WSL2 部署，配置本地数据库、素材存储目录、第二盘/NAS 备份目录。
2. 系统检测可用空间、FFmpeg、PostgreSQL、Redis、Celery Worker、Beat、API 与前端健康状态。
3. 用户配置至少一个**自己有权使用**的云端模型 Provider；未配置时保留 Mock 演示能力，但真实 AI 解析任务标记“等待配置”。
4. 用户通过网页登录本地管理界面；对外访问需经过 Tailscale 私有网络与应用认证。
5. 用户粘贴单个创作者主页链接或导入账号列表。系统校验平台与链接，登记账号，并展示来源访问状态。

### 4.2 添加创作者

- 支持抖音和小红书主页 URL；批量导入 UTF-8 CSV（至少包含 `platform,profile_url`）或一行一链接文本。
- 解析后展示校验结果、重复项、无法识别的链接；不因个别无效行中断全部导入。
- 每个账号由用户主动指定；即使用户在平台取消关注，也继续监控，直到系统内主动停止跟踪。
- 添加成功后排入“首次历史归档”任务，尽可能遍历有权访问的公开历史作品。
- 历史归档是否覆盖到最早作品受实际平台、授权权限、分页和媒体可用性限制；不得声明不真实的 100% 覆盖率。

### 4.3 定时发现新作品

- 每个处于跟踪状态的账号，以 `last_check_at` / `next_check_at` 的持久化记录按 **24 小时检查周期**运行。
- 检查时只把未发现过的作品加入处理队列。为了判定新旧可能读取作品列表中的已有作品 ID，但不得主动拉取旧作品正文重新归档。
- 系统重启后对到期或遗漏的检查任务补调度，不重复提交同一轮扫描。
- 不因历史任务尚未完全完成就丢弃新作品检查；调度优先级与并发限额作为工程配置，不改变用户确认的检查周期。

### 4.4 作品内容解析

1. 作品通过平台适配器获取标题、正文、话题、发布时间、作品 ID、来源链接与允许获取的媒体资产。
2. 数据最小化过滤：禁止将评论、回复、互动指标放入数据库、日志、AI 请求或归档文件。
3. 对图文：按原顺序保存图片，对图片 OCR 与视觉理解，并提取文字语义。
4. 对视频：临时获取视频 → FFmpeg 获取媒体元信息、语音/音轨和关键帧 → 云端 ASR、OCR 与视觉模型完成理解。
5. 云端模型输出需要通过结构化 Schema 校验、溯源完整性检查与数据库事务提交。
6. **仅在解析成功、解析结果和索引已持久化后，才删除本地原始视频。**若临时文件删除失败，写入清理待办，不影响已成功入库的知识，但后台可看到未完成清理事项。
7. 原始图片、关键帧、OCR、转写、画面描述、知识结论、原作品链接持续保留。

### 4.5 停止跟踪

- 用户在系统内执行“停止跟踪”：取消该账号未来的新作品检查与尚未开始的新采集，但保留所有历史资料、知识索引和 AI 检索权限。
- 对正在运行的单条作品处理任务，采用安全停止策略：允许完成当前已授权的必要事务并清理临时文件；不得因停止操作损坏已完成结果。
- 再次启用跟踪属于建议支持的工程操作，需从持久化进度继续，不重新制造重复作品；这不改变“停止跟踪后保留历史知识”的冻结规则。
- **不提供一个默认等同于删除所有历史数据的停止按钮。**

---

## 5. 平台适配层规范与能力降级

### 5.1 平台适配器契约

定义 `PlatformAdapter` 统一接口；抖音 `DouyinAdapter`、小红书 `XiaohongshuAdapter`、人工导入 `ManualImportAdapter` 均实现：

```python
from typing import Protocol

class PlatformAdapter(Protocol):
    platform: str

    async def validate_creator(self, profile_url: str) -> dict: ...
    async def list_creator_works(self, creator_ref: str, cursor: str | None = None) -> dict: ...
    async def fetch_work_detail(self, work_ref: str) -> dict: ...
    async def obtain_authorized_media(self, work_ref: str) -> list[dict]: ...
    def normalize_source_url(self, supplied_url: str) -> dict: ...
    def classify_error(self, exc: Exception) -> str: ...
```

以上为**内部协议**，不是平台官方 API 的代码声明。具体字段映射须由经过验证的实现完成。

### 5.2 统一来源输出

```json
{
  "platform": "douyin",
  "platform_work_id": "EXAMPLE_ID",
  "original_url": "https://example.invalid/source-from-platform",
  "canonical_url": null,
  "deep_link": null,
  "link_validation": "not_checked",
  "published_at": null,
  "title": "示例标题",
  "body_text": "示例正文",
  "hashtags": ["AI"],
  "media": []
}
```

- 示例 URL 仅表示结构，不得保存为真实作品链接。
- `original_url` 应保留平台返回或用户提供的原始可追溯地址。
- `canonical_url` / `deep_link` 只有在平台适配器能够**验证**时才生成；未验证不猜测、不拼接。
- UI 中点击“打开来源”时优先使用已经验证可打开的地址，其余情况使用原始来源地址并标识可能不可用。
- 若地址跳转涉及登录或平台 App，需让用户知悉；不能据此判定 AI 引用的内容一定可以在外网访问。

### 5.3 平台能力状态

每个适配器必须维护能力矩阵，例如 `creator_lookup`、`list_works`、`work_detail`、`download_image`、`temporary_video`、`authorization`、`original_link`。状态只有：`verified`（实际测试通过）、`limited`（部分可用）、`unavailable`、`not_tested`。

- 历史作品归档被平台分页限制时，显示“已发现 N 条、平台返回已无更多 / 分页受限 / 范围不可证明”。
- 获取失败记录可读原因；不得推断未采集作品不存在。
- 禁止 CAPTCHA 绕过、自动破解验证、代理池轮换规避封禁、伪造权限、窃取或复用其他用户的认证材料。
- 若网页访问不符合平台政策，必须关闭该路径，仅保留可授权 API 与用户自行导入。
- 如果没有可用的真实采集路径，系统仍应能以 Mock 适配器运行完整本地 demo，并显示“真实平台能力尚未验证”。

### 5.4 手动导入作为容错入口

- 支持将有权使用的作品链接、文本、图片、视频素材导入同一处理管线，并保留来源与用户声明的权利信息。
- 手动上传的视频也只为解析临时保存，解析成功后删除原视频；图片与解析结果长期留存。
- 手动导入**不等于**已完成目标平台自动采集能力验收。

---

## 6. 调度、队列、状态机与幂等

### 6.1 六种作品状态

| 业务状态（中文） | 内部枚举 | 触发条件 | 下一步 |
|---|---|---|---|
| 待采集 | `pending_capture` | 发现新作品、历史初次发现 | 采集 Worker |
| 采集中 | `capturing` | 获得作品级任务锁 | 获取详情与媒体 |
| 待解析 | `pending_analysis` | 采集阶段完成 | AI Worker |
| 解析中 | `analyzing` | 获得解析任务锁 | 云端解析与写入 |
| 已完成 | `completed` | 解析结果入库且索引完成 | 本地原视频清理 |
| 失败待重试 | `failed_retryable` | 可恢复性失败 | 按既定间隔重试 |

永久无权限、已删除等异常通过额外 `access_state`（如 `access_denied`, `deleted_or_unavailable`）和错误日志记录；不能偷偷增加一个“已完成”状态来虚报解析成功。

### 6.2 状态转换与事务

```mermaid
stateDiagram-v2
    [*] --> pending_capture
    pending_capture --> capturing
    capturing --> pending_analysis: 获取成功
    capturing --> failed_retryable: 可恢复失败
    pending_analysis --> analyzing
    analyzing --> completed: DB事务提交且索引成功
    analyzing --> failed_retryable: 可恢复失败
    failed_retryable --> capturing: 采集步骤需重做
    failed_retryable --> pending_analysis: 可从解析继续
```

- `completed` 一定对应有效解析版本、已保存的原作品链接和可检索知识。
- 重复任务不能反向覆盖更新的成功状态。
- 任务领取使用数据库条件更新 / 行级锁，更新带 `expected_status` 或 `version`，避免多 Worker 重复执行。
- 任务队列是至少一次投递语义，**数据库唯一约束与幂等处理**是权威，不依赖 Redis 消息“恰好一次”。
- 解析结果持久化与作品 `completed` 状态置位在一个受控数据库事务中；文件清理属于可恢复的后置任务。
- Worker 崩溃时持久化 `lease_expires_at` / heartbeat；恢复程序接管过期任务并继续。

### 6.3 自动重试时间线

首次失败记作 `t0`；如果为可重试错误：

1. `t0 + 10 分钟`：第 1 次额外重试。
2. 第 1 次仍失败后等待 `30 分钟`：第 2 次额外重试。
3. 第 2 次仍失败后等待 `1 小时`：第 3 次额外重试。
4. 第 3 次仍失败：生成后台重要告警；保留失败记录，留待下一正常 24 小时检查周期处理。

- 最多额外 3 次，不把初始尝试计算为额外重试。
- 若平台 `Retry-After` 或明确限制要求更久等待，则优先遵守；对于鉴权失效、权限拒绝、作品删除等情形不启动强制重试。
- 在同一 24 小时检查周期内，不因重复调度将重试次数重新归零。
- 记录 `failure_stage`（capture / analyze / persist）、`attempt_no`、`next_retry_at`、`last_error_code` 与 `last_error_message`（脱敏）。

### 6.4 账号级和系统级运行规则

- 一个账号进行历史回溯的同时，正常新作品检查可排队，但必须去重。
- `Celery Beat` 同一部署只允许一个调度器；避免多个实例导致周期任务重复。
- 每个账号的 24 小时检查以持久化 `next_check_at` 为准，不能只靠容器内临时定时器。
- 数据库/网络故障恢复后扫描“超时中 / 到期未调度 / 失败待重试”任务并恢复。
- 系统退出或升级前发出 Worker 停止信号，尽力完成当前提交；重启后进行事务和临时文件对账。

---

## 7. 数据模型（数据库开发契约）

> 使用 PostgreSQL + Alembic 迁移。所有时间统一存储 `TIMESTAMPTZ`（UTC）；展示按应用时区转换。主键推荐 UUID。平台 ID **必须作为字符串**保存，避免长数字精度问题。以下为最低必备结构，可以增加不改变业务语义的工程字段。

### 7.1 表与关键字段

| 表名 | 关键字段 | 唯一 / 关联约束 |
|---|---|---|
| `creators` | `id`, `platform`, `platform_creator_id`, `profile_url`, `normalized_profile_url`, `display_name`, `tracking_state`, `history_scan_state`, `last_check_at`, `next_check_at`, `access_state`, `created_at` | 已验证 creator ID 用 `(platform,platform_creator_id)` 去重；不可靠 ID 使用已核验 URL 去重 |
| `creator_scan_runs` | `id`, `creator_id`, `scan_type`, `cursor`, `started_at`, `finished_at`, `status`, `discovered_count`, `known_count`, `coverage_state`, `error` | 扫描批次持久化，支持分页续传 |
| `works` | `id`, `creator_id`, `platform`, `platform_work_id`, `original_url`, `canonical_url`, `deep_link`, `content_type`, `title`, `body_text`, `hashtags`, `published_at`, `discovered_at`, `processing_state`, `access_state`, `current_analysis_id`, `version`, `created_at` | `(platform,platform_work_id)` 对非空可靠 ID 唯一；外键指向作者与分析 |
| `work_assets` | `id`, `work_id`, `asset_type`, `file_path`, `source_order`, `sha256`, `byte_size`, `storage_class`, `created_at` | 同作品图片用顺序排序；不在此长期保留原视频 |
| `work_segments` | `id`, `work_id`, `analysis_id`, `segment_type`, `start_ms`, `end_ms`, `raw_text`, `zh_text`, `image_asset_id`, `sequence_no`, `confidence` | 视频分段、字幕、图片 OCR 的溯源 |
| `analysis_runs` | `id`, `work_id`, `status`, `provider`, `model`, `prompt_version`, `schema_version`, `started_at`, `completed_at`, `raw_output_ref`, `error_code` | 保存可追溯解析版本 |
| `knowledge_items` | `id`, `work_id`, `analysis_id`, `item_type`, `title`, `content_zh`, `content_original`, `claim_kind`, `confidence`, `source_segment_ids`, `created_at` | 一条知识必须关联原作品和解析运行 |
| `knowledge_relations` | `id`, `source_item_id`, `target_item_id`, `relation_type`, `evidence`, `created_at` | 支持相似、支持、矛盾、前置、延伸等关系 |
| `knowledge_embeddings` | `id`, `knowledge_item_id`, `embedding_model`, `embedding_dimension`, `embedding`, `created_at` | 一条知识与对应模型维度一致，不混用不同模型向量 |
| `processing_jobs` | `id`, `creator_id`, `work_id`, `job_type`, `state`, `stage`, `attempt_count`, `next_retry_at`, `lease_expires_at`, `created_at`, `updated_at` | 幂等作业键，不重复派发同一在途任务 |
| `job_attempts` | `id`, `job_id`, `attempt_no`, `started_at`, `ended_at`, `error_category`, `error_message_redacted` | 重试审计 |
| `alerts` | `id`, `severity`, `category`, `creator_id`, `work_id`, `job_id`, `message`, `created_at`, `read_at`, `resolved_at` | 后台告警、已读/已解决记录 |
| `daily_reports` | `id`, `report_date`, `timezone`, `status`, `generated_at`, `content_zh`, `source_work_ids`, `partial_reason` | 每个报告日期唯一，重复触发幂等 |
| `backup_runs` | `id`, `target`, `started_at`, `completed_at`, `result`, `manifest_path`, `checksum`, `restore_verified_at` | 备份与恢复审计 |
| `auth_principals` / `api_keys` | `id`, `name`, `key_hash`, `scope`, `created_at`, `revoked_at` | API Key 只存哈希、不明文存储 |
| `audit_events` | `id`, `actor`, `action`, `target_type`, `target_id`, `timestamp`, `details_redacted` | 跟踪重要操作，无平台机密/互动内容 |

### 7.2 强制数据约束

1. `works` 的可靠主去重键为 `(platform, platform_work_id)`，使用部分唯一索引处理 ID 为空场景。
2. 未取得可靠作品 ID 时，记录 `identity_unverified=true`；可以暂存与解析，但不能只凭标题相同合并；对 URL 等证据不充分的潜在重复展示“待识别”，不悄悄覆盖。
3. `original_url` 必填；若仅有人工导入文件但无可验证作品链接，必须在界面标为“来源待补充”，不可伪造一个链接，也不能假称满足来源链接验收。
4. 每个 `knowledge_item` 至少通过 `work_id` 找到对应的 `original_url`；若使用 `source_segment_ids`，引用到的片段必须属于该作品。
5. `work_assets` 的长期保存类别只包含原图、封面、关键帧等**获准保留**素材；原视频存在于独立受控临时目录，不得标为永久资产。
6. 数据库不设计互动指标、评论正文、评论用户个人信息的持久化列；适配器写入实行允许字段白名单。
7. 密钥、Cookie、会话 Token 不进入普通应用日志、备份明文或 AI Prompt；必要的访问凭据使用操作系统/专用密钥存储方式保护并限制访问。
8. 删除本地原视频前须确认 `(analysis_runs.status=success) AND (works.processing_state=completed) AND 知识索引可查询`。
9. `daily_reports` 用时区和日期进行唯一键约束，避免每天多个互相冲突的日报。

### 7.3 索引与迁移

- B-tree：`creators(next_check_at,tracking_state)`、`works(creator_id,published_at)`、`processing_jobs(state,next_retry_at)`、`alerts(read_at,created_at)`。
- 向量索引：在所选 Embedding 模型的输出维度确定后，按维度创建 pgvector HNSW 或相应索引；不能把不同维度直接写入同一固定维度列。具体默认维度属 Provider 配置，不是已冻结的模型参数。
- 中文文本检索需明确分词策略，不能假设 PostgreSQL 默认英文分词对中文有效；可用独立中文分词预处理并将词项入索引。
- Alembic 必须提供从空库初始化、版本迁移、迁移失败回滚/恢复说明；不允许为了升级删库清空历史资料。

---

## 8. AI 多模态解析协议

### 8.1 可替换 Provider 设计

系统提供以下逻辑接口：

```python
class AIProvider(Protocol):
    async def transcribe_audio(self, audio_path: str, language: str | None) -> dict: ...
    async def describe_visuals(self, images: list[str], context: dict) -> dict: ...
    async def extract_knowledge(self, source: dict) -> dict: ...
    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...
    async def synthesize_report(self, evidence: list[dict], report_date: str) -> dict: ...
```

- 当前技术候选：OpenAI `gpt-4o-transcribe` 类语音转写模型、支持视觉输入的云端多模态模型、可结构化输出的语言模型，以及兼容的文本 Embedding 服务；**最终 Provider/模型需以配置和实际权限测试为准**。
- Provider 启动前检测：密钥已配置、API 可达、音频/图片/文本能力符合接口、输出 Schema 可解析。
- 无真实凭据时可以启用 `MOCK_AI=true` 测试，但前端必须清晰标记模拟数据。
- 容许模型级超时、429 与临时 5xx 回到同一个失败重试框架，不产生无限回环。
- 不把原视频永久上传到云存储作为系统默认策略；向云端发送何种临时音频/关键帧/片段应遵守所选 Provider 使用条款及用户授权。

### 8.2 视频分段与图文解析

- 视频：先提取时长、编码、方向；转写语音并保留起止时间；按镜头变化与固定间隔相结合生成关键帧，限制超大视频的 Token / 图像数量；关键帧应可与字幕时间对齐。
- 图文：按上传/发布顺序整理图片，逐张提取 OCR、图像描述；多图内容不得乱序。
- 语言：保留可获取原始正文与转写原文，并生成**中文**知识分析。
- **均衡策略**：语音、关键帧、画面缺一不可；在没有明确质量要求之前，帧间隔和切分阈值作为可配置的工程默认值，不以“便宜”为由只做语音摘要。
- 背景音轨作为内容语义线索（例如旁白、音效、环境声、音乐类型），不能把未能识别的歌词或版权内容当成准确文本。

### 8.3 结构化知识输出 Schema（接口版本 `knowledge_v1`）

以下 JSON 仅为格式示例，内容为虚构的测试数据：

```json
{
  "schema_version": "knowledge_v1",
  "platform": "xiaohongshu",
  "work_id": "MOCK_WORK_001",
  "source_url": "https://example.invalid/mock-work",
  "title_original": "示例：如何搭建知识库",
  "summary_zh": "介绍知识库采集、解析、检索的基本过程。",
  "language_original": "zh",
  "transcript_segments": [
    {"start_ms": 0, "end_ms": 5000, "text_original": "先整理资料。", "text_zh": "先整理资料。"}
  ],
  "ocr_segments": [],
  "visual_segments": [
    {"start_ms": 1000, "end_ms": 3000, "frame_ref": "asset:MOCK_FRAME_001", "description_zh": "画面展示资料整理流程图。"}
  ],
  "knowledge_items": [
    {
      "type": "method",
      "title": "先整理数据再建索引",
      "content_zh": "将资料规范化后建立检索索引。",
      "content_original": "先整理资料。",
      "source_segment_refs": ["transcript:0", "visual:0"],
      "confidence": 0.85,
      "claim_kind": "source_claim"
    }
  ],
  "creator_thoughts": [],
  "expression_style": [],
  "action_steps": [],
  "cross_creator_candidates": [],
  "limitations": []
}
```

真实输出至少应包含：概述、知识点、创作者观点、表达风格、可执行步骤（若存在）、原文依据、置信度/不确定性、来源定位。没有的类型返回空数组，禁止编造。

### 8.4 可信引用与反幻觉

- `source_claim`：创作者明确说过/画面明确显示的内容；
- `inference`：AI 的概括、推论或跨账号关联；
- `external_fact`：如后续明确引入外部资料才可使用，当前项目不得把外部事实混入作品原文。

对于观点冲突，展示不同创作者的来源，不擅自判定哪一方必然正确。信息不足时明确“未找到支持这一结论的来源”。对 OCR、转写不确定片段保留标记，不用 AI 猜测补齐具体数字、产品名或结论。

### 8.5 长期知识维护

- 可选择重新解析已有**保存的资料**（原图、关键帧、语音转写等）并生成新 `analysis_run`，保留旧解析版本以便对比。
- **原始视频已删除**，重新解析无法恢复原视频中未保存的画面/声音；UI 需说明这一限制，不能声称具备原视频级回放能力。
- 每条知识通过作品 ID、来源链接和时间/图片位置溯源。
- AI 问答由用户提出问题 → 混合检索 → 整理证据 → 生成含来源链接的中文回答；允许筛选平台、创作者、时间、知识主题。

---

## 9. RAG 检索、知识关联与每日分析

### 9.1 检索

- 同时支持：关键词检索、向量语义检索、按创作者/平台/日期过滤。
- 检索单元为 `knowledge_item` 或具有明确出处的 `work_segment`，聚合展示时不能丢失原作品出处。
- 排序先检索再重排；重排器作为可配置工程项，不强依赖某一个收费模型。
- 返回最少包括 `title`, `summary`, `creator`, `platform`, `source_url`, `evidence_excerpt`, `relevance` 与 `knowledge_item_id`。

### 9.2 跨账号知识关联

- 对相似概念归并主题，但原作者观点保持可辨。
- 关系类型至少有 `similar`, `supports`, `contradicts`, `prerequisite`, `extends`。
- 每条关系存储至少一条可验证来源证据；未经原文支持的关联必须标记“AI 推断”。
- 支持“比较 A/B 两位创作者如何看待某问题”和“总结多个创作者关于某技术的共同点与分歧”。

### 9.3 每日报告

- **每天生成一份**，以可配置系统时区划分报告日期；具体每天几点运行属于工程配置项，**用户尚未确认固定时刻**，不得称其已冻结。
- 内容包括：当天成功新增作品数、主题归纳、代表性知识点、重要观点、可执行教程步骤、新发现的跨账号关联、引用来源，以及采集或解析未完成导致的覆盖不完整说明。
- 如果当天无新成功解析作品，仍生成“当天暂无新增知识”的日报（工程可验证性默认），不制造虚构内容。
- 日报只使用已经入库的知识；没有完成的任务应注明“待解析 / 部分覆盖”，不伪造完成率。
- 可按日期查询、浏览和重新生成同一天的报告，重复生成采用版本记录或原位受控更新，不制造多个同日主报告。
- 不使用互动指标进行“热度”排序，因为互动数据已明确不采集。

---

## 10. Web 页面与交互规范

已确认页面体系为六个业务区域；本节定义 Agent 可实现的最低交互契约，美术细节尚无单独冻结稿。

| 页面 | 路由建议 | 必须具备的内容 |
|---|---|---|
| 总览看板 | `/` | 账号数、作品状态数量、最近更新、今日知识、系统是否健康；不显示互动指标 |
| 账号管理 | `/accounts` | 添加单账号、CSV 批量导入、来源地址校验、跟踪状态、历史进度、停止跟踪并保留资料 |
| 作品资料库 | `/works` | 账号/平台/日期/状态过滤，正文、图片、关键帧、转写、AI 分析及“打开原作品”链接 |
| AI 知识中心 | `/knowledge` | 语义/关键词检索、按创作者比较、AI 问答、知识关联及证据引用 |
| 每日分析报告 | `/reports` | 按日期浏览、报告正文、每项知识出处、未完成任务提示 |
| 系统运行监控 | `/system` | 任务队列、失败重试、严重告警、失败作品告警、平台能力状态、存储与备份健康 |

### 10.1 通用交互

- 页面支持桌面浏览器和手机响应式布局；不做只针对桌面宽屏的固定宽度表格。
- 账号链接输入应验证平台与 URL 格式，CSV 导入反馈逐行成功/失败/重复。
- 每条作品必须显著展示原平台链接。平台打不开时提示“来源当前可能不可访问”，但不移除历史知识。
- “停止跟踪”二次确认文案明确：**仅停止以后采集，历史知识继续保留和可检索**。
- 显示数据来源与状态（真实平台 / 手动导入 / Mock），避免把测试数据和真实内容混为一谈。
- 重要异常仅在系统后台展示；不实现邮件或外部推送按钮冒充功能已支持。
- 大量历史作品分批展示，避免一次性加载所有原图。
- 不设置点赞、收藏、播放量、评论等 UI 字段或排序入口。

### 10.2 状态展示

- 必须在列表和详情区分六种作品处理状态。
- 失败作品可查看脱敏失败原因、上次尝试时间、预计下次重试时间（若仍允许重试）、是否已进入后台告警。
- 页面区分“历史回溯已达到平台返回末页”和“历史覆盖完整可证明”：后者只有明确证据时才可显示。
- 对来源链接采用普通外链打开，防止注入式或非法协议 URL（例如 `javascript:`）。

---

## 11. FastAPI 接口契约（`/api/v1`）

> 除健康检查与登录入口外，所有业务 API 均须认证。对外 Agent API 与用户 Web API 可共享业务层，但应使用不同凭据和可审计权限。以下为建议的开发契约，可以添加字段但不得删除对已冻结功能必要的字段。

### 11.1 账号管理

| 方法 | 路由 | 用途 |
|---|---|---|
| `POST` | `/creators` | 添加指定创作者主页链接 |
| `POST` | `/creators/import` | 批量导入账号列表（CSV/文本） |
| `GET` | `/creators` | 列出和筛选账号 |
| `GET` | `/creators/{id}` | 查看账号、覆盖状态、检查时间 |
| `POST` | `/creators/{id}/stop` | 停止跟踪，历史知识保留 |
| `POST` | `/creators/{id}/resume` | 再次启用跟踪（工程支持） |
| `POST` | `/creators/{id}/scan` | 用户手动启动历史/新增扫描，遵守平台访问限制 |
| `GET` | `/creators/{id}/scans` | 查看历史扫描进度和失败记录 |

### 11.2 作品、知识与 AI

| 方法 | 路由 | 用途 |
|---|---|---|
| `GET` | `/works` | 分页检索作品及处理状态 |
| `GET` | `/works/{id}` | 作品详情、原图、解析结果和来源 URL |
| `POST` | `/works/import` | 合法持有素材的手动导入 |
| `GET` | `/knowledge/search` | 关键词/语义混合检索 |
| `GET` | `/knowledge/items/{id}` | 查看知识及引用证据 |
| `POST` | `/knowledge/ask` | RAG 问答，返回带来源链接的答案 |
| `POST` | `/knowledge/compare` | 多账号观点比较 |
| `GET` | `/knowledge/relations` | 知识关联查询 |

### 11.3 报告与系统监控

| 方法 | 路由 | 用途 |
|---|---|---|
| `GET` | `/reports/daily` | 获取报告列表 |
| `GET` | `/reports/daily/{date}` | 获取指定日期报告 |
| `POST` | `/reports/daily/{date}/generate` | 管理员手动触发生成 |
| `GET` | `/system/health` | 内部系统健康摘要 |
| `GET` | `/system/jobs` | 作业列表、失败/重试状态 |
| `GET` | `/system/alerts` | 重要后台告警 |
| `POST` | `/system/alerts/{id}/read` | 标记已读 |
| `GET` | `/system/storage` | 存储空间与长期素材统计 |
| `GET` | `/system/backups` | 备份运行记录 |
| `GET` | `/system/adapters` | 平台能力与验证状态 |
| `GET` | `/health/live` | 可匿名的最小化存活探针，不泄漏系统详情 |
| `GET` | `/health/ready` | 受限内部就绪探针 |

### 11.4 API 样例

`POST /api/v1/knowledge/ask`

```json
{
  "question": "这几个创作者对 RAG 的观点有什么差异？",
  "filters": {
    "platforms": ["douyin", "xiaohongshu"],
    "creator_ids": [],
    "date_from": null,
    "date_to": null
  }
}
```

返回：

```json
{
  "answer_zh": "以下为演示答案，真实结果必须从知识库检索生成。",
  "status": "mock",
  "citations": [
    {
      "work_id": "MOCK_WORK_001",
      "creator_id": "MOCK_CREATOR_001",
      "platform": "douyin",
      "source_url": "https://example.invalid/mock-source",
      "excerpt": "示例来源片段",
      "start_ms": 1000
    }
  ],
  "limitations": ["这是 Mock 响应"]
}
```

### 11.5 认证、安全及错误返回

- 用户管理登录采用受保护会话/HttpOnly Secure Cookie、CSRF 防护及必要的反暴力尝试措施；部署在本机开发模式和 Tailscale HTTPS 模式要分别配置。
- Agent 使用可撤销、可轮换、有作用域的 API Key 或等效凭据；Key 仅保存哈希。
- 默认 Agent 权限为只读检索；写入和触发采集需明确授予权限。
- 错误结构：`{ "error": { "code": "ACCESS_LIMITED", "message": "...", "retryable": false, "request_id": "..." } }`。
- URL 和文件上传防 SSRF、恶意协议、路径穿越和超大文件攻击；不要让网页任意 URL 成为后台服务端无约束下载目标。
- OpenAPI 自动文档便于 Agent 集成，但敏感操作和凭据不写入公开示例。

---

## 12. 存储、视频删除与备份

### 12.1 目录布局（工程建议）

```text
data/
  images/              # 长期原图
  covers/              # 合法保留的作品封面
  keyframes/           # 长期关键帧
  temporary_video/     # 临时原始视频（成功后必须清理）
  temporary_audio/     # 解析时临时音频
  imports/             # 暂存人工导入文件
  reports/             # 可选报告导出
  backups/             # 本地备份缓冲区
```

以上目录布局是工程建议，不强制指定 Windows 盘符；由环境变量设置并校验存在、可写、剩余容量。

### 12.2 生命周期

| 对象 | 存储策略 |
|---|---|
| 原始视频 | 临时；AI 成功解析并入库后必须删除 |
| 原始图片 | 长期保留 |
| 关键帧 | 长期保留 |
| 视频语音转写 / OCR / 画面分析 | 长期保留 |
| 作品正文 / 原作品链接 | 长期保留 |
| 知识点 / 关联 / 解析版本 | 长期保留 |
| 临时音频与中间缓存 | 不作为长期归档资产；若解析尚未完成需可恢复，成功后可清理。此为工程缓存策略，不修改“保留语音语义解析结果”的需求 |
| 评论及互动数据 | 不获取、不留存 |

### 12.3 视频删除防误删

- `completed` 写入数据库成功后再执行文件删除；重试清理操作必须可幂等。
- 临时视频路径必须位于白名单临时目录，删除时验证文件归属和规范化路径，杜绝误删其他文件。
- 清理失败记录为待处理任务，系统后台可见；不得因为清理失败重新生成完整 AI 解析。
- 如果解析失败，不因到期简单清理而丢失唯一可恢复资料；通过明确的失败/恢复/临时数据管理策略处理。
- 所有演示和验收包含“数据库提交失败时不得删除视频”与“成功提交后最终清理”的自动化测试。

### 12.4 空间检测和备份

- 启动与定期任务前读取素材盘与备份盘剩余空间；达到不可继续安全下载的阈值时阻止新下载并写严重系统异常；阈值为可配置工程参数，不宣称用户已固定数值。
- 备份范围：数据库一致性备份、原始图片、封面、关键帧、AI 解析结果、来源链接、配置模板；不把已应清理的原始视频当作长期备份内容。
- 本机主数据与第二硬盘/NAS 备份数据必须有独立可配置路径，检查备份目标可用性。
- 必须提供一次真实的恢复测试和恢复说明（可以在隔离测试目录完成）。
- API Key、平台令牌等不得以明文随普通备份发布；若确需备份凭据，必须由用户自行管理加密和恢复密钥。

---

## 13. Windows 本地部署、启动与维护

### 13.1 交付运行结构

交付 `docker-compose.yml`，至少包含：`web`, `api`, `worker-capture`, `worker-analysis`, `beat`, `postgres`, `redis`。可根据资源需要合并 Worker 容器，但任务职责必须清楚。Windows 使用 Docker Desktop 的 WSL2 后端；主要目录由 `.env` 配置。

### 13.2 最低配置文件

```dotenv
APP_ENV=development
APP_TIMEZONE=Asia/Taipei
APP_BASE_URL=http://localhost:8000
DATA_DIR=./data
BACKUP_DIR=./backups
POSTGRES_DB=creator_knowledge
POSTGRES_USER=creator_knowledge
POSTGRES_PASSWORD=CHANGE_ME_LOCALLY
REDIS_URL=redis://redis:6379/0
AI_PROVIDER=mock
AI_API_KEY=
AI_TEXT_MODEL=
AI_VISION_MODEL=
AI_ASR_MODEL=
AI_EMBEDDING_MODEL=
MOCK_AI=true
ADAPTER_DOUYIN_MODE=mock
ADAPTER_XHS_MODE=mock
PLATFORM_REQUESTS_ENABLED=false
PUBLIC_INTERNET_EXPOSURE=false
```

- 这里的时区是 **可配置的工程初始默认值**，不是用户确认的固定运行时间。
- `.env.example` 不含真实密钥；真实 `.env`、凭据目录及数据库数据放入 `.gitignore`。
- 首次运行默认关闭真实平台请求与收费云端 API；只有配置完成并由用户启动相应开关后才进入真实模式。
- 不得把 `MOCK_AI=true` 与实际云端调用的结果混合标为真实。

### 13.3 推荐启动与维护命令（交付代码必须可执行）

```powershell
# 在项目根目录，完成 Docker Desktop + WSL2 安装后
Copy-Item .env.example .env
# 手动编辑 .env 后
docker compose up -d --build
docker compose ps
docker compose logs --tail 100 api
docker compose exec api alembic upgrade head
```

以上是要求编程 Agent 交付的运行方式；**本 PRD 并没有实际生成这些容器和脚本**。需要在 README 中写出从空目录到启动网页、导入 Mock 账号、执行 Mock 解析、检索和查看日报的完整 Windows 步骤，并实际测试。

### 13.4 自动恢复

- 容器使用恰当重启策略；Docker Desktop 是否随 Windows 登录自动启动必须在验收中实际验证。
- 重启后保持账号、作品、任务、解析成果、错误记录；对遗留临时文件做一致性检查。
- 系统时钟、时区变化不应导致同一账号瞬间重复扫描多次；对错过的周期安排一次合理的补偿执行。

---

## 14. 数据安全、平台合规和隐私

1. 仅处理用户有权访问和使用的作品；平台官方接口以授权范围为准，网页访问遵守平台政策和 robots 约束。
2. 不实现验证码破解、平台封禁绕过、代理轮换规避访问限制、盗取 Cookie 或批量抓取未授权的私人内容。
3. 没有真实授权时，适配器必须报告 `not_tested` / `limited` / `unavailable`，不能伪造采集成功。
4. 单人私用不意味着作品可任意再分发或上传给任何第三方。使用云端模型前，应明确所选服务的数据处理政策，并确保用户对内容传输拥有必要权限。
5. 不保存评论和互动数据；对于源 API 被动返回的相关字段，先做白名单过滤，再存储和发送到模型，避免“虽然没展示但偷偷保存”。
6. 网页和 Agent API 需要身份认证及访问日志；Tailscale 提供网络层限制，**不能替代**应用层 API 认证。
7. 安全外链仅允许 `https://` / 必要时 `http://`；服务器端 URL 抓取限制允许的域名与重定向。
8. 备份数据和媒体本地文件访问权限最小化；避免通过静态目录无认证暴露全部私人知识。
9. 停止跟踪必须保留历史知识；若未来增设真实删除机制，必须另行确认需求且不得暗中加入“停止即清空”。
10. 日志、错误、API 响应不得意外披露云端 API Key、登录令牌、Cookie、会话信息或本地绝对敏感路径。

---

## 15. 运行监控、审计与重要后台告警

### 15.1 运维信息

系统后台展示：当前容器/服务健康、有效跟踪账号数、待处理/进行中/已完成/失败作品数、下一次到期检查、平台能力状态、AI Provider 可用性、存储空间、最近备份结果、失败任务列表、重要告警列表。

### 15.2 严重异常

至少包含：采集账号持续无法访问、采集服务不可用、数据库读写故障、长期存储不可用、备份故障（作为系统可见严重运维项）。具体系统阈值可配置，但“后台重要告警”范围不得弱于此前冻结内容。

### 15.3 重要告警触发和关闭

- 严重异常发生时创建后台告警。
- 单作品完成三次额外重试后仍失败时创建后台告警。
- 临时网络故障自动恢复后**不主动创建告警**，但留下日志。
- 告警支持“未读 / 已读 / 已解决”，保留其对应账号、作品及故障位置。
- **禁止**邮件、即时通讯、浏览器系统推送、Windows 桌面外部通知；仅 Web 后台展示。

---

## 16. 质量、测试与验收用例

### 16.1 测试环境原则

- **必须首先提供 Mock 全链路环境**，确保没有平台账号和云端密钥时也可验证开发质量。
- 真实平台测试仅在具备权限、测试账号链接、合法访问条件后执行；真实云端测试必须在用户自己设置 Provider 和密钥后执行。
- 所有测试中“Mock 通过”不得标注为“抖音/小红书真实采集通过”。

### 16.2 核心验收矩阵

| ID | 测试场景 | 通过标准 |
|---|---|---|
| AT-01 | 添加单个指定账号 | 正确解析平台、保存账号、进入独立跟踪名单 |
| AT-02 | 批量导入包含无效/重复链接 | 有效行成功、无效行报告原因、重复项不新增 |
| AT-03 | 停止跟踪账号 | 24 小时更新停止，历史作品和知识仍可检索 |
| AT-04 | 平台取关（Mock 模拟） | 系统独立名单保持跟踪不变 |
| AT-05 | 首次历史归档 | 按允许访问范围扫描，分页游标可保存，覆盖范围如实展示 |
| AT-06 | 每 24 小时增量检查 | 到期检查仅发现新增作品；同一检查周期不重复派发 |
| AT-07 | 不主动复查旧作品 | 已完成旧作品正文、删除状态不作为周期复查任务 |
| AT-08 | 主去重 | 同平台相同作品 ID 多次扫描只产生一个作品记录 |
| AT-09 | 跨平台相同素材 | 作为两条不同平台作品保存，不误去重 |
| AT-10 | 短链接与完整链接 | 在可靠作品 ID 一致时归并为一个逻辑作品 |
| AT-11 | 采集中断自动恢复 | 重启后从未完成作业继续，已完成的不重复解析 |
| AT-12 | 六种作品状态 | 状态转换正确、异常类型独立记录、不将失败标为完成 |
| AT-13 | 快速重试 | 精确验证 10 分钟、30 分钟、1 小时和额外 3 次的序列 |
| AT-14 | 平台无权限或限流 | 暂停或遵守更长等待，不强制绕过，也不无限重试 |
| AT-15 | 重要告警 | 严重异常及额外 3 次失败有后台告警；恢复成功的临时故障只留日志 |
| AT-16 | 不发送外部通知 | 没有邮件、桌面、飞书等推送代码执行路径 |
| AT-17 | 不采集评论和互动 | 采集适配器不请求评论端点，持久化/日志/模型入参均无评论或互动字段 |
| AT-18 | 视频处理 | 生成转写、关键帧、OCR、画面描述及知识；入库成功后原视频被删除 |
| AT-19 | 防止误删 | 数据库提交失败时不删原视频；成功后清理只操作临时视频路径 |
| AT-20 | 图文处理 | 每张图片按顺序长期保存，OCR 与视觉分析关联原图 |
| AT-21 | 来源追溯 | 作品详情、知识检索、AI 问答均能打开真实保存的原作品地址 |
| AT-22 | 中文与原文 | AI 分析中文，原始正文/原文转写不被覆盖 |
| AT-23 | 多账号观点比较 | 结果列出各自证据和区别，推论与原观点分开 |
| AT-24 | 每日报告 | 每日一份，可按日期查询；无新增时不编造结果；有明确来源 |
| AT-25 | 桌面与手机网页 | 同一核心功能在电脑、局域网手机可用 |
| AT-26 | 私有远程访问 | 外网手机经受限 Tailscale 网络及应用认证访问，服务未直接公网裸露 |
| AT-27 | Agent API | 持有效只读密钥可检索，撤销密钥后拒绝访问 |
| AT-28 | 第二盘/NAS 备份与恢复 | 实际备份成功，可在隔离环境恢复数据库、原图、关键帧及知识 |
| AT-29 | Windows 设备重启 | 重启恢复关键服务，任务与知识数据不丢失 |
| AT-30 | 平台采集受限 | 正确显示受限或未测试，不假报“历史全部抓取完成” |

### 16.3 最低安全与工程测试

- `pytest`：状态机、幂等、去重、数据库事务、重试计划、删除保护、链接来源、API 权限。
- 前端单元/组件测试：账号添加、资料详情、知识引用、后台告警、响应式布局。
- Playwright E2E：Mock 环境从添加账号到日报全链路，模拟中断恢复。
- 检查日志和数据库中无互动指标、评论正文、密钥明文。
- 通过公开接口契约测试验证在 Provider 替换后 Schema 一致。
- 11–50 账号的 Mock 调度压力测试，确保不会重复扫描风暴；不对真实平台进行负载压测。
- 必须能自动生成测试报告（测试时间、通过/失败清单、Mock/真实明确区分）。

---

## 17. 代码仓库结构（交付给开发 Agent）

建议采取单仓库结构：

```text
creator-knowledge-system/
  README.md
  README_WINDOWS.md
  .env.example
  .gitignore
  docker-compose.yml
  backend/
    pyproject.toml
    alembic.ini
    alembic/versions/
    app/
      main.py
      api/v1/
      core/config.py
      core/security.py
      db/models/
      db/repositories/
      schemas/
      adapters/base.py
      adapters/douyin.py
      adapters/xiaohongshu.py
      adapters/manual_import.py
      providers/base.py
      providers/mock.py
      providers/cloud.py
      pipelines/capture.py
      pipelines/media.py
      pipelines/analysis.py
      pipelines/knowledge.py
      pipelines/report.py
      workers/tasks.py
      workers/schedules.py
      services/source_links.py
      services/storage.py
      services/backup.py
      services/alerts.py
    tests/
  frontend/
    package.json
    src/
      pages/
      components/
      features/
      lib/api.ts
    tests/
  scripts/
    init.ps1
    backup.ps1
    restore.ps1
    smoke-test.ps1
  fixtures/
    mock_creators.json
    mock_works.json
    mock_ai_results.json
    sample_import.csv
  docs/
    PRD.md
    API.md
    DATA_SCHEMA.md
    ADAPTER_CAPABILITIES.md
    TEST_REPORT.md
    SECURITY.md
```

**Agent 必交成果：**

1. 可用 Docker Compose 在 Windows 11 + WSL2 启动的全栈源码。
2. Alembic 迁移、数据库模型、测试数据。
3. 抖音/小红书适配器协议与能力状态页面；具备合法授权条件再启用真实路径。
4. Mock Provider 与真实云端 Provider 可替换接口。
5. 六个中文 Web 业务区域、响应式手机界面、API 认证与 API 文档。
6. 任务断点续传、状态机、定时检查、重试、后台告警。
7. 视频处理、解析结果保存与安全删除策略。
8. RAG 检索、知识关联、多账号比较、每日报告。
9. 第二硬盘/NAS 备份与恢复脚本。
10. README、环境变量说明、测试报告、已知限制与未验证项清单。

---

## 18. 开发顺序与验收关口

**本章是供 Agent 实施的执行顺序，不表示各阶段已经完成。**

| 阶段 | 开发任务 | 完成关口 |
|---|---|---|
| P0 可行性校验 | 审核平台访问授权与使用限制、模型服务能力、媒体处理路径；准备真实/Mock 双模式 | 明确每个平台能力是 verified / limited / unavailable / not_tested；不虚报 |
| P1 基础工程 | Compose、FastAPI、React、PostgreSQL/pgvector、Redis、Celery、认证与迁移 | Windows Mock 环境可启动且健康检查通过 |
| P2 作品采集管线 | 账号管理、手动导入、统一适配器、历史与新增扫描、状态机/续传/去重/重试 | AT-01 至 AT-17 通过 |
| P3 AI 与知识 | FFmpeg、云端 Provider 协议、原图/关键帧、删除原视频、知识结构、索引与 RAG | AT-18 至 AT-23 通过 |
| P4 产品界面及集成 | 六页面、日报、局域网/外网访问、Agent API | AT-24 至 AT-27 通过 |
| P5 稳定性与交付 | 备份恢复、重启恢复、真实条件回归、安全审计、文档 | AT-28 至 AT-30 及自动化测试通过 |

### 18.1 不可跳过的先决条件

- 未提供真实测试账号和平台授权时，P0 只能标为“待真实平台验证”；不能以 Mock 结果冒充目标平台抓取成功。
- 未配置云端模型凭据时，AI 只能以 Mock 运行；不能生成并归档看似真实的创作者观点。
- 未指定具体第二盘/NAS 路径时，可在测试目录模拟备份，但不能宣布真实异盘备份验收通过。
- 尚未确定实际月度 API 预算，因此可以设计成本记录与调用控制配置，但不得对用户实际账单做假设或擅自付费。
- 如果外部平台策略禁止所需自动采集，适配器必须暂停相关操作，而不是为满足 PRD 功能而规避政策。

---

## 19. 已知不确定项与实现边界

| 项目 | 当前状态 | 对开发的影响 |
|---|---|---|
| 抖音指定第三方账号的完整历史作品获取 | 未验证，官方接口存在授权和分页限制 | 必须按实际可访问范围归档并记录覆盖率/限制 |
| 小红书指定第三方账号历史作品及视频获取 | 未验证 | 必须以真实授权与平台可访问状态为准 |
| 可用的真实测试账号主页链接 | 尚未提供 | 仅能跑 Mock 与适配器契约测试 |
| 最终云端模型、API Key、区域及数据处理策略 | 尚未提供 | Provider 保持可配置，默认 Mock |
| 月度云端 API 预算金额 | 明确暂不考虑 | 不设置强行假定的预算上限；不能自行产生费用 |
| 存储剩余空间及第二盘/NAS 具体路径 | 未知 | 自动检测空间；真实备份验收依赖配置 |
| 日报具体触发时刻 | 尚未确认 | 作为可配置默认值，不作为冻结产品规则 |
| 页面视觉风格细节 | 尚未单独冻结 | 采用简洁可读的中文响应式管理界面工程默认值 |
| 平台链接可跳转长期有效性 | 外部依赖，无法保证 | 保留来源字符串并标识访问失败，不篡改历史记录 |
| 保存原视频后能否再获得全量声画信息 | 不能保证 | 明示删除原视频后仅能基于已保存的解析资料重分析 |

---

## 20. 给 AI 编程 Agent 的执行指令（可直接复制）

> 请以本 PRD 作为唯一产品需求基线，开发 `creator-knowledge-system`。严格遵守第 2 章全部冻结规则，尤其是：只监控指定账号；每 24 小时检查；不采集评论及任何互动数据；原视频解析成功并入库后删除；长期保留原图、关键帧、知识结果与可跳转的原作品链接；自动断点续传和平台+作品 ID 去重；额外最多 3 次重试（10 分钟/30 分钟/1 小时）；严重异常及重试耗尽在**系统后台**告警；停止跟踪保留知识；Windows 本地运行、云端 AI 解析、每日中文报告，提供电脑/手机 Web 与受保护 Agent API。
>
> 先实现可运行的 Mock 全链路与自动化测试，再验证真实平台权限和云端 Provider；未经验证的能力标记为 `not_tested` / `limited`，不得声称已经实现稳定抓取。按照第 17 章交付可运行源码、Docker Compose、Alembic、环境配置模板、Windows 指南、测试及备份恢复说明。实现中必要的工程选型可自行作合理默认，但不能更改冻结产品规则、越过访问权限、把 Mock 当真实、或在没有用户配置授权时产生费用。

---

## 21. 官方参考资料与核验备注

> 以下为开发时核验技术及平台边界的资料入口，不意味着所有第三方能力已经测试通过。访问日期以开发实际测试时间为准。

1. 抖音开放平台《查询授权账号视频列表》：https://open.douyin.com/platform/resource/docs/openapi/video-management/douyin/search-video/account-video-list — 需授权，当前文档注明视频列表分页限制；该接口不能直接等同任意创作者完整历史归档。
2. MediaCrawler 源码与许可证：https://github.com/NanmiCoder/MediaCrawler ，https://github.com/NanmiCoder/MediaCrawler/blob/main/LICENSE — 非商业学习许可证，评估与使用前核实限制。
3. Celery 周期任务：https://docs.celeryq.dev/en/main/userguide/periodic-tasks.html — 同一排程应只有一个 Beat，重叠任务需防重。
4. pgvector 官方仓库：https://github.com/pgvector/pgvector — PostgreSQL 向量检索及 HNSW/IVFFlat 索引。
5. Tailscale Serve：https://tailscale.com/docs/features/tailscale-serve — tailnet 内的私有服务分享，与公开 Funnel 区分。
6. Docker Desktop Windows：https://docs.docker.com/desktop/setup/install/windows-install/ — WSL2 后端及环境要求。
7. OpenAI 平台开发文档：https://platform.openai.com/docs — 如选择相应 Provider，须核验当前语音/视觉/Embedding 接口及账号权限。

---

## 22. PRD 交付检查表

- [x] 已纳入全部已冻结的项目需求及最新修改版本。
- [x] 已纳入阶段 03 已确认技术架构。
- [x] 已定义业务流程、六状态任务机、自动重试、去重、异常告警。
- [x] 已定义数据库最低模型与幂等约束。
- [x] 已定义来源链接、视频临时保存/删除与原图长期保留规则。
- [x] 已定义云端多模态 AI Schema、RAG、跨账号分析与每日中文报告。
- [x] 已定义 Web 页面、API、身份认证、部署、备份与安全边界。
- [x] 已定义 30 个具体验收用例与 Agent 交付目录。
- [ ] 实际抖音/小红书采集权限验证（尚无真实测试账号与授权）。
- [ ] 云端 AI 模型实际权限、质量及费用验证（尚未配置真实 Provider）。
- [ ] 完整代码生成与 Windows 端到端实测（**本文件是 PRD，不是已实现代码**）。

**文档结束。**
