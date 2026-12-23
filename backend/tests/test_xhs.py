import pytest

from app.adapters import MockAdapter, ProcessingError, XiaohongshuAdapter, adapter_for, capabilities, parse_profile
from app.config import settings
from app.xhs import BrowserXhsAdapter, remember_token

NOTE = 'a1b2c3d4e5f6a7b8c9d0e1f2'
CREATOR = 'f1e2d3c4b5a6978879685746'
NOTE_URL = f'https://www.xiaohongshu.com/explore/{NOTE}?xsec_token=ABtoken123&xsec_source=pc_user'


@pytest.fixture
def browser_enabled(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_xhs_mode', 'browser')
    monkeypatch.setattr(settings, 'xhs_token_file', tmp_path / 'tokens.json')
    return settings


def test_default_stays_restricted(monkeypatch):
    monkeypatch.setattr(settings, 'platform_requests_enabled', False)
    monkeypatch.setattr(settings, 'adapter_xhs_mode', 'mock')
    with pytest.raises(ProcessingError) as error:
        XiaohongshuAdapter().list_creator_works(CREATOR)
    assert error.value.code == 'ACCESS_NOT_CONFIGURED'
    assert isinstance(adapter_for('xiaohongshu'), MockAdapter)


def test_browser_mode_routes_to_collector(browser_enabled, monkeypatch):
    adapter = XiaohongshuAdapter()
    monkeypatch.setattr(BrowserXhsAdapter, '_request', lambda self, action, identity, cursor=None: {
        'works': [{'platform_work_id': NOTE, 'content_type': 'image'}], 'next_cursor': None,
        'coverage_state': 'platform_returned_end_not_completeness_proof'})
    page = adapter.list_creator_works(CREATOR)
    assert page['works'] == [{'platform_work_id': NOTE, 'content_type': 'image'}]


def test_capabilities_report_verified_browser(browser_enabled):
    row = capabilities()[1]
    assert row['platform'] == 'xiaohongshu'
    assert row['real_status'] == 'limited'
    assert row['capabilities']['list_works'] == 'browser_session'
    assert '已真实验证' in row['message']


def test_normalize_source_url_direct_link(browser_enabled):
    result = BrowserXhsAdapter().normalize_source_url(f'分享文案 {NOTE_URL} 看看这个')
    assert result['platform_work_id'] == NOTE
    assert result['link_validation'] == 'identity_resolved'
    assert settings.xhs_token_file.exists()
    import json
    cached = json.loads(settings.xhs_token_file.read_text(encoding='utf-8'))[NOTE]
    assert cached['token'] == 'ABtoken123'
    assert cached['source'] == 'pc_user'


def test_normalize_source_url_keeps_token_source(browser_enabled):
    url = f'https://www.xiaohongshu.com/explore/{NOTE}?xsec_token=ABfeed456&xsec_source=pc_feed'
    BrowserXhsAdapter().normalize_source_url(url)
    import json
    cached = json.loads(settings.xhs_token_file.read_text(encoding='utf-8'))[NOTE]
    assert cached['source'] == 'pc_feed'


def test_normalize_source_url_rejects_non_note(browser_enabled):
    for text in ['没有链接', f'https://www.xiaohongshu.com/user/profile/{CREATOR}',
                 'https://example.com/explore/' + NOTE]:
        with pytest.raises(ProcessingError) as error:
            BrowserXhsAdapter().normalize_source_url(text)
        assert error.value.code == 'SOURCE_URL_INVALID'


def test_remember_token_ignores_invalid_input(browser_enabled):
    remember_token('123', 'ABtoken')
    remember_token(NOTE, 'bad token!')
    assert not settings.xhs_token_file.exists()


def test_list_creator_works_validates_identity_and_cursor(browser_enabled, monkeypatch):
    adapter = BrowserXhsAdapter()
    monkeypatch.setattr(adapter, '_request', lambda action, identity, cursor=None: {
        'works': [{'platform_work_id': '123'}], 'next_cursor': None, 'coverage_state': 'end'})
    with pytest.raises(ProcessingError) as error:
        adapter.list_creator_works(CREATOR)
    assert error.value.code == 'PLATFORM_SCHEMA_CHANGED'
    monkeypatch.setattr(adapter, '_request', lambda action, identity, cursor=None: {
        'works': [], 'next_cursor': 'same', 'coverage_state': 'more_available'})
    with pytest.raises(ProcessingError) as error:
        adapter.list_creator_works(CREATOR, 'same')
    assert error.value.code == 'PLATFORM_CURSOR_STALLED'
    with pytest.raises(ProcessingError) as error:
        adapter.list_creator_works('not-an-id')
    assert error.value.code == 'COLLECTOR_INPUT_INVALID'


def _detail(**overrides):
    value = {'platform_work_id': NOTE, 'content_type': 'image', 'original_url': NOTE_URL,
             'title': '标题', 'body_text': '正文', 'hashtags': ['话题'], 'published_at': 1697000000,
             'media': [{'asset_type': 'image', 'order': 0, 'urls': ['https://sns-img.xhscdn.com/a.jpg']}]}
    value.update(overrides)
    return value


def test_fetch_work_detail_whitelists_and_caches_media(browser_enabled, monkeypatch):
    adapter = BrowserXhsAdapter()
    monkeypatch.setattr(adapter, '_request', lambda action, identity, cursor=None: _detail())
    content = adapter.fetch_work_detail(NOTE)
    assert content['platform'] == 'xiaohongshu'
    assert content['platform_work_id'] == NOTE
    assert content['published_at'].year == 2023
    assert 'media' not in content
    assert adapter.obtain_authorized_media(NOTE)[0]['urls'] == ['https://sns-img.xhscdn.com/a.jpg']


def test_parse_profile_recognizes_xhs_board_and_favorites():
    board = parse_profile(f'https://www.xiaohongshu.com/board/{NOTE}?source=web_user_page')
    assert board['platform'] == 'xiaohongshu'
    assert board['platform_creator_id'] == 'board:' + NOTE
    assert board['normalized_profile_url'] == f'https://www.xiaohongshu.com/board/{NOTE}'
    favorites = parse_profile(f'https://www.xiaohongshu.com/user/profile/{CREATOR}?tab=fav&subTab=note')
    assert favorites['platform_creator_id'] == 'favorites'
    assert favorites['normalized_profile_url'] == f'https://www.xiaohongshu.com/user/profile/{CREATOR}?tab=fav'
    profile = parse_profile(f'https://www.xiaohongshu.com/user/profile/{CREATOR}?xsec_token=x')
    assert profile['platform_creator_id'] == CREATOR
    assert profile['normalized_profile_url'] == f'https://www.xiaohongshu.com/user/profile/{CREATOR}'
    with pytest.raises(ValueError):
        parse_profile('https://www.xiaohongshu.com/board/not-an-id')
    with pytest.raises(ValueError):
        parse_profile(f'https://www.xiaohongshu.com/board/{NOTE}', platform='douyin')


def test_list_creator_works_routes_favorites_sources(browser_enabled, monkeypatch):
    seen = []

    def fake_request(self, action, identity, cursor=None):
        seen.append((action, identity, cursor))
        return {'works': [{'platform_work_id': NOTE, 'content_type': 'image'}], 'next_cursor': None,
                'coverage_state': 'platform_returned_end_not_completeness_proof'}

    monkeypatch.setattr(BrowserXhsAdapter, '_request', fake_request)
    adapter = BrowserXhsAdapter()
    assert adapter.list_creator_works('favorites')['works'][0]['platform_work_id'] == NOTE
    assert adapter.list_creator_works('board:' + NOTE, '69aaa4a7000000001600b3f5')['works'][0]['platform_work_id'] == NOTE
    assert adapter.list_creator_works(CREATOR)['works'][0]['platform_work_id'] == NOTE
    assert seen == [('collect', '', None), ('board', NOTE, '69aaa4a7000000001600b3f5'), ('list', CREATOR, None)]
    with pytest.raises(ProcessingError) as error:
        adapter.list_creator_works('board:bad')
    assert error.value.code == 'COLLECTOR_INPUT_INVALID'


def test_list_boards_validates_and_shapes(browser_enabled, monkeypatch):
    adapter = BrowserXhsAdapter()
    monkeypatch.setattr(adapter, '_request', lambda action, identity, cursor=None: {
        'boards': [{'board_id': NOTE, 'name': '巴黎机位', 'note_count': 5}]})
    assert adapter.list_boards() == [{'board_id': NOTE, 'name': '巴黎机位', 'note_count': 5}]
    monkeypatch.setattr(adapter, '_request', lambda action, identity, cursor=None: {'boards': [{'board_id': 'bad'}]})
    with pytest.raises(ProcessingError) as error:
        adapter.list_boards()
    assert error.value.code == 'PLATFORM_SCHEMA_CHANGED'


def test_fetch_work_detail_rejects_identity_mismatch(browser_enabled, monkeypatch):
    adapter = BrowserXhsAdapter()
    monkeypatch.setattr(adapter, '_request', lambda action, identity, cursor=None: _detail(platform_work_id='b' * 24))
    with pytest.raises(ProcessingError) as error:
        adapter.fetch_work_detail(NOTE)
    assert error.value.code == 'ADAPTER_IDENTITY_INVALID'
    monkeypatch.setattr(adapter, '_request', lambda action, identity, cursor=None: _detail(
        original_url=f'https://www.xiaohongshu.com/explore/{"b" * 24}'))
    with pytest.raises(ProcessingError) as error:
        adapter.fetch_work_detail(NOTE)
    assert error.value.code == 'ADAPTER_IDENTITY_INVALID'
    monkeypatch.setattr(adapter, '_request', lambda action, identity, cursor=None: _detail(media=[]))
    with pytest.raises(ProcessingError) as error:
        adapter.fetch_work_detail(NOTE)
    assert error.value.code == 'PLATFORM_MEDIA_UNAVAILABLE'

def test_session_status_checks_file_then_verifies_live(browser_enabled, monkeypatch, tmp_path):
    from datetime import datetime, timezone
    monkeypatch.setattr(settings, 'xhs_session_file', tmp_path / 'xhs-session.json')
    adapter = BrowserXhsAdapter()
    missing = adapter.session_status()
    assert missing == {'session_exists': False, 'session_saved_at': None, 'verified': False, 'logged_in': False,
                       'checked': 'session_file_missing'}
    (tmp_path / 'xhs-session.json').write_text('{"cookies":[],"origins":[]}', encoding='utf-8')
    quick = adapter.session_status(verify=False)
    assert quick['session_exists'] is True and quick['verified'] is False and quick['logged_in'] is False
    assert quick['checked'] == 'session_file_present'
    assert datetime.fromisoformat(quick['session_saved_at']).tzinfo == timezone.utc
    seen = {}

    def fake_request(self, action, identity, cursor=None, require_enabled=True):
        seen.update({'action': action, 'identity': identity, 'cursor': cursor, 'require_enabled': require_enabled})
        return {'logged_in': True, 'checked': 'user_me', 'user_id': CREATOR, 'nickname': '学不完了'}

    monkeypatch.setattr(BrowserXhsAdapter, '_request', fake_request)
    # 会话检查不需要启用 browser 采集模式。
    monkeypatch.setattr(settings, 'platform_requests_enabled', False)
    monkeypatch.setattr(settings, 'adapter_xhs_mode', 'mock')
    live = adapter.session_status()
    assert live['logged_in'] is True and live['verified'] is True
    assert live['user_id'] == CREATOR and live['nickname'] == '学不完了' and live['checked'] == 'user_me'
    assert seen == {'action': 'status', 'identity': '', 'cursor': None, 'require_enabled': False}


def test_session_status_hides_details_when_not_logged_in(browser_enabled, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'xhs_session_file', tmp_path / 's.json')
    (tmp_path / 's.json').write_text('{}', encoding='utf-8')
    adapter = BrowserXhsAdapter()
    monkeypatch.setattr(BrowserXhsAdapter, '_request', lambda self, action, identity, cursor=None, require_enabled=True: {
        'logged_in': False, 'checked': 'login_wall', 'user_id': 'bad', 'nickname': '不应返回'})
    result = adapter.session_status()
    assert result['verified'] is True and result['logged_in'] is False and result['checked'] == 'login_wall'
    assert 'user_id' not in result and 'nickname' not in result
    monkeypatch.setattr(BrowserXhsAdapter, '_request', lambda self, action, identity, cursor=None, require_enabled=True: {
        'logged_in': False, 'checked': 'bad value!', 'user_id': CREATOR})
    assert adapter.session_status()['checked'] == 'not_logged_in'


def test_note_detail_resolves_links_ids_and_requires_browser_mode(browser_enabled, monkeypatch):
    from datetime import datetime, timezone
    adapter = BrowserXhsAdapter()
    calls = []
    monkeypatch.setattr(adapter, 'normalize_source_url', lambda text: calls.append(('url', text)) or {'platform_work_id': NOTE})
    monkeypatch.setattr(adapter, 'fetch_work_detail', lambda work_ref: calls.append(('detail', work_ref)) or {
        'platform': 'xiaohongshu', 'platform_work_id': NOTE, 'original_url': NOTE_URL, 'title': '标题', 'body_text': '正文',
        'hashtags': ['话题'], 'content_type': 'image', 'published_at': datetime(2023, 10, 11, tzinfo=timezone.utc),
        'author': {'id': CREATOR, 'name': '作者'}})
    monkeypatch.setattr(adapter, 'obtain_authorized_media', lambda work_ref: calls.append(('media', work_ref)) or [
        {'asset_type': 'image', 'order': 0, 'urls': ['https://sns-img.xhscdn.com/a.jpg']}])
    result = adapter.note_detail(NOTE_URL)
    assert result['published_at'] == '2023-10-11T00:00:00+00:00'
    assert result['author'] == {'id': CREATOR, 'name': '作者'}
    assert result['media'] == [{'asset_type': 'image', 'order': 0, 'urls': ['https://sns-img.xhscdn.com/a.jpg']}]
    assert calls == [('url', NOTE_URL), ('detail', NOTE), ('media', NOTE)]
    calls.clear()
    adapter.note_detail(NOTE)
    assert calls == [('detail', NOTE), ('media', NOTE)]
    with pytest.raises(ProcessingError) as error:
        adapter.note_detail('not-a-ref')
    assert error.value.code == 'SOURCE_URL_INVALID'
    monkeypatch.setattr(settings, 'platform_requests_enabled', False)
    monkeypatch.setattr(settings, 'adapter_xhs_mode', 'mock')
    with pytest.raises(ProcessingError) as error:
        adapter.note_detail(NOTE)
    assert error.value.code == 'ACCESS_NOT_CONFIGURED'


def test_fetch_work_detail_keeps_author(browser_enabled, monkeypatch):
    adapter = BrowserXhsAdapter()
    monkeypatch.setattr(adapter, '_request', lambda action, identity, cursor=None, require_enabled=True: _detail(author={'id': CREATOR, 'name': '作者'}))
    assert adapter.fetch_work_detail(NOTE)['author'] == {'id': CREATOR, 'name': '作者'}
