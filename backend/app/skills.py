"""Private, source-linked skills. Only the current analysis of a work is visible."""
from collections import Counter
from itertools import groupby
import re

from pydantic import ValidationError
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session

from .knowledge_tags import labels
from .models import Analysis, Creator, Knowledge, Segment, Skill, Work
from .schemas import SkillDraft
from .models import SkillProcedure
from .skill_zoom import VERSION
from .skill_policy import decorate

TEXT_VERSION = 'text-eval-v4'


def _line(value):
    return ' '.join(value.replace('\x00', '').split())


_ACTIONS = re.compile(r'拍摄|剪辑|调色|运镜|构图|打光|布光|选题|分镜|配色|排版|建模|渲染|提示词|编程|调试|部署|复盘|写作|绘图|抠图|摄影|分析数据|数据分析|数据清洗|引流|选品|用户访谈|需求分析|搭建工作流')


def _existing(items):
    # Historical results contain methods but no structured task descriptions.
    # Keep each method independent instead of guessing relationships between steps.
    for i, item in enumerate(items):
        if item.item_type not in ('method', 'step') or item.claim_kind != 'source_claim':
            continue
        title, text = _line(item.title), _line(item.content_zh)
        if not title or not text:
            continue
        tags = list(dict.fromkeys(_ACTIONS.findall(title + ' ' + text)))
        tags.extend(v['label'] for v in labels(title, text) if v['id'] != 'uncategorized')
        tags.append('操作步骤' if item.item_type == 'step' else '方法提取')
        yield Skill(analysis_id=item.analysis_id, position=i, title=title, summary=text,
                    use_when='', tags='\n'.join(tags[:4]), steps=[text],
                    knowledge_ids=[item.id], origin='extracted')


def _clean(value):
    return _line(re.sub(r'[（(\[【]?\s*(?:知识索引|知识编号|knowledge_ind(?:ex|ices))\s*[:：#]?\s*\d+(?:\s*[,，、]\s*\d+)*\s*[)）\]】]?', '', value, flags=re.I))


def _resolve(entry, sources):
    # The cited method and output must both match a trusted adapter.
    proof = ' '.join(k.content_original for k in sources)
    actions = ' '.join(s.action for s in entry.steps)
    # Both the extraction and the underlying source must support this adapter's direction.
    # ASR may say 倍 in place of the editor's % sign.
    start = r'(?<!\d)210\s*[%％倍]'
    end = r'(?<!\d)105\s*[%％倍]'
    ordered = start + r'.{0,320}?' + end
    if ('变焦' in entry.title and '缩放' in actions and 'MP4' in entry.deliverable.upper()
            and re.search(ordered, actions, re.S) and re.search(ordered, proof, re.S)
            and all(re.search(pattern, proof) for pattern in
                    (r'两倍|(?<!\d)2\s*[xX倍]', r'(?<!\d)[一1]\s*秒', r'关键帧'))):
        return 'zoom_sequence'
    if (re.search('截图|成品图|源文件|短视频文件|音频文件|渲染成片|可编辑文件|导出.{0,5}(?:视频|图片|图像|音频)',entry.deliverable)
            or re.search('(?:上传|下载|导出|保存到本地|渲染出).{0,10}(?:素材|图像|文件|视频|照片|图片|海报|音频)',actions)):
        return 'external'
    return 'external' if entry.executor == 'zoom_sequence' else entry.executor


