import json

import pytest
from sqlalchemy import select

from app.adapters import ProcessingError
from app.config import settings
from app.models import Creator, Work
from app.saved_sync import list_saved, profile_scan_allowed, reject_profile_add, sync_saved
from app.pipeline import enqueue


def test_other_creator_profiles_are_rejected_by_default(client):
    response = client.post('/api/v1/creators', json={'profile_url': 'https://www.youtube.com/@MetisFixture'})
    assert response.status_code == 422
    assert '收藏' in response.text
    podcast = client.post('/api/v1/creators', json={'profile_url': 'https://podcasts.apple.com/podcast/id123456789'})
    assert podcast.status_code in {200, 409, 422}


def test_profile_scan_guard_keeps_mock_and_own_favorites():
    mock = Creator(platform='douyin', source_mode='mock', access_state='mock')
    saved = Creator(platform='youtube', source_mode='real', access_state='own_saved')
    other = Creator(platform='youtube', source_mode='real', access_state='available', platform_creator_id='@other')
    xhs = Creator(platform='xiaohongshu', source_mode='real', platform_creator_id='favorites', access_state='xhs_favorites')
    assert profile_scan_allowed(mock)
    assert profile_scan_allowed(saved)
    assert profile_scan_allowed(xhs)
    assert not profile_scan_allowed(other)
    with pytest.raises(ProcessingError):
        reject_profile_add({'platform': 'reddit', 'normalized_profile_url': 'https://www.reddit.com/r/MetisFixture'})


def test_saved_lists_use_fixtures(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_youtube_mode', 'feed')
    monkeypatch.setattr(settings, 'adapter_twitter_mode', 'feed')
    monkeypatch.setattr(settings, 'adapter_reddit_mode', 'browser')
    monkeypatch.setattr(settings, 'adapter_instagram_mode', 'browser')
    monkeypatch.setattr(settings, 'adapter_tiktok_mode', 'browser')
    monkeypatch.setattr(settings, 'adapter_bilibili_mode', 'browser')
    monkeypatch.setattr(settings, 'twitter_request_interval', 0)
    monkeypatch.setattr(settings, 'browser_request_interval', 0)
    cookie = tmp_path / 'youtube-cookies.txt'
    cookie.write_text('# Netscape HTTP Cookie File\n', encoding='utf-8')
    monkeypatch.setattr(settings, 'youtube_cookie_file', str(cookie))
    for platform, name in (('bilibili', 'SESSDATA'), ('instagram', 'sessionid'), ('tiktok', 'sessionid')):
        session = tmp_path / f'{platform}.json'
        cookies = [{'name': name, 'value': 'fixture', 'domain': '.example', 'path': '/'}]
        if platform == 'bilibili':
            cookies.append({'name': 'DedeUserID', 'value': '123456', 'domain': '.bilibili.com', 'path': '/'})
        session.write_text(json.dumps({'cookies': cookies}), encoding='utf-8')
        monkeypatch.setattr(settings, f'{platform}_session_file', session)
    monkeypatch.setattr('app.browser_platforms.ROOT', tmp_path)

    youtube = list_saved('youtube', {'youtube': lambda url, opts: {'entries': [{'id': 'abcdefghijk', 'title': '喜欢'}]}})
    assert youtube[0]['platform_work_id'] == 'abcdefghijk'

    def bili(url, opts):
        return {'entries': [{'id': 'BV1xx411c7mD', 'title': '收藏视频'}]}
    original_browser = __import__('app.browser_platforms', fromlist=['BrowserPlatformAdapter']).BrowserPlatformAdapter._browser
    monkeypatch.setattr('app.browser_platforms.BrowserPlatformAdapter._browser',
                        lambda self, action, url: {'works': [], 'hrefs': ['https://space.bilibili.com/123456/favlist?fid=99']})
    bili_items = list_saved('bilibili', {'bilibili': bili})
    assert bili_items[0]['platform_work_id'] == 'BV1xx411c7mD'
    monkeypatch.setattr('app.browser_platforms.BrowserPlatformAdapter._browser', original_browser)

    class Bookmarks:
        async def bookmarks(self, limit=20):
            yield {'id': '12345678901', 'text': '自己的书签', 'author': 'me', 'images': []}
    twitter = list_saved('twitter', {'twitter': Bookmarks()})
    assert twitter[0]['platform_work_id'] == '12345678901'

    instagram = list_saved('instagram', {'instagram': lambda request: {'ok': True, 'result': {
        'works': [{'platform_work_id': 'AbCde12345', 'original_url': 'https://www.instagram.com/p/AbCde12345/'}]}}})
    assert instagram[0]['content_type'] == 'image'

    tiktok = list_saved('tiktok', {'tiktok': lambda request: {'ok': True, 'result': {
        'works': [{'platform_work_id': '7123456789012345678', 'original_url': 'https://www.tiktok.com/@me/video/7123456789012345678'}]}}})
    assert tiktok[0]['platform_work_id'] == '7123456789012345678'

    reddit = list_saved('reddit', {'reddit': lambda request: {'ok': True, 'result': {'works': [{
        'platform_work_id': 'abc123', 'content_type': 'text', 'title': '已保存',
        'original_url': 'https://www.reddit.com/comments/abc123'}]}}})
    assert reddit[0]['title'] == '已保存'


def test_saved_sync_creates_only_new_works(db, monkeypatch):
    monkeypatch.setattr('app.saved_sync.list_saved', lambda platform, hooks=None: [
        {'platform_work_id': 'abcdefghijk', 'content_type': 'video', 'original_url': 'https://www.youtube.com/watch?v=abcdefghijk', 'title': '喜欢'}])
    creator = Creator(platform='youtube', platform_creator_id='saved', profile_url='', normalized_profile_url='saved:youtube',
                      display_name='我的收藏', source_mode='real', tracking_state='stopped', access_state='own_saved')
    db.add(creator)
    db.flush()
    job = enqueue(db, 'saved-test', 'sync_saved', creator.id, payload={'platform': 'youtube', 'processing_mode': 'text'})
    db.commit()
    sync_saved(db, job)
    works = db.scalars(select(Work).where(Work.platform == 'youtube')).all()
    assert len(works) == 1 and works[0].platform_work_id == 'abcdefghijk'
    job.state = 'running'
    sync_saved(db, job)
    assert len(db.scalars(select(Work).where(Work.platform == 'youtube')).all()) == 1
