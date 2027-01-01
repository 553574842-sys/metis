import json
from pathlib import Path

import pytest

from app.adapters import adapter_for, parse_profile
from app.config import settings
from app.podcasts import ApplePodcastsAdapter, XiaoyuzhouAdapter

FIXTURES = Path(__file__).parent / 'fixtures'
RSS = (FIXTURES / 'apple_podcast.rss').read_bytes()
XYZ = (FIXTURES / 'xiaoyuzhou_podcast.html').read_text(encoding='utf-8')
VTT = b'WEBVTT\n\n00:00:00.000 --> 00:00:01.000\n\xe5\x85\x88\xe4\xbf\x9d\xe5\xad\x98\xe6\x9d\xa5\xe6\xba\x90\xef\xbc\x8c\xe5\x86\x8d\xe6\x95\xb4\xe7\x90\x86\xe8\xa7\x82\xe7\x82\xb9\xe3\x80\x82\n'


@pytest.fixture
def podcast_enabled(monkeypatch):
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_apple_podcasts_mode', 'feed')
    monkeypatch.setattr(settings, 'adapter_xiaoyuzhou_mode', 'feed')


def test_podcast_profile_urls_are_recognized():
    apple = parse_profile('https://podcasts.apple.com/us/podcast/fixture/id1234567890')
    assert apple['platform'] == 'apple_podcasts' and apple['platform_creator_id'] == '1234567890'
    xyz = parse_profile('https://www.xiaoyuzhoufm.com/podcast/6400c087b28c5cee26c7f2d6')
    assert xyz['platform'] == 'xiaoyuzhou' and xyz['platform_creator_id'] == '6400c087b28c5cee26c7f2d6'
    feed = parse_profile('https://feed.xyzfm.space/jwcb9y9vba78')
    assert feed['platform_creator_id'].startswith('feed:https://feed.xyzfm.space/')


def test_apple_lookup_rss_transcript_and_pagination(podcast_enabled, monkeypatch):
    def fake_fetch(url, limit=8 * 1024 * 1024):
        if 'itunes.apple.com/lookup' in url:
            return json.dumps({'results': [{'feedUrl': 'https://feeds.example.invalid/show.xml', 'collectionName': 'Fixture Show', 'artistName': 'Host'}]}).encode()
        if url.endswith('show.xml'):
            return RSS
        if url.endswith('ep1.vtt'):
            return VTT
        raise AssertionError(url)
    monkeypatch.setattr('app.podcasts.fetch_bytes', fake_fetch)
    adapter = ApplePodcastsAdapter()
    page = adapter.list_creator_works('1234567890')
    assert [item['content_type'] for item in page['works']] == ['audio', 'audio']
    assert page['next_cursor'] is None
    first = page['works'][0]['platform_work_id']
    detail = adapter.fetch_work_detail(first)
    assert detail['title'] == '第一集 整理资料' and detail['content_type'] == 'audio'
    assert adapter.obtain_authorized_media(first)[0]['urls'] == ['https://cdn.example.invalid/ep1.mp3']
    assert '先保存来源' in adapter.fetch_transcript(first)
    assert adapter.fetch_transcript(page['works'][1]['platform_work_id']) == ''
    link = adapter.normalize_source_url('https://podcasts.apple.com/us/podcast/fixture/id1234567890?i=111')
    assert link['platform_work_id'] == first


def test_xiaoyuzhou_public_page_skips_paid_episode(podcast_enabled, monkeypatch):
    monkeypatch.setattr('app.podcasts.fetch_bytes', lambda url, limit=8 * 1024 * 1024: XYZ.encode())
    adapter = XiaoyuzhouAdapter()
    page = adapter.list_creator_works('6400c087b28c5cee26c7f2d6')
    assert len(page['works']) == 1
    detail = adapter.fetch_work_detail(page['works'][0]['platform_work_id'])
    assert detail['title'] == '公开的一集'
    assert detail['original_url'].endswith('/episode/67f68c55623bc78c3997ac0e')
    media = adapter.obtain_authorized_media(page['works'][0]['platform_work_id'])
    assert media[0]['urls'][0].startswith('https://media.xyzcdn.net/')
    assert adapter.fetch_transcript(page['works'][0]['platform_work_id']) == ''


def test_podcast_adapters_are_registered(podcast_enabled):
    assert isinstance(adapter_for('apple_podcasts', 'real'), ApplePodcastsAdapter)
    assert isinstance(adapter_for('xiaoyuzhou', 'real'), XiaoyuzhouAdapter)


def test_podcast_settings_card_needs_no_login(client):
    saved = client.post('/api/v1/settings/platforms', json={'platform': 'apple_podcasts', 'enabled': True})
    assert saved.status_code == 200
    body = saved.json()
    assert body['apple_podcasts']['enabled'] is True and body['apple_podcasts']['auth_kind'] == 'none'
    assert body['requests_enabled'] is True
