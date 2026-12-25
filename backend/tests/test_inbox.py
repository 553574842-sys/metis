import json
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text

from app import inbox
from app.config import settings
from app.db import now
from app.main import app
from app.models import Analysis, InboxSubmission, Job, Key, Knowledge, Work
from app.security import digest

ORIGIN = 'https://atlas.example.ts.net'


@pytest.fixture(autouse=True)
def inbox_environment(tmp_path, monkeypatch):
    inbox.attempts.clear()
    monkeypatch.setattr(settings, 'local_passwordless', True)
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_douyin_mode', 'browser')
    path = tmp_path / 'connection.json'
    path.write_text(json.dumps({'url': ORIGIN}), encoding='utf-8')
    monkeypatch.setattr(inbox, 'CONNECTION_FILE', path)


@pytest.fixture
def desktop():
    with TestClient(app, base_url='http://127.0.0.1:8000', client=('127.0.0.1', 43001)) as client:
        result = client.post('/api/v1/auth/local')
        assert result.status_code == 200
        client.headers['X-CSRF-Token'] = result.json()['csrf_token']
        yield client


def connect(desktop, phone):
    pairing = desktop.post('/api/v1/inbox/pairings')
    assert pairing.status_code == 200
    assert pairing.headers['cache-control'] == 'no-store'
    phone.headers['Origin'] = ORIGIN
    phone.headers['Sec-Fetch-Site'] = 'same-origin'
    response = phone.post('/api/inbox/pair', json={'code': pairing.json()['code']})
    assert response.status_code == 200
    phone.headers['X-CSRF-Token'] = phone.cookies[inbox.CSRF_COOKIE]
    return pairing.json()['code']


@pytest.fixture
def phone(desktop):
    with TestClient(app, base_url=ORIGIN, client=('100.64.0.5', 43002)) as client:
        connect(desktop, client)
        yield client


def submit(phone, identity='12345678901'):
    return phone.post('/api/inbox/submissions', json={'share_text': f'分享文案 https://www.douyin.com/video/{identity} 复制观看'})


def test_phone_pairing_is_one_use_secure_and_cannot_access_admin(desktop, phone, db):
    profile = phone.get('/api/inbox/me')
    assert profile.status_code == 200 and profile.json()['local'] is False
    assert profile.headers['cache-control'] == 'no-store'
    assert phone.cookies.jar._cookies['atlas.example.ts.net']['/'][inbox.COOKIE].secure is True
    assert phone.get('/api/v1/overview').status_code == 401
    assert phone.post('/api/v1/works/capture-link', json={'share_text': 'anything'}).status_code == 401
    token = phone.cookies[inbox.COOKIE]
    assert phone.get('/api/v1/knowledge/search', headers={'Authorization': 'Bearer ' + token}).status_code == 401
    phone.cookies.set('atlas_session', token)
    assert phone.get('/api/v1/overview').status_code == 401
    phone.cookies.delete('atlas_session')
    row = db.scalar(select(Key).where(Key.kind == 'inbox_device'))
    assert row.scope == 'inbox' and row.key_hash == digest(token)
    assert token not in desktop.get('/api/v1/inbox/devices').text


def test_submission_deduplicates_and_uses_existing_queue_without_cloud_calls(phone, db):
    first, second = submit(phone), submit(phone)
    assert first.status_code == second.status_code == 200
    assert first.json()['existing'] is False and second.json()['existing'] is True
    assert first.json()['work_id'] == second.json()['work_id']
    assert db.scalar(select(func.count()).select_from(Work)) == 1
    assert db.scalar(select(func.count()).select_from(InboxSubmission)) == 1
    assert db.scalar(select(func.count()).select_from(Job)) == 1
    job = db.scalar(select(Job))
    assert job.state == 'queued' and job.job_type == 'capture' and job.payload['single_capture'] is True
    assert db.scalar(select(func.count()).select_from(Analysis)) == 0
    detail = phone.get('/api/inbox/submissions/' + first.json()['work_id'])
    assert detail.json()['stage'] == '等待采集素材' and not detail.json()['knowledge_done']
    assert 'lease_token' not in detail.text and 'payload' not in detail.text


def test_each_phone_can_only_read_its_submitted_works(desktop, phone):
    work_id = submit(phone).json()['work_id']
    with TestClient(app, base_url=ORIGIN, client=('100.64.0.6', 43003)) as other:
        connect(desktop, other)
        assert other.get('/api/inbox/submissions').json()['total'] == 0
        assert other.get('/api/inbox/submissions/' + work_id).status_code == 404
        assert submit(other).json()['existing'] is True
        assert other.get('/api/inbox/submissions/' + work_id).status_code == 200
    assert desktop.get('/api/inbox/submissions').json()['total'] == 2


def test_only_current_successful_knowledge_is_visible(phone, db):
    work = db.get(Work, submit(phone).json()['work_id'])
    for label, status in [('旧知识', 'success'), ('当前知识', 'success')]:
        analysis = Analysis(work_id=work.id, status=status, provider='minimax', model='test')
        db.add(analysis); db.flush()
        db.add(Knowledge(work_id=work.id, analysis_id=analysis.id, item_type='method', title=label,
                         content_zh='学习的方法', content_original='逐字原文', claim_kind='source_claim', confidence=.9,
                         source_segment_ids=[]))
    work.current_analysis_id = analysis.id
    work.processing_state = 'analyzing'
    db.commit()
    path = '/api/inbox/submissions/' + work.id
    assert phone.get(path).json()['knowledge'] == []
    work.processing_state = 'completed'
    db.add(Job(idempotency_key='brain-current', job_type='brain_sync', stage='brain_sync', work_id=work.id,
               state='blocked', payload={'analysis_id': analysis.id, 'credentials': 'never-expose'},
               last_error_message='同步需处理'))
    db.commit()
    result = phone.get(path).json()
    assert result['knowledge_done'] and result['knowledge_count'] == 1
    assert result['knowledge'][0]['title'] == '当前知识'
    assert result['knowledge'][0]['evidence'] == '逐字原文'
    assert result['brain_state'] == 'blocked' and result['error'] is None
    assert 'never-expose' not in json.dumps(result)


