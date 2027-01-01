import pytest

from app.adapters import ProcessingError, XiaohongshuAdapter, adapter_for, parse_profile
from app.oss_tools import ExternalTool, require_tool, version_matches
from app.platform_registry import catalog, detect_link_platform, get_platform, media_hosts, require_platform
from app.platform_auth import start_login


def test_registry_lists_implemented_and_planned_platforms():
    items = {row['id']: row for row in catalog()['items']}
    assert items['douyin']['implemented'] is True and items['xiaohongshu']['label'] == '小红书'
    assert items['youtube']['implemented'] is True
    assert items['reddit']['implemented'] is True and items['reddit']['auth_kind'] == 'browser_session'
    assert items['twitter']['implemented'] is True and items['twitter']['external_tools'][0]['name'] == 'twscrape'
    assert items['twitter']['external_tools'][0]['license'] == 'MIT'
    assert items['wechat_mp']['implemented'] is True and items['wechat_mp']['auth_kind'] == 'browser_session'
    assert items['youtube']['external_tools'][0]['name'] == 'yt-dlp'
    assert items['youtube']['external_tools'][0]['license'] == 'Unlicense'
    assert items['youtube']['external_tools'][0]['version'] == '2026.12.12'
    assert catalog()['paid_apis'] is False
    assert 'douyin.com' in media_hosts('douyin')
    assert 'xhscdn.com' in media_hosts('xiaohongshu')
    assert 'xhscdn.com' not in media_hosts('douyin')


def test_unknown_platform_is_rejected_and_does_not_become_xiaohongshu():
    with pytest.raises(ProcessingError) as error:
        adapter_for('not-a-platform')
    assert error.value.code == 'PLATFORM_UNKNOWN'
    with pytest.raises(ProcessingError) as error:
        require_platform('bilibili', implemented=True)
    assert error.value.code == 'PLATFORM_NOT_IMPLEMENTED'
    assert not isinstance(adapter_for('douyin'), XiaohongshuAdapter)
    with pytest.raises(ProcessingError) as error:
        start_login('bilibili')
    assert error.value.code == 'PLATFORM_NOT_IMPLEMENTED'


def test_planned_profile_and_link_are_not_treated_as_douyin():
    with pytest.raises(ValueError, match='尚未接入'):
        parse_profile('https://www.bilibili.com/video/BV1xx411c7mD')
    assert detect_link_platform('https://www.bilibili.com/video/BV1xx411c7mD') == 'bilibili'
    assert detect_link_platform('https://www.douyin.com/video/7000000000000000001') == 'douyin'
    assert get_platform('bilibili').auth_kind == 'browser_session'
    assert get_platform('tiktok').auth_kind == 'browser_session'
    assert get_platform('instagram').auth_kind == 'browser_session'


def test_unknown_import_and_settings_are_rejected(client):
    response = client.post('/api/v1/works/import', data={
        'platform': 'not-a-platform', 'title': '资料', 'body_text': '正文',
        'rights_statement': '本人有权使用此素材'})
    assert response.status_code == 422
    settings = client.post('/api/v1/settings/platforms', json={'platform': 'bilibili', 'enabled': True})
    assert settings.status_code == 409 and settings.json()['error']['code'] == 'PLATFORM_CONFIG_INVALID'
    registry = client.get('/api/v1/platforms/registry').json()
    assert any(item['id'] == 'apple_podcasts' and item['adapter_kind'] == 'rss' for item in registry['items'])


def test_missing_optional_oss_tool_has_clear_error(monkeypatch):
    tool = ExternalTool('metis-missing-tool', '1.0.0', 'MIT', 'cli', True, command='metis-missing-tool')
    monkeypatch.setattr('app.oss_tools.find_tool', lambda _tool: None)
    with pytest.raises(ProcessingError) as error:
        require_tool(tool)
    assert error.value.code == 'OSS_TOOL_MISSING'
    assert version_matches(tool, 'metis-missing-tool 1.0.0')
