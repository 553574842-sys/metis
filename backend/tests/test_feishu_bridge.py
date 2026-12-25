"""Verify delivery/replay/offline behavior without Feishu, media or model calls."""
import importlib.util
import json
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app import feishu_bridge
from app.models import Analysis, Creator, InboxSubmission, Job, Key, Knowledge, Scan, Work

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('atlas_remote_queue', ROOT / 'integrations/openclaw/creator-atlas-learning/scripts/queue.py')
remote = importlib.util.module_from_spec(spec)
spec.loader.exec_module(remote)
URL = 'https://www.douyin.com/video/12345678901'


def test_durable_offline_queue_replay_and_single_desktop(tmp_path):
    path = tmp_path / 'inbox.db'
    inbox = remote.Inbox(path)
    first = inbox.submit('学习这个视频 ' + URL + '?from=share')
    assert not first['desktop_online']
    assert inbox.submit(URL)['item']['id'] == first['item']['id']
    inbox.db.close()
    inbox = remote.Inbox(path)
    worker = str(uuid4())
    packet = {'worker_id': worker, 'updates': [], 'service_ready': True}
    assert inbox.exchange(packet)['items'][0]['id'] == first['item']['id']
    with pytest.raises(ValueError, match='另一台电脑'):
        inbox.exchange({**packet, 'worker_id': str(uuid4())})
    with pytest.raises(ValueError):
        inbox.submit('https://www.douyin.com/user/someone')
    with pytest.raises(ValueError):
        inbox.submit(URL + ' https://v.douyin.com/Second/')


def test_desktop_registration_replays_without_new_jobs_and_exports_only_current_knowledge(db, monkeypatch, tmp_path):
    from app.config import settings
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_douyin_mode', 'browser')
    inbox = remote.Inbox(tmp_path / 'inbox.db')
    item = inbox.submit(URL)['item']
    worker = str(uuid4())
    packet = {'worker_id': worker, 'updates': [], 'service_ready': True}
    items = inbox.exchange(packet)['items']
    first = feishu_bridge.process_items(db, worker, items)
    assert len(first) == 1 and first[0]['progress']['stage'] == '等待采集素材'
    # Simulate a crash before acknowledging the cloud queue.
    repeated = feishu_bridge.process_items(db, worker, items)
    assert repeated[0]['work_id'] == first[0]['work_id']
    assert db.scalar(select(func.count()).select_from(Work)) == 1
    assert db.scalar(select(func.count()).select_from(Job)) == 1
    assert db.scalar(select(func.count()).select_from(InboxSubmission)) == 1
    assert db.scalar(select(func.count()).select_from(Analysis)) == 0
    result = inbox.exchange({**packet, 'updates': first})
    work = db.get(Work, first[0]['work_id'])
    for title in ['旧版本知识', '当前知识']:
        analysis = Analysis(work_id=work.id, status='success', provider='minimax', model='test')
        db.add(analysis); db.flush()
        db.add(Knowledge(work_id=work.id, analysis_id=analysis.id, item_type='method', title=title,
                         content_zh='页面设计方法', content_original='逐字来源', claim_kind='inference',
                         confidence=.9, source_segment_ids=[]))
    work.current_analysis_id = analysis.id
    work.processing_state = 'completed'
    db.commit()
    completed = feishu_bridge.process_items(db, worker, result['items'])
    assert [x['title'] for x in completed[0]['progress']['knowledge']] == ['当前知识']
    assert completed[0]['progress']['knowledge_count'] == 1
    assert inbox.exchange({**packet, 'updates': completed})['items'] == []
    assert inbox.status(item['id'][:8])['items'][0]['progress']['knowledge_done'] is True
    key = db.scalar(select(Key).where(Key.kind == 'integration'))
    assert key.scope == 'inbox' and key.csrf_hash is None


def test_offline_desktop_does_not_submit_or_claim_completion(db):
    result = feishu_bridge.process_items(db, str(uuid4()), [{'id': uuid4().hex, 'source_url': URL, 'work_id': None}], False)
    assert result == []
    assert db.scalar(select(func.count()).select_from(Work)) == 0
    assert db.scalar(select(func.count()).select_from(Job)) == 0


def test_submission_failures_back_off_and_stop_without_hammering(tmp_path, monkeypatch):
    inbox = remote.Inbox(tmp_path / 'inbox.db')
    item = inbox.submit(URL)['item']
    worker = str(uuid4())
    packet = {'worker_id': worker, 'updates': [], 'service_ready': True}
    failure = {'id': item['id'], 'work_id': None, 'progress': {'state': 'submission_failed',
               'retryable': True, 'retry_after_seconds': 900, 'error_code': 'PLATFORM_RATE_LIMITED'}}
    stamp = remote.time.time()
    for attempt in range(4):
        monkeypatch.setattr(remote.time, 'time', lambda: stamp + attempt * 4000)
        failure['delivery_id'] = uuid4().hex
        assert inbox.exchange({**packet, 'updates': [failure]})['items'] == []
        # A replay after an unacknowledged exchange must not consume another retry.
        assert inbox.exchange({**packet, 'updates': [failure]})['items'] == []
        assert inbox.db.execute('SELECT attempts FROM inbox').fetchone()[0] == attempt + 1
    monkeypatch.setattr(remote.time, 'time', lambda: stamp + 100000)
    assert inbox.exchange(packet)['items'] == []
    assert inbox.status()['items'][0]['progress']['error_code'] == 'PLATFORM_RATE_LIMITED'


