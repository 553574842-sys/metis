from datetime import timedelta
from sqlalchemy import select

from app import xhs_favorites
from app.config import settings
from app.db import now
from app.jobs import run_until_idle
from app.models import Creator, HookLabAnalysis, Scan, Work
from app.pipeline import enqueue_scan


def write_session(tmp_path, monkeypatch):
    path = tmp_path / 'xhs-session.json'
    path.write_text('{}', encoding='utf-8')
    monkeypatch.setattr(settings, 'xhs_session_file', path)
    return path


def test_status_and_auto_breakdown_toggle(client, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    status = client.get('/api/v1/xhs/favorites/status').json()
    assert status['session']['session_exists'] is False
    assert status['auto_breakdown'] == {'enabled': True, 'env_enabled': True, 'preference': True, 'hook_lab_enabled': True}
    off = client.post('/api/v1/xhs/favorites/auto-breakdown', json={'enabled': False}).json()
    assert off['enabled'] is False and off['preference'] is False and off['env_enabled'] is True
    assert client.get('/api/v1/xhs/favorites/status').json()['auto_breakdown']['enabled'] is False
    on = client.post('/api/v1/xhs/favorites/auto-breakdown', json={'enabled': True}).json()
    assert on['enabled'] is True
    monkeypatch.setattr(settings, 'favorites_auto_hook_lab', False)
    status = client.get('/api/v1/xhs/favorites/status').json()['auto_breakdown']
    assert status['env_enabled'] is False and status['enabled'] is False


def test_sync_requires_session_and_creates_favorites_and_board(client, db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'xhs_session_file', tmp_path / 'missing-session.json')
    missing = client.post('/api/v1/xhs/favorites/sync', json={'kind': 'favorites'})
    assert missing.status_code == 409 and missing.json()['error']['code'] == 'XHS_LOGIN_REQUIRED'
    write_session(tmp_path, monkeypatch)
    first = client.post('/api/v1/xhs/favorites/sync', json={'kind': 'favorites'})
    assert first.status_code == 200
    payload = first.json()
    assert payload['created'] is True and payload['status'] == 'queued'
    assert payload['collection']['kind'] == 'favorites' and payload['collection']['display_name'] == '我的小红书收藏'
    again = client.post('/api/v1/xhs/favorites/sync', json={'kind': 'favorites'}).json()
    assert again['creator_id'] == payload['creator_id'] and again['created'] is False
    bad = client.post('/api/v1/xhs/favorites/sync', json={'kind': 'board', 'board_id': 'not-an-id'})
    assert bad.status_code == 409 and bad.json()['error']['code'] == 'XHS_BOARD_INVALID'
    board_id = '0123456789abcdef01234567'
    board = client.post('/api/v1/xhs/favorites/sync', json={'kind': 'board', 'board_id': board_id, 'display_name': '巴黎机位'})
    assert board.status_code == 200 and board.json()['collection']['kind'] == 'board'
    assert board.json()['collection']['display_name'] == '巴黎机位' and board.json()['collection']['board_id'] == board_id
    db.expire_all()
    creators = db.scalars(select(Creator).where(Creator.platform == 'xiaohongshu')).all()
    assert {creator.platform_creator_id for creator in creators} == {'favorites', 'board:' + board_id}
    scans = db.scalars(select(Scan)).all()
    assert len(scans) == 2 and all(scan.status == 'queued' for scan in scans)
    status = client.get('/api/v1/xhs/favorites/status').json()
    assert status['totals']['collections'] == 2 and status['totals']['work_count'] == 0
    assert status['totals']['new_in_latest_scan'] == 0
    assert len(status['collections']) == 2 and all(item['latest_scan']['status'] == 'queued' for item in status['collections'])


def test_boards_and_verified_session_use_collector(client, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    write_session(tmp_path, monkeypatch)
    board_id = '0123456789abcdef01234567'

    class FakeAdapter:
        def session_status(self, verify=True):
            return {'session_exists': True, 'verified': True, 'logged_in': True, 'checked': 'user_me',
                    'nickname': '测试账号', 'user_id': '0123456789abcdef01234567'}

        def list_boards(self):
            return [{'board_id': board_id, 'name': '巴黎机位', 'note_count': 3}]

    monkeypatch.setattr(xhs_favorites, '_adapter', lambda: FakeAdapter())
    boards = client.get('/api/v1/xhs/favorites/boards').json()
    assert boards['items'] == [{'board_id': board_id, 'name': '巴黎机位', 'note_count': 3}]
    status = client.get('/api/v1/xhs/favorites/status?verify=true').json()
    assert status['session']['verified'] is True and status['session']['logged_in'] is True
    assert status['session']['nickname'] == '测试账号'


def test_works_list_shows_breakdown_status_for_favorites_only(client, db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    favorite = Creator(platform='xiaohongshu', platform_creator_id='favorites',
                       profile_url='', normalized_profile_url='xhs-collect:favorites',
                       display_name='我的小红书收藏', tracking_state='tracking', source_mode='mock',
                       access_state='xhs_favorites', next_check_at=now() + timedelta(days=1))
    normal = Creator(platform='xiaohongshu', platform_creator_id='normal-demo',
                     profile_url='', normalized_profile_url='https://example.invalid/mock/xiaohongshu/user/normal-demo',
                     display_name='普通账号', tracking_state='tracking', source_mode='mock',
                     next_check_at=now() + timedelta(days=1))
    db.add_all([favorite, normal])
    db.flush()
    enqueue_scan(db, favorite, 'history')
    enqueue_scan(db, normal, 'history')
    db.commit()
    run_until_idle()
    db.expire_all()
    favorite_works = db.scalars(select(Work).where(Work.creator_id == favorite.id)).all()
    normal_works = db.scalars(select(Work).where(Work.creator_id == normal.id)).all()
    assert favorite_works and normal_works
    assert len(db.scalars(select(HookLabAnalysis).where(HookLabAnalysis.work_id.in_([w.id for w in favorite_works]))).all()) == len(favorite_works)
    assert not db.scalars(select(HookLabAnalysis).where(HookLabAnalysis.work_id.in_([w.id for w in normal_works]))).all()
    items = {item['id']: item for item in client.get('/api/v1/works?limit=100').json()['items']}
    assert all(items[work.id]['hook_lab_status'] == 'completed' for work in favorite_works)
    assert all(items[work.id]['hook_lab_status'] == 'none' for work in normal_works)