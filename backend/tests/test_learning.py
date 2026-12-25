import json
from datetime import timedelta

from app import learning
from app.db import now
from app.models import Analysis, Creator, Job, Knowledge, Work


def topic(tmp_path, monkeypatch, work_id=None, stage='visual_review'):
    root = tmp_path / 'runtime'
    path = root / 'logo-topic-20261018'
    path.mkdir(parents=True)
    monkeypatch.setattr(learning, 'RUNTIME_ROOT', root)
    works = {'12345678901': {'platform_work_id': '12345678901', 'title': '科技公司字体设计', 'body_text': '原文', 'content_type': 'video'}}
    (path / 'MS4creator.json').write_text(json.dumps({'identity': 'MS4creator', 'creator': '设计博主', 'works': works}), encoding='utf-8')
    entry = {'content_type': 'video', 'decision': 'confirmed'} if work_id else {'content_type': 'video', 'decision': 'uncertain'}
    if work_id:
        entry['work_id'] = work_id
    (path / 'study.json').write_text(json.dumps({'topic': '科技企业 LOGO 设计', 'items': {'12345678901': entry}}), encoding='utf-8')
    (path / 'progress.json').write_text(json.dumps({'stage': stage, 'checked_at': now().isoformat(), 'knowledge_count': 999}), encoding='utf-8')
    return path


def seed(db, complete=True):
    creator = Creator(platform='douyin', platform_creator_id='MS4creator', profile_url='https://www.douyin.com/user/MS4creator',
                      normalized_profile_url='https://www.douyin.com/user/MS4creator', display_name='设计博主', source_mode='real')
    db.add(creator)
    db.flush()
    work = Work(creator_id=creator.id, platform='douyin', platform_work_id='12345678901', title='科技公司字体设计', source_mode='real',
                content_type='video', processing_state='completed' if complete else 'analyzing')
    db.add(work)
    db.flush()
    analysis = Analysis(work_id=work.id, provider='minimax', model='test', status='success' if complete else 'running')
    db.add(analysis)
    db.flush()
    work.current_analysis_id = analysis.id if complete else None
    return creator, work, analysis


def knowledge(db, work, analysis, title):
    db.add(Knowledge(work_id=work.id, analysis_id=analysis.id, item_type='method', title=title,
                     content_zh='通过字母共笔保留科技品牌识别。', content_original='逐字原文',
                     claim_kind='inference', confidence=.8, source_segment_ids=[]))


def test_dashboard_uses_current_analysis_and_live_job_without_exposing_payload(client, db, tmp_path, monkeypatch):
    _, work, analysis = seed(db)
    knowledge(db, work, analysis, '当前知识')
    old = Analysis(work_id=work.id, provider='minimax', model='test', status='success')
    db.add(old)
    db.flush()
    knowledge(db, work, old, '旧版本知识')
    db.add(Job(idempotency_key='sync-current', job_type='brain_sync', stage='brain_sync', work_id=work.id,
               state='running', lease_expires_at=now()+timedelta(minutes=20), lease_token='private-lease-token',
               payload={'analysis_id':analysis.id,'credentials':'never-return-this','documents':{'a':{'document_id':'d1'}}}))
    db.add(Job(idempotency_key='old-failed', job_type='analyze', stage='analyze', work_id=work.id,
               state='blocked', last_error_message='旧失败已恢复'))
    db.commit()
    topic(tmp_path, monkeypatch, work.id)
    response = client.get('/api/v1/learning/status')
    assert response.status_code == 200
    result = response.json()
    assert response.headers['cache-control'] == 'no-store'
    assert result['counts']['knowledge'] == 1 and result['counts']['completed'] == 1
    assert result['knowledge']['items'][0]['title'] == '当前知识'
    assert result['activities'][0]['stage'] == '同步神经元知识'
    assert result['activities'][0]['creator'] == '设计博主'
    assert result['works'][0]['error'] is None
    assert 'never-return-this' not in response.text and 'private-lease-token' not in response.text


