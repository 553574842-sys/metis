import pytest

from app.adapters import ProcessingError, adapter_for, parse_profile
from app.config import settings
from app.reddit import RedditAdapter
from app.youtube import YoutubeAdapter, classify_youtube_error


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setattr(settings, 'platform_requests_enabled', True)
    monkeypatch.setattr(settings, 'adapter_youtube_mode', 'feed')
    monkeypatch.setattr(settings, 'adapter_reddit_mode', 'browser')


def test_youtube_and_reddit_profiles():
    channel = parse_profile('https://www.youtube.com/@MetisFixture')
    assert channel == {'platform': 'youtube', 'platform_creator_id': '@MetisFixture',
                       'normalized_profile_url': 'https://www.youtube.com/@MetisFixture'}
    sub = parse_profile('https://www.reddit.com/r/MetisFixture/')
    assert sub['platform_creator_id'] == 'r/MetisFixture'


def test_youtube_lists_metadata_and_captions(enabled):
    def factory(url, opts, download=False):
        if url.endswith('/videos'):
            return {'entries': [{'id': 'abcdefghijk'}, {'id': 'lmnopqrstuv'}]}
        return {'id': 'abcdefghijk', 'title': '整理资料', 'description': '先保存来源。',
                'timestamp': 1767225600, 'channel_id': 'UCabcdefghijklmnopqrstuv', 'channel': 'Fixture',
                'subtitles': {'zh-Hans': [{'url': 'https://www.youtube.com/api/timedtext?v=abcdefghijk'}]},
                'automatic_captions': {}}
    adapter = YoutubeAdapter(ydl_factory=factory)
    page = adapter.list_creator_works('@MetisFixture')
    assert [item['platform_work_id'] for item in page['works']] == ['abcdefghijk', 'lmnopqrstuv']
    detail = adapter.fetch_work_detail('abcdefghijk')
    assert detail['title'] == '整理资料' and detail['content_type'] == 'video'
    monkeypatch_text = '先保存来源，再核对字幕内容是否足够长。这段字幕用于确认采集结果可以进入后续转写和知识整理流程。'
    adapter._captions_from_info = lambda info: monkeypatch_text
    assert adapter.fetch_transcript('abcdefghijk') == monkeypatch_text
    link = adapter.normalize_source_url('https://youtu.be/abcdefghijk')
    assert link['platform_work_id'] == 'abcdefghijk'


def test_youtube_bot_check_is_explicit_and_does_not_retry():
    error = classify_youtube_error(Exception("Sign in to confirm you're not a bot"))
    assert error.code == 'PLATFORM_VERIFICATION_REQUIRED' and error.retryable is False
    assert 'Cookie' in error.message and '验证码' in error.message
    forbidden = classify_youtube_error(Exception('HTTP Error 403: Forbidden'))
    assert forbidden.code == 'PLATFORM_VERIFICATION_REQUIRED'


def test_youtube_transcript_fallback(enabled):
    adapter = YoutubeAdapter(ydl_factory=lambda url, opts, download=False: {
        'id': 'abcdefghijk', 'title': '无字幕', 'description': '', 'subtitles': {}, 'automatic_captions': {}},
        transcript_api=lambda video_id: [{'text': '回退接口给出的逐字稿内容足够长。'}])
    adapter.fetch_work_detail('abcdefghijk')
    assert '回退接口' in adapter.fetch_transcript('abcdefghijk')


def test_reddit_browser_listing_omits_comments(enabled):
    def runner(request):
        if request['action'] == 'list':
            return {'ok': True, 'result': {'works': [{'platform_work_id': 'abc123', 'content_type': 'text',
                     'title': '帖子', 'body_text': '正文', 'original_url': 'https://www.reddit.com/r/MetisFixture/comments/abc123',
                     'published_at': 1767225600, 'author': 'fixture'}],
                     'next_cursor': None, 'coverage_state': 'platform_returned_end_not_completeness_proof'}}
        return {'ok': True, 'result': {'platform_work_id': 'abc123', 'content_type': 'text', 'title': '帖子',
                                       'body_text': '正文', 'original_url': 'https://www.reddit.com/comments/abc123',
                                       'published_at': 1767225600, 'author': 'fixture', 'media_url': ''}}
    adapter = RedditAdapter(runner=runner)
    page = adapter.list_creator_works('r/MetisFixture')
    assert page['works'] == [{'platform_work_id': 'abc123', 'content_type': 'text'}]
    detail = adapter.fetch_work_detail('abc123')
    assert detail['body_text'] == '正文' and 'comment' not in detail
    assert adapter.obtain_authorized_media('abc123') == []


def test_reddit_optional_praw_path(enabled, monkeypatch):
    monkeypatch.setattr(settings, 'reddit_client_id', 'free-script-id')
    class Listing:
        def new(self, limit=25):
            return [type('Post', (), {'id': 'xyz789', 'is_video': False})()]
    class Client:
        def subreddit(self, name):
            return Listing()
    adapter = RedditAdapter(praw_factory=lambda: Client())
    page = adapter.list_creator_works('r/MetisFixture')
    assert page['works'][0]['platform_work_id'] == 'xyz789'


def test_adapters_registered(enabled):
    assert isinstance(adapter_for('youtube', 'real'), YoutubeAdapter)
    assert isinstance(adapter_for('reddit', 'real'), RedditAdapter)