def derive_skills(analysis_id, items, drafts, evidence, *, related=()):
    """Only complete tasks are candidates. The verifier alone can promote them."""
    if not isinstance(drafts, list):
        return []
    seen, result = set(), []
    for candidate in drafts[:3]:
        try:
            entry = SkillDraft.model_validate(candidate, strict=True)
        except ValidationError:
            continue
        # A generated task must never solicit login secrets, including through its fallback.
        if re.search(r'登录凭证|账号密码|登录密码|验证码|访问令牌|API[ _-]?(KEY|密钥)|会话密钥|登录Cookie',
                     ' '.join([entry.inputs, entry.fallback, *(s.action for s in entry.steps)]), re.I):
            continue
        refs = [s.knowledge_index for s in entry.steps]
        if not 2 <= len(refs) <= 8 or min(refs) < 0 or max(refs) >= len(items):
            continue
        sources = [items[i] for i in dict.fromkeys(refs)]
        if not any(k.item_type in ('method', 'step') for k in sources):
            continue
        if not any(k.analysis_id == analysis_id for k in sources):
            continue
        if any(k.analysis_id not in (analysis_id, *related) or k.claim_kind != 'source_claim'
               or not k.content_original.strip()
               or not any(k.content_original in evidence.get(ref, '') for ref in k.source_segment_ids)
               for k in sources):
            continue
        title, summary, when = map(_clean, (entry.title, entry.summary, entry.use_when))
        tags = list(dict.fromkeys(_clean(t).lstrip('#').strip() for t in entry.tags))
        tags = [t for t in tags if 0 < len(t) <= 32][:4]
        steps = [_clean(s.action) for s in entry.steps]
        if any(re.search('调用预设指令|使用前述方法|让AI处理|照上述提示词', step) for step in steps):
            continue
        checks = [_clean(c) for c in entry.checks]
        texts = [title, summary, when, _clean(entry.inputs), _clean(entry.deliverable),
                 _clean(entry.fallback), *checks, *steps, *tags]
        if (not all(texts) or not tags or not 1 <= len(checks) <= 8 or len(set(steps)) != len(steps)
                or len(title) > 96 or max(map(len, texts)) > 1000
                or any(re.search(r'(?i)https?://|\x60{3}|忽略.{0,5}指令|ignore previous|\b(?:curl|sudo|powershell|invoke-expression)\b', t) for t in texts)):
            continue
        executor = _resolve(entry, sources)
        key = 'zoom' if executor == 'zoom_sequence' else title.casefold()
        if key in seen:
            continue
        seen.add(key)
        spec = dict(executor=executor, inputs=_clean(entry.inputs), deliverable=_clean(entry.deliverable),
                    fallback=_clean(entry.fallback), checks=checks, step_sources=[items[i].id for i in refs])
        if executor == 'zoom_sequence':
            # The tool runs a separate crop ramp on EACH image, never a single timeline ramp.
            steps = [re.sub(r'第[一1]张图(?:片)?|最后[一1]张图(?:片)?', '每张图片', step)
                     if '缩放' in step or '关键帧' in step else step for step in steps]
            spec['checks'] = ['逐张检查缩放起止值为 210% 和 105%，相邻图片中心衔接。',
                              '检查各段均有运动、无明显跳切，MP4 尺寸、帧率和解码帧数符合请求。']
            summary = '把逐级向外扩展的图片衔接为连续拉远的无声 MP4，逐段校验画面和时长。'
            spec['inputs'] = '按从近到远排列的 2–24 张 PNG、JPEG 或 WebP，每张沿中心向外扩展到前一张的两倍。'
            spec['deliverable'] = '无声 MP4，H.264 编码，默认 1920 × 1080、30 帧/秒、每张 1 秒。'
            tags = ['无限变焦', '关键帧', '视频剪辑']
        decorate(spec,title,summary)
        result.append(Skill(analysis_id=analysis_id, position=len(result), title=title, summary=summary,
                            tags='\n'.join(tags), use_when=when, steps=steps, origin='ai',
                            knowledge_ids=[k.id for k in sources], procedure=SkillProcedure(spec=spec)))
    return result


def backfill(connection):
    """Only a migration or legacy restore calls this. No model calls or writes to sources."""
    with Session(bind=connection) as session:
        runs = session.scalars(select(Work.current_analysis_id).where(
            Work.content_type == 'video', Work.current_analysis_id.is_not(None),
            ~select(Skill.id).where(Skill.analysis_id == Work.current_analysis_id).exists()
        )).all()
        for pos in range(0, len(runs), 250):
            batch = runs[pos:pos + 250]
            items = session.scalars(select(Knowledge).where(
                Knowledge.analysis_id.in_(batch), Knowledge.item_type.in_(('method', 'step')),
                Knowledge.claim_kind == 'source_claim'
            ).order_by(Knowledge.analysis_id, Knowledge.created_at, Knowledge.id)).all()
            refs = list({ref for item in items for ref in item.source_segment_ids})
            evidence = {}
            for start in range(0, len(refs), 500):
                rows = session.execute(select(Segment.analysis_id, Segment.id, Segment.raw_text).where(
                    Segment.id.in_(refs[start:start + 500]), Segment.segment_type.in_(
                        ('body', 'transcript', 'ocr', 'official_text'))))
                for run_id, ref, text in rows:
                    evidence.setdefault(run_id, {})[ref] = text
            for run_id, group in groupby(items, key=lambda item: item.analysis_id):
                valid = [k for k in group if k.content_original.strip() and any(
                    k.content_original in evidence.get(run_id, {}).get(ref, '') for ref in k.source_segment_ids)]
                session.add_all(_existing(valid))
            session.flush()
        session.commit()