def test_finished_snapshot_cannot_mark_incomplete_work_as_learned(client, db, tmp_path, monkeypatch):
    _, work, _ = seed(db, complete=False)
    db.commit()
    topic(tmp_path, monkeypatch, work.id, stage='completed')
    result = client.get('/api/v1/learning/status').json()
    assert result['counts']['completed'] == 0 and result['counts']['knowledge'] == 0
    assert result['run']['phase_label'] != '学习完成'


def test_uncertain_review_and_inferred_activity_are_not_live(client, tmp_path, monkeypatch):
    topic(tmp_path, monkeypatch)
    media = tmp_path / 'data'
    monkeypatch.setattr(learning.settings, 'data_dir', media)
    frame = media / 'topic_review/tech-logo-20261018/12345678901/review-frame-00.jpg'
    frame.parent.mkdir(parents=True)
    frame.write_bytes(b'test-observation')
    result = client.get('/api/v1/learning/status').json()
    assert result['counts']['reviewed'] == 1 and result['counts']['selected'] == 0
    assert result['counts']['pending_review'] == 1
    assert result['activities'][0]['live'] is False
    assert result['activities'][0]['stage'] == '最近核对视频画面'


def test_empty_corrupt_and_unknown_runs_are_safe(client, tmp_path, monkeypatch):
    monkeypatch.setattr(learning, 'RUNTIME_ROOT', tmp_path)
    assert client.get('/api/v1/learning/status').json()['counts']['knowledge'] == 0
    path = topic(tmp_path, monkeypatch)
    (path/'study.json').write_text('{', encoding='utf-8')
    assert client.get('/api/v1/learning/status').json()['run']['record_warning']
    assert client.get('/api/v1/learning/status?run_id=../../douyin-session.json').status_code == 404


def test_fresh_worker_heartbeat_resolves_current_work_but_stale_one_does_not(client, tmp_path, monkeypatch):
    path = topic(tmp_path, monkeypatch)
    record = {'status':'running','stage':'核对视频画面','platform_work_id':'12345678901','heartbeat_at':now().isoformat(),
              'private_path':'do-not-return-this'}
    (path/'worker-activity.json').write_text(json.dumps(record), encoding='utf-8')
    response = client.get('/api/v1/learning/status')
    assert response.json()['activities'][0]['live'] is True
    assert response.json()['activities'][0]['creator'] == '设计博主'
    assert 'do-not-return-this' not in response.text
    record['heartbeat_at'] = (now()-timedelta(minutes=5)).isoformat()
    (path/'worker-activity.json').write_text(json.dumps(record), encoding='utf-8')
    assert not client.get('/api/v1/learning/status').json()['activities']


def test_learning_status_requires_existing_authentication(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr(learning, 'RUNTIME_ROOT', tmp_path)
    with TestClient(app) as visitor:
        assert visitor.get('/api/v1/learning/status').status_code == 401


def test_dashboard_does_not_load_full_analysis_or_media_for_completed_work(db, tmp_path, monkeypatch):
    from sqlalchemy import event
    _, work, analysis = seed(db)
    work.media_context = {'large_saved_media_context': 'x' * 100000}
    analysis.output = {'large_full_transcript': 'x' * 100000}
    knowledge(db, work, analysis, '当前知识')
    db.commit();db.expire_all()
    monkeypatch.setattr(learning, 'RUNTIME_ROOT', tmp_path)
    statements = []
    def observe(_conn, _cursor, sql, _parameters, _context, _many): statements.append(sql)
    event.listen(db.bind, 'before_cursor_execute', observe)
    try:
        result = learning.status(db, run_id='all')
    finally:
        event.remove(db.bind, 'before_cursor_execute', observe)
    assert result['counts']['completed'] == 1 and result['counts']['knowledge'] == 1
    assert result['knowledge']['items'][0]['title'] == '当前知识'
    assert all('analysis_runs.output' not in sql and 'works.media_context' not in sql for sql in statements)
