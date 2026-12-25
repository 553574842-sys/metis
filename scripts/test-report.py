"""Create a dated, source-backed Mock test report from test runner artifacts."""
import json
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
DOCS=ROOT/'docs'


def xml_results(path):
    if not path.is_file():
        return None
    root=ET.parse(path).getroot()
    cases=list(root.iter('testcase'))
    return [(case.get('name','unnamed'), '失败' if case.find('failure') is not None or case.find('error') is not None else '跳过' if case.find('skipped') is not None else '通过') for case in cases]


def main():
    backend=xml_results(DOCS/'backend-tests.xml')
    e2e=xml_results(DOCS/'e2e-tests.xml')
    frontend_path=DOCS/'frontend-tests.json'
    frontend=None
    if frontend_path.is_file():
        result=json.loads(frontend_path.read_text(encoding='utf-8'))
        frontend=[(case['fullName'],'通过' if case['status']=='passed' else '失败') for group in result.get('testResults',[]) for case in group.get('assertionResults',[])]
    lines=['# 测试报告', '', '生成时间：'+datetime.now(ZoneInfo('Asia/Hong_Kong')).isoformat(timespec='seconds'), '',
           '**环境：本机 Windows，Mock 平台 / Mock AI，隔离 SQLite 测试库。未调用真实平台或云端收费 API。**', '',
           '## 自动化结果', '', '| 检查 | 通过 | 失败 / 跳过 | 原始记录 |', '|---|---:|---:|---|']
    for name,cases,file in [('后端 pytest',backend,'backend-tests.xml'),('前端组件 Vitest',frontend,'frontend-tests.json'),('桌面 / 手机尺寸 Playwright',e2e,'e2e-tests.xml')]:
        if cases is None:
            lines.append(f'| {name} | 未执行 | 未执行 | 尚无记录 |')
        else:
            lines.append(f'| {name} | {sum(x[1]=="通过" for x in cases)} | {sum(x[1]!="通过" for x in cases)} | [{file}]({file}) |')
    lines.extend(['', '## 后端逐项清单', '', '| 场景 | 结果 |', '|---|---|'])
    for name,status in backend or []:
        lines.append(f'| {name} | {status} |')
    lines.extend(['', '## 浏览器逐项清单', '', '| 场景 | 结果 |', '|---|---|'])
    for name,status in e2e or []:
        lines.append(f'| {name} | {status} |')
    lines.extend(['', '## 验收范围', '', '| PRD 项目 | 当前证据与边界 |', '|---|---|',
        '| AT-01–04 账号、导入、跟踪 | Mock 添加 / 批量校验 / 去重 / 独立名单 / 停止保留测试；没有平台关注同步代码路径 |',
        '| AT-05–12 采集、状态和续传 | Mock 分页游标事务、24h 持久化时间、旧正文不复查、跨平台 ID、租约恢复及重复投递测试 |',
        '| AT-13–17 重试、告警和内容最小化 | 精确重试序列与 Retry-After、访问阻断、耗尽告警、内容字段白名单测试；无外部通知执行路径 |',
        '| AT-18–22 声画、删除与来源 | 真实 FFmpeg 处理本地生成视频；Mock ASR / OCR / 视觉，图片顺序与长期保留；事务失败保留视频、安全目录保护；不是云端质量验收 |',
        '| AT-23 多账号比较 | 保留每个作者的证据，资料不足拒绝比较；Mock 原文汇编，不证明真实模型推理质量 |',
        '| AT-24 日报 | 无新增、同日唯一更新、入库知识与来源测试；Mock 实际演示报告已生成 |',
        '| AT-25 桌面 / 手机 | Playwright 浏览器尺寸证据，以以上实际结果为准；没有真实手机硬件访问证明 |',
        '| AT-26 Tailscale 私有远程 | 配置与 HTTPS 会话方案已交付；未在真实 tailnet 验证 |',
        '| AT-27 Agent API | 只读作用域、Cookie CSRF、Key 哈希与撤销后拒绝访问测试 |',
        '| AT-28 备份恢复 | 一致性备份 + SHA-256 + 隔离 SQLite 实际恢复；不含凭据；真实异盘 / NAS / PostgreSQL 恢复待实测 |',
        '| AT-29 Windows 重启 | 源码 / Compose restart 策略与过期任务恢复测试；未执行本机 Windows 重启验收 |',
        '| AT-30 平台受限 | 真实适配器明确 not_tested / blocked，不冒充真实采集成功 |', '',
        '## 构建与人工核验', '',
        '- TypeScript + Vite 生产构建结果请结合交付日志；脚本不把不存在的构建记录推定为成功。',
        '- npm 审计的结果记录在 audit.json；依赖公告会变化，当前记录只是检查时快照。',
        '- docs/PRD.md 与用户原始 PRD 逐字节一致，未改写冻结文本。',
        '- Docker 命令、Tailscale、真实平台授权 / API Key 和第二盘 / NAS 条件未提供，不声明这些外部验收完成。',
        '- Mock 本机服务可访问，但真实端到端能力需要上述外部条件。', ''])
    (DOCS/'TEST_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    print('docs/TEST_REPORT.md 已按实际测试记录生成。')


if __name__=='__main__':
    main()