def test_mutations_require_origin_and_csrf(phone):
    assert submit(phone).status_code == 200
    assert phone.post('/api/inbox/submissions', json={'share_text': 'x'}, headers={'Origin': 'https://evil.invalid'}).status_code == 403
    assert phone.post('/api/inbox/submissions', json={'share_text': 'x'}, headers={'X-CSRF-Token': ''}).status_code == 403
    assert phone.post('/api/inbox/disconnect', headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403
    assert phone.get('/api/inbox/me', headers={'Host': 'evil.invalid'}).status_code == 403


def test_pairing_code_replay_expiry_rotation_and_rate_limit(desktop, db):
    with TestClient(app, base_url=ORIGIN, client=('100.64.0.8', 43004)) as phone:
        code = connect(desktop, phone)
        assert phone.post('/api/inbox/pair', json={'code': code}).status_code == 401
        expired = desktop.post('/api/v1/inbox/pairings').json()['code']
        row = db.scalar(select(Key).where(Key.key_hash == digest('inbox-pair:' + expired)))
        row.expires_at = now() - timedelta(seconds=1); db.commit()
        assert phone.post('/api/inbox/pair', json={'code': expired}).status_code == 401
        old = desktop.post('/api/v1/inbox/pairings').json()['code']
        new = desktop.post('/api/v1/inbox/pairings').json()['code']
        assert old != new
        assert phone.post('/api/inbox/pair', json={'code': old}).status_code == 401
        for _ in range(4):
            phone.post('/api/inbox/pair', json={'code': '00000000'})
        assert phone.post('/api/inbox/pair', json={'code': new}).status_code == 429


def test_revocation_disconnect_and_expired_device_stop_access(desktop, phone, db):
    device = db.scalar(select(Key).where(Key.kind == 'inbox_device'))
    assert desktop.post('/api/v1/inbox/devices/' + device.id + '/revoke').status_code == 200
    assert phone.get('/api/inbox/me').status_code == 401
    connect(desktop, phone)
    assert phone.post('/api/inbox/disconnect', json={}).status_code == 200
    assert phone.get('/api/inbox/submissions').status_code == 401
    connect(desktop, phone)
    token = phone.cookies[inbox.COOKIE]
    device = db.scalar(select(Key).where(Key.key_hash == digest(token)))
    device.expires_at = now() - timedelta(seconds=1); db.commit()
    assert phone.get('/api/inbox/me').status_code == 401


def test_invalid_links_and_remote_pairing_management_are_rejected(desktop, phone, db):
    for link in ['https://example.com/video/12345678901', 'file:///C:/Windows/win.ini', '没有链接']:
        response = phone.post('/api/inbox/submissions', json={'share_text': link})
        assert response.status_code == 409 and response.json()['error']['code'] == 'SOURCE_URL_INVALID'
    assert db.scalar(select(func.count()).select_from(Work)) == 0
    assert phone.post('/api/v1/inbox/pairings').status_code == 401
    assert phone.get('/api/v1/inbox/devices').status_code == 401
    assert desktop.post('/api/v1/inbox/pairings', headers={'X-Forwarded-For': '100.64.0.5'}).status_code == 401


def test_pairing_rejects_cross_origin_and_unconfigured_connection(desktop, monkeypatch):
    code = desktop.post('/api/v1/inbox/pairings').json()['code']
    with TestClient(app, base_url=ORIGIN, client=('100.64.0.9', 43005)) as phone:
        assert phone.post('/api/inbox/pair', json={'code': code}, headers={'Origin': 'https://evil.invalid'}).status_code == 403
        monkeypatch.setattr(inbox, 'CONNECTION_FILE', inbox.CONNECTION_FILE.parent / 'missing.json')
        assert phone.post('/api/inbox/pair', json={'code': code}, headers={'Origin': ORIGIN}).status_code == 403


@pytest.mark.parametrize('backup_version', ['0002', '0003'])
def test_submission_provenance_restores_without_reactivating_phone(phone, tmp_path, backup_version):
    from app.backup import create_backup, restore_backup
    work_id = submit(phone).json()['work_id']
    backup = create_backup()
    directory = Path(backup['directory'])
    manifest_path = directory / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    assert manifest['schema_version'] == '0006'
    manifest['schema_version'] = backup_version
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    destination = tmp_path / 'restored'
    target_url = 'sqlite:///' + (destination / 'restored.db').as_posix()
    result = restore_backup(directory, destination, target_url)
    assert result['credentials_restored'] is False
    target = create_engine(target_url)
    with target.connect() as connection:
        assert connection.scalar(text('select count(*) from inbox_submissions')) == 1
        assert connection.scalar(text('select work_id from inbox_submissions')) == work_id
        assert connection.scalar(text('select count(*) from api_keys')) == 0
        assert connection.scalar(text('select version_num from alembic_version')) == '0006'
    target.dispose()
