# 数据模型、迁移与恢复

SQLAlchemy 模型见 `backend/app/models.py`，Alembic 初始版本 `0001`，当前版本 `0002` 追加在途扫描唯一约束。正式 PostgreSQL 使用 TIMESTAMPTZ；字符串 UUID 主键；平台账号 / 作品 ID 保持字符串，防止长数字精度丢失。本机测试 SQLite 用同一业务模型，读取时补 UTC。

| 表 | 用途 |
|---|---|
| creators / creator_scan_runs | 独立跟踪名单、24h 到期时间、分页游标和真实覆盖状态 |
| works / work_assets | 作品平台 ID、长期出处、六种状态、原图 / 封面 / 关键帧；临时视频属于专用目录 |
| analysis_runs / work_segments | 解析版本、转写、OCR、原文片段及图片引用 |
| knowledge_items / knowledge_embeddings | 结构化知识与同模型维度索引，中文词项由 jieba 预处理 |
| knowledge_relations | 双方原文证据与关系；自动词项相似关系标 AI 推断 |
| processing_jobs / job_attempts | 幂等键、租约 token、失败次数、精确重试计划和尝试审计 |
| daily_reports | 日期 + 时区唯一主报告、覆盖说明、更新版本号 |
| alerts / audit_events | 仅后台重要异常、重要操作脱敏审计 |
| backup_runs | 备份校验和、运行状态和恢复实测时间 |
| auth_principals / api_keys | scrypt 密码、SHA-256 随机 Key 哈希、会话期限和撤销 |
| service_heartbeats | 调度器 / Worker 存活时间 |

作品使用非空 `(platform,platform_work_id)` 部分唯一索引。无法可靠识别 ID 时 `identity_unverified=true`；标题不参与去重。作业幂等键唯一；队列允许重复投递，数据库条件领取、租约续期与 fencing 检查阻止重复提交。

生产向量列使用 pgvector，无维度强行混写；维度另存，索引为配置维度的部分 HNSW 索引。只在相同模型和维度中比较向量。中文词项 `to_tsvector('simple', tokens)` 建 GIN 索引，向量与关键词各召回候选后综合排序。切换模型不会覆盖历史解析；改变 Embedding 维度时需要为新维度额外建对应 HNSW 索引并重分析保存资料。

## 迁移

`scripts/manage.py migrate` 或容器中的 `alembic upgrade head`。初始迁移从空库建立所有表与索引。升级前先做备份；未定义安全的后续迁移前不自动改变旧数据。`downgrade` 明确拒绝删库式回滚。恢复应在对应源码版本的隔离空库验证，然后停机切换配置。

## 备份格式

一致性逻辑备份：PostgreSQL REPEATABLE READ / SQLite 显式快照事务导出全部业务表的 `database.json`，并复制该快照引用的不可变长期素材。`manifest.json` 保存数据库与每个媒体文件的 SHA-256，目录先写 `.partial`，全部成功后才原子改名。失败记录后台异常。

会话、API Key、密码表及 `.env` 不纳入普通备份。备份只带 `.env.example` 模板。原视频与临时音频不进入长期备份。尚未解析完的人工视频不保证从备份单独恢复全量声画，需重新提供源素材。

恢复拒绝当前数据库、非空目标数据库、非空素材目录以及损坏校验和。校验通过后建立对应版本 Schema、恢复业务数据与向量、重建索引、复制媒体并再次校验；恢复成功审计回写。原库与素材目录不会被清空。当前自动化恢复验证使用 SQLite；正式 PostgreSQL 恢复需实际环境确认。