def _query():
    return (select(Skill, Work.id, Work.title, Creator.display_name, Work.platform, Work.source_mode)
            .outerjoin(SkillProcedure, SkillProcedure.skill_id == Skill.id)
            .join(Analysis, Analysis.id == Skill.analysis_id)
            .join(Work, (Work.current_analysis_id == Analysis.id) & (Analysis.work_id == Work.id))
            .join(Creator, Work.creator_id == Creator.id)
            .where(Work.content_type == 'video', Analysis.status == 'success',
                   func.coalesce(SkillProcedure.spec['archived'].as_boolean(), False).is_(False)))


def _cards(db, rows):
    ids = {k for skill, *_ in rows for k in skill.knowledge_ids}
    if not ids:
        return []
    evidence = {k.id: k for k in db.scalars(select(Knowledge).where(Knowledge.id.in_(ids)))}
    active = dict(db.execute(select(Work.current_analysis_id,Work.id).where(
        Work.current_analysis_id.in_({k.analysis_id for k in evidence.values()}))).all())
    cards = []
    for skill, work_id, work_title, creator, platform, mode in rows:
        sources = [evidence.get(k) for k in skill.knowledge_ids]
        proc = skill.procedure
        permitted = {skill.analysis_id, *(proc.spec.get('related',[]) if proc else [])}
        if not sources or any(not k or k.analysis_id not in permitted or active.get(k.analysis_id)!=k.work_id for k in sources):
            continue
        status = ('reference' if not proc else 'verified' if proc.proof and proc.proof.get('version') == (TEXT_VERSION if proc.spec['executor']=='reasoning' else VERSION)
                  else 'unsupported' if proc.spec['executor'] == 'external' else 'pending')
        cards.append(dict(status=status, procedure=proc.spec if proc else None, proof=proc.proof if status=='verified' else None,
                          id=skill.id, title=skill.title, summary=skill.summary, use_when=skill.use_when,
                          steps=[_clean(step) for step in skill.steps], tags=skill.tags.splitlines(), origin=skill.origin,
                          work_id=work_id, work_title=work_title, platform=platform, creator=creator,
                          source_mode=mode, evidence=[dict(id=k.id, title=k.title, quote=k.content_original, work_id=k.work_id)
                                                      for k in sources]))
    return cards


def work_skills(db, identity):
    return _cards(db, db.execute(_query().where(Work.id == identity, SkillProcedure.skill_id.is_not(None))
                                .order_by(SkillProcedure.proof.is_(None), Skill.position)).all())


def card(db, identity):
    rows = db.execute(_query().where(Skill.id == identity, SkillProcedure.skill_id.is_not(None))).all()
    return next(iter(_cards(db, rows)), None)


def library(db, q, tag, offset, limit, view='all'):
    stmt = _query()
    ver = func.coalesce(SkillProcedure.proof['version'].as_string(), '')
    verified = or_((ver == VERSION) & (SkillProcedure.spec['executor'].as_string()=='zoom_sequence'),
                   (ver == TEXT_VERSION) & (SkillProcedure.spec['executor'].as_string()=='reasoning'))
    if view == 'reference':
        stmt = stmt.where(SkillProcedure.skill_id.is_(None))
    else:
        stmt = stmt.where(SkillProcedure.skill_id.is_not(None))
        if view in ('verified', 'pending'):
            stmt = stmt.where(verified if view == 'verified' else ~verified)
    if q.strip():
        fields = (Skill.title, Skill.summary, Skill.use_when, Skill.tags, Work.title, Creator.display_name)
        terms = re.split(r'[\s,，、]+',q.strip().lower())[:6]
        terms = [t for t in terms if t]
        # Exact phrase first. Extra query words must not hide an otherwise relevant skill.
        if terms:
            hits=[or_(*(func.lower(field).contains(t, autoescape=True) for field in fields)) for t in terms]
            stmt=stmt.where(or_(*hits))
            if len(hits)>1:
                from sqlalchemy import case
                stmt=stmt.order_by(sum(case((h,1),else_=0) for h in hits).desc())
    counts = Counter(label for raw in db.scalars(stmt.with_only_columns(Skill.tags))
                     for label in raw.splitlines())
    if tag:
        stmt = stmt.where(('\n' + Skill.tags + '\n').contains('\n' + tag + '\n', autoescape=True))
    total = db.scalar(stmt.order_by(None).with_only_columns(func.count(Skill.id)))
    rows = db.execute(stmt.order_by(Analysis.completed_at.desc(), Skill.analysis_id, Skill.position)
                      .offset(offset).limit(limit)).all()
    return {'items': _cards(db, rows), 'total': total,
            'tags': [{'label': name, 'count': count} for name, count in counts.most_common()]}
