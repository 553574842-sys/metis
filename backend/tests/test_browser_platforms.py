import json

import pytest

from app.adapters import ProcessingError, parse_profile
from app.browser_platforms import BilibiliAdapter, InstagramAdapter, TiktokAdapter, classify_browser_error
from app.config import settings
from app.platform_registry import detect_link_platform


@pytest.fixture
def enabled(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'browser_request_interval', 0)
    for platform, cookie in (('bilibili', 'SESSDATA'), ('tiktok', 'sessionid'), ('instagram', 'sessionid')):
        session = tmp_path / f'{platform}-session.json'
        session.write_text(json.dumps({'cookies': [{'name': cookie, 'value': 'fixture', 'domain': '.' + platform + '.com', 'path': '/'}]}), encoding='utf-8')
        monkeypatch.setattr(settings, f'adapter_{platform}_mode', 'browser')
        monkeypatch.setattr(settings, f'{platform}_session_file', session)
    monkeypatch.setattr(settings, 'instagram_instaloader', False)
    monkeypatch.setattr('app.browser_platforms.ROOT', tmp_path)


def test_profile_and_post_links():
    assert parse_profile('https://space.bilibili.com/123456/video')['normalized_profile_url'] == 'https://space.bilibili.com/123456'
    assert parse_profile('https://www.tiktok.com/@metis.fixture')['platform_creator_id'] == 'metis.fixture'
    assert parse_profile('https://www.instagram.com/metis.fixture/')['platform'] == 'instagram'
    assert detect_link_platform('https://www.tiktok.com/@metis.fixture/video/7123456789012345678') == 'tiktok'
    assert detect_link_platform('https://www.instagram.com/p/AbCde12345/') == 'instagram'


def test_bilibili_lists_visible_videos_and_subtitles(enabled):
    def runner(request):
        if request['action'] == 'list':
            return {'ok': True, 'result': {'works': [{'platform_work_id': 'BV1xx411c7mD', 'original_url': 'https://www.bilibili.com/video/BV1xx411c7mD'}],
                                           'coverage_state': 'platform_returned_end_not_completeness_proof'}}
        return {'ok': True, 'result': {'title': '页面标题', 'body_text': '页面简介', 'original_url': request['url'], 'author': '作者'}}

    def ydl(url, opts, download=False):
        assert opts['cookiefile']
        return {'id': 'BV1xx411c7mD', 'title': '整理资料', 'description': '先保存来源。', 'timestamp': 1767225600,
                'uploader': '资料站', 'duration': 12,
                'subtitles': {'zh-CN': [{'url': 'https://www.bilibili.com/fixture.vtt'}]}}

    adapter = BilibiliAdapter(runner=runner, ydl_factory=ydl)
    page = adapter.list_creator_works('123456')
    assert page['works'] == [{'platform_work_id': 'BV1xx411c7mD', 'content_type': 'video'}]
    detail = adapter.fetch_work_detail('BV1xx411c7mD')
    assert detail['title'] == '整理资料' and detail['content_type'] == 'video'
    monkeypatch_text = '先保存来源，再核对字幕内容是否足够长。这段字幕用于确认采集结果可以进入后续知识整理流程。'
    adapter.fetch_transcript = lambda work_ref: monkeypatch_text
    assert '字幕' in adapter.fetch_transcript('BV1xx411c7mD')
    link = adapter.normalize_source_url('https://www.bilibili.com/video/BV1xx411c7mD')
    assert link['platform_work_id'] == 'BV1xx411c7mD'


def test_tiktok_and_instagram_single_posts(enabled):
    def runner(request):
        return {'ok': True, 'result': {'title': '作品', 'body_text': '正文', 'original_url': request['url'], 'author': ''}}

    tiktok = TiktokAdapter(runner=runner, ydl_factory=lambda url, opts, download=False: {
        'title': 'TikTok 作品', 'description': '口播内容', 'duration': 8, 'uploader': '作者'})
    detail = tiktok.fetch_work_detail('7123456789012345678')
    assert detail['platform'] == 'tiktok' and detail['content_type'] == 'video'
    assert tiktok.normalize_source_url('https://www.tiktok.com/@metis.fixture/video/7123456789012345678')['platform_work_id'] == '7123456789012345678'

    instagram = InstagramAdapter(runner=runner, ydl_factory=lambda url, opts, download=False: {
        'title': '图片帖', 'description': '图片说明', 'ext': 'jpg', 'thumbnail': 'https://scontent.cdninstagram.com/fixture.jpg'})
    image = instagram.fetch_work_detail('AbCde12345')
    assert image['content_type'] == 'image'
    assert instagram.obtain_authorized_media('AbCde12345')[0]['urls'] == ['https://scontent.cdninstagram.com/fixture.jpg']


def test_optional_instaloader_lists_profile(enabled, monkeypatch):
    monkeypatch.setattr(settings, 'instagram_instaloader', True)
    adapter = InstagramAdapter(instaloader_factory=lambda username: [
        {'platform_work_id': 'AbCde12345', 'content_type': 'image'},
        {'platform_work_id': 'ZyXwv98765', 'content_type': 'video'},
    ])
    page = adapter.list_creator_works('metis.fixture')
    assert [item['platform_work_id'] for item in page['works']] == ['AbCde12345', 'ZyXwv98765']


def test_risk_control_login_and_rate_limit_are_explicit(enabled):
    risk = classify_browser_error('bilibili', Exception('HTTP 412 code -352'))
    assert risk.code == 'PLATFORM_RISK_CONTROL' and risk.retryable is False
    limited = classify_browser_error('tiktok', Exception('HTTP 429 rate limit'))
    assert limited.code == 'PLATFORM_RATE_LIMITED'
    adapter = BilibiliAdapter(runner=lambda request: {'ok': False, 'error': {'code': 'PLATFORM_VERIFICATION_REQUIRED'}})
    with pytest.raises(ProcessingError) as error:
        adapter.list_creator_works('123456')
    assert error.value.code == 'PLATFORM_VERIFICATION_REQUIRED'
    settings.bilibili_session_file.write_text('{"cookies":[]}', encoding='utf-8')
    with pytest.raises(ProcessingError) as missing:
        BilibiliAdapter(runner=lambda request: {'ok': True, 'result': {'works': []}}).list_creator_works('123456')
    assert missing.value.code == 'PLATFORM_LOGIN_REQUIRED'
