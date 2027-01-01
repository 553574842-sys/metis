from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.adapters import ProcessingError, adapter_for, parse_profile
from app.config import settings
from app.platform_registry import detect_link_platform
from app.twitter import TwitterAdapter, classify_twitter_error, cookie_status
from app.wechat import WechatAdapter, parse_article_html

ARTICLE = 'https://mp.weixin.qq.com/s/MetisFixtureArticle'
HTML = open(__file__.replace('test_wechat_twitter.py', 'fixtures/wechat_article.html'), encoding='utf-8').read()
VERIFY = open(__file__.replace('test_wechat_twitter.py', 'fixtures/wechat_verify.html'), encoding='utf-8').read()


@pytest.fixture
def enabled(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_wechat_mode', 'browser')
    monkeypatch.setattr(settings, 'adapter_twitter_mode', 'feed')
    monkeypatch.setattr(settings, 'twitter_request_interval', 0)
    monkeypatch.setattr(settings, 'twitter_cookie_file', str(tmp_path / 'twitter-cookies.json'))
    monkeypatch.setattr('app.wechat.CACHE', tmp_path / 'wechat-articles')


def test_wechat_and_twitter_links_are_detected():
    assert detect_link_platform(ARTICLE) == 'wechat_mp'
    assert detect_link_platform('https://x.com/MetisFixture/status/12345678901') == 'twitter'
    profile = parse_profile('https://x.com/MetisFixture')
    assert profile == {'platform': 'twitter', 'platform_creator_id': 'MetisFixture',
                       'normalized_profile_url': 'https://x.com/MetisFixture'}
    with pytest.raises(ValueError, match='单篇'):
        parse_profile('https://mp.weixin.qq.com/s/MetisFixtureArticle')


def test_wechat_article_fields_and_images():
    parsed = parse_article_html(HTML, ARTICLE)
    assert parsed['title'] == '整理资料的方法'
    assert parsed['author_name'] == '资料笔记'
    assert parsed['author'] == '林编辑'
    assert parsed['published_at'] == datetime.fromtimestamp(1767225600, timezone.utc)
    assert '先保存来源' in parsed['body_text'] and '资料不足' in parsed['body_text']
    assert parsed['images'] == ['https://mmbiz.qpic.cn/mmbiz_png/fixture/0']
    assert parsed['content_type'] == 'image'


def test_wechat_verification_page_stops():
    with pytest.raises(ProcessingError) as error:
        parse_article_html(VERIFY, ARTICLE)
    assert error.value.code == 'PLATFORM_VERIFICATION_REQUIRED'
    assert error.value.retryable is False


def test_wechat_link_capture_uses_browser_html(enabled):
    def runner(request):
        assert request['url'] == ARTICLE
        return {'ok': True, 'result': {'html': HTML, 'url': ARTICLE}}
    adapter = WechatAdapter(runner=runner)
    link = adapter.normalize_source_url('请看 ' + ARTICLE)
    assert link['platform_work_id'] == 'MetisFixtureArticle'
    detail = WechatAdapter(runner=runner).fetch_work_detail(link['platform_work_id'])
    assert detail['title'] == '整理资料的方法'
    assert detail['author']['name'] == '资料笔记'
    assert WechatAdapter().obtain_authorized_media(link['platform_work_id'])[0]['urls'][0].startswith('https://mmbiz.qpic.cn/')
    with pytest.raises(ProcessingError) as error:
        adapter.list_creator_works('account')
    assert error.value.code == 'PLATFORM_NOT_IMPLEMENTED'


def test_wechat_browser_verification_is_not_retried(enabled):
    adapter = WechatAdapter(runner=lambda request: {'ok': False, 'error': {'code': 'PLATFORM_VERIFICATION_REQUIRED'}})
    with pytest.raises(ProcessingError) as error:
        adapter.normalize_source_url(ARTICLE)
    assert error.value.code == 'PLATFORM_VERIFICATION_REQUIRED'


class FakeTwitter:
    def __init__(self, protected=False):
        self.protected = protected

    async def user_by_login(self, handle):
        return SimpleNamespace(id=42, username=handle, protected=self.protected, suspended=False)

    async def user_tweets(self, user_id, limit=20):
        yield SimpleNamespace(
            id=12345678901, rawContent='先保存来源，再核对帖子里的图片。', date=datetime(2026, 12, 20, tzinfo=timezone.utc),
            user=SimpleNamespace(id=42, username='MetisFixture'),
            media=SimpleNamespace(photos=[SimpleNamespace(url='https://pbs.twimg.com/media/fixture.jpg')], videos=None, animated=None))
        yield SimpleNamespace(
            id=12345678902, rawContent='这段视频需要下载后转写。', date=datetime(2026, 12, 21, tzinfo=timezone.utc),
            user=SimpleNamespace(id=42, username='MetisFixture'),
            media=SimpleNamespace(photos=[], videos=[SimpleNamespace()], animated=None))

    async def tweet_details(self, tweet_id):
        async for tweet in self.user_tweets(42):
            if tweet.id == tweet_id:
                return tweet
        return None


def test_twitter_timeline_text_images_and_video(enabled):
    adapter = TwitterAdapter(client=FakeTwitter())
    page = adapter.list_creator_works('MetisFixture')
    assert [item['platform_work_id'] for item in page['works']] == ['12345678901', '12345678902']
    assert page['works'][0]['content_type'] == 'image'
    detail = adapter.fetch_work_detail('12345678901')
    assert '先保存来源' in detail['body_text']
    assert adapter.obtain_authorized_media('12345678901')[0]['urls'] == ['https://pbs.twimg.com/media/fixture.jpg']
    video = TwitterAdapter(client=FakeTwitter()).fetch_work_detail('12345678902')
    assert video['content_type'] == 'video'
    link = adapter.normalize_source_url('https://twitter.com/MetisFixture/status/12345678901')
    assert link['platform_work_id'] == '12345678901'


def test_twitter_protected_account_and_rate_limit(enabled):
    with pytest.raises(ProcessingError) as error:
        TwitterAdapter(client=FakeTwitter(protected=True)).list_creator_works('MetisFixture')
    assert error.value.code == 'PLATFORM_ACCESS_RESTRICTED'
    limited = classify_twitter_error(Exception('HTTP 429 rate limit'))
    assert limited.code == 'PLATFORM_RATE_LIMITED' and limited.retryable is True
    locked = classify_twitter_error(Exception('account is locked and read-only'))
    assert locked.code == 'PLATFORM_ACCESS_RESTRICTED'


def test_twitter_cookies_stay_local_and_are_not_returned(client, enabled, tmp_path, monkeypatch):
    from app import settings_store
    settings_file = tmp_path / 'settings.json'
    monkeypatch.setattr(settings_store, 'SETTINGS_FILE', settings_file)
    response = client.post('/api/v1/settings/platforms', json={
        'platform': 'twitter', 'enabled': True, 'auth_token': 'token-fixture', 'ct0': 'csrf-fixture'})
    assert response.status_code == 200
    body = response.json()['twitter']
    assert body['cookie_file_set'] is True
    assert 'token-fixture' not in response.text and 'csrf-fixture' not in response.text
    saved = (tmp_path / 'twitter-cookies.json').read_text(encoding='utf-8')
    assert 'token-fixture' in saved
    assert cookie_status()['cookie_file_set'] is True
    saved_settings = settings_file.read_text(encoding='utf-8')
    assert 'token-fixture' not in saved_settings and 'csrf-fixture' not in saved_settings


def test_adapters_are_registered():
    assert adapter_for('twitter', 'mock').platform == 'twitter'
    assert adapter_for('wechat_mp', 'mock').platform == 'wechat_mp'