def test_remote_mapping_cannot_export_an_unsubmitted_work(db, monkeypatch):
    from app.config import settings
    from app.pipeline import enqueue_link_capture
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_douyin_mode', 'browser')
    existing = enqueue_link_capture(db, URL)
    result = feishu_bridge.process_items(db, str(uuid4()), [{'id': uuid4().hex, 'source_url': URL, 'work_id': existing['work_id']}])
    assert result[0]['progress']['error_code'] == 'LOCAL_MAPPING_INVALID'
    assert db.scalar(select(func.count()).select_from(InboxSubmission)) == 0


def test_ssh_failure_never_exposes_remote_stderr(monkeypatch):
    class Failed:
        returncode = 1
        stdout = ''
        stderr = 'PRIVATE_AUTH_VALUE'
    monkeypatch.setattr(feishu_bridge.subprocess, 'run', lambda *a, **kw: Failed())
    with pytest.raises(feishu_bridge.BridgeError) as error:
        feishu_bridge.exchange({'ssh_host': 'mbti-response', 'remote_script': '/root/queue.py', 'worker_id': str(uuid4())}, [], True)
    assert str(error.value) == 'SSH_EXCHANGE_FAILED'
    assert 'PRIVATE_AUTH_VALUE' not in str(error.value)


def test_creator_request_is_opt_in_durable_and_replay_does_not_restart_history(db, monkeypatch, tmp_path):
    from app.config import settings
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_douyin_mode', 'browser')
    inbox = remote.Inbox(tmp_path / 'inbox.db')
    profile = 'https://www.douyin.com/user/MS4wLjABAAAA_test_author'
    item = inbox.submit_creator(profile, '测试博主')['item']
    assert inbox.submit_creator(profile)['item']['id'] == item['id']
    with pytest.raises(ValueError):
        inbox.submit(profile)  # Mobile/ordinary single-work submission cannot escalate to whole-account learning.
    worker = str(uuid4())
    packet = {'worker_id': worker, 'updates': [], 'service_ready': True}
    assert inbox.exchange(packet)['items'] == []  # An older bridge cannot consume creator requests.
    packet['accept_creator_requests'] = True
    incoming = inbox.exchange(packet)['items']
    update = feishu_bridge.process_items(db, worker, incoming)
    assert update[0]['progress']['state'] == 'tracking_registered'
    assert update[0]['progress']['knowledge_done'] is False
    assert update[0]['work_id'] is None
    creator = db.get(Creator, update[0]['creator_id'])
    assert creator.display_name == '测试博主' and creator.source_mode == 'real'
    assert creator.tracking_state == 'tracking' and creator.next_check_at is not None
    assert db.scalar(select(func.count()).select_from(Scan)) == 1
    # Simulate a completed history scan before a lost cloud acknowledgement is retried.
    scan = db.scalar(select(Scan));scan.status = 'completed'
    job = db.scalar(select(Job));job.state = 'completed'
    db.commit()
    repeated = feishu_bridge.process_items(db, worker, incoming)
    assert repeated[0]['creator_id'] == creator.id
    assert db.scalar(select(func.count()).select_from(Scan)) == 1
    assert db.scalar(select(func.count()).select_from(Creator)) == 1
    assert db.scalar(select(func.count()).select_from(InboxSubmission)) == 0
    assert inbox.exchange({**packet, 'updates': repeated})['items'] == []
    assert inbox.status(item['id'])['items'][0]['progress']['state'] == 'tracking_registered'
    inbox.db.close()


def test_creator_mapping_cannot_adopt_an_unsubmitted_account_or_invalid_url(db, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_douyin_mode', 'browser')
    worker = str(uuid4())
    for changed in [{'source_url': 'https://example.com/user/MS4wLjABAAAA_test_author'}, {'creator_id': str(uuid4())}]:
        item = {'id': uuid4().hex, 'request_kind': 'creator', 'work_id': None,
                'source_url': 'https://www.douyin.com/user/MS4wLjABAAAA_test_author', **changed}
        result = feishu_bridge.process_items(db, worker, [item])
        assert result[0]['progress']['state'] == 'submission_failed'
    assert db.scalar(select(func.count()).select_from(Creator)) == 0
    assert db.scalar(select(func.count()).select_from(Job)) == 0


def test_cloud_queue_additive_migration_preserves_old_work_request(tmp_path):
    import sqlite3
    path = tmp_path / 'old.db'
    with sqlite3.connect(path) as old:
        old.execute("CREATE TABLE inbox(id TEXT PRIMARY KEY,source_url TEXT UNIQUE,work_id TEXT,snapshot TEXT DEFAULT '{}',finished INTEGER DEFAULT 0,attempts INTEGER DEFAULT 0,next_attempt_at REAL DEFAULT 0,last_delivery_id TEXT DEFAULT '',created_at REAL,updated_at REAL)")
        identity = uuid4().hex
        old.execute('INSERT INTO inbox(id,source_url,created_at,updated_at) VALUES(?,?,1,1)', (identity, URL))
    queue = remote.Inbox(path)
    item = queue.status(identity)['items'][0]
    assert item['id'] == identity and item['source_url'] == URL
    assert 'request_kind' not in item
    queue.db.close()
