"""Reddit collector: local browser session, optional free PRAW script app. Comments are not stored."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timezone

from .adapters import ProcessingError, content_whitelist
from .config import BUNDLE, settings

POST_ID = re.compile(r'[\w]{3,12}')
SOURCE = re.compile(r'(?:r|user|u)/[\w-]{2,30}')


class RedditAdapter:
    platform = 'reddit'

    def __init__(self, runner=None, praw_factory=None):
        self._runner = runner
        self._praw_factory = praw_factory
        self._cache = {}

    def _enabled(self):
        if not settings.platform_requests_enabled or settings.adapter_reddit_mode == 'mock':
            raise ProcessingError('ACCESS_NOT_CONFIGURED', 'Reddit 采集尚未启用。', False, severe=True)

    def _praw(self):
        if not settings.reddit_client_id:
            return None
        if self._praw_factory:
            return self._praw_factory()
        try:
            import praw
        except ImportError:
            raise ProcessingError('OSS_TOOL_MISSING', '已填写 Reddit client_id，但未安装可选依赖 PRAW。', False) from None
        return praw.Reddit(client_id=settings.reddit_client_id, client_secret=settings.reddit_client_secret or None,
                           user_agent='Metis/1.0 personal knowledge collector')

    def _browser(self, action, identity, cursor=None):
        node = shutil.which(settings.reddit_node_path)
        if not node:
            raise ProcessingError('BROWSER_RUNTIME_MISSING', '未找到 Node.js，Reddit 浏览器采集不可用。', False, severe=True)
        request = {'action': action, 'id': identity, 'cursor': cursor, 'channel': settings.reddit_browser_channel,
                   'timeout': settings.reddit_browser_timeout, 'session': str(settings.reddit_session_file)}
        if self._runner:
            payload = self._runner(request)
        else:
            result = subprocess.run([node, str(BUNDLE / 'scripts' / 'reddit-browser.cjs')], input=json.dumps(request),
                                    text=True, capture_output=True, timeout=settings.reddit_browser_timeout + 20)
            try:
                payload = json.loads(result.stdout)
            except ValueError:
                raise ProcessingError('BROWSER_RUNTIME_MISSING', 'Reddit 采集器未返回有效结果。', False, severe=True) from None
        if not payload.get('ok'):
            code = str((payload.get('error') or {}).get('code') or 'PLATFORM_BROWSER_FAILED')
            raise ProcessingError(code, 'Reddit 浏览器采集失败。请确认已登录项目会话，且页面没有要求验证。', code == 'PLATFORM_RATE_LIMITED')
        return payload['result']

    def validate_creator(self, url):
        from .platform_registry import parse_profile
        return parse_profile(url, 'reddit')

    def list_creator_works(self, creator_ref, cursor=None):
        self._enabled()
        if not SOURCE.fullmatch(creator_ref):
            raise ProcessingError('COLLECTOR_INPUT_INVALID', 'Reddit 来源标识无效。', False)
        client = self._praw()
        if client is not None:
            return self._praw_list(client, creator_ref, cursor)
        page = self._browser('list', creator_ref, cursor)
        works = []
        for item in page.get('works') or []:
            if POST_ID.fullmatch(str(item.get('platform_work_id') or '')):
                works.append({'platform_work_id': item['platform_work_id'], 'content_type': item.get('content_type') or 'text'})
                self._cache[item['platform_work_id']] = item
        return {'works': works, 'next_cursor': page.get('next_cursor'),
                'coverage_state': page.get('coverage_state') or 'platform_returned_end_not_completeness_proof'}

    def _praw_list(self, client, creator_ref, cursor):
        kind, name = creator_ref.split('/', 1)
        listing = client.subreddit(name).new(limit=25) if kind == 'r' else client.redditor(name).submissions.new(limit=25)
        works = []
        for item in listing:
            works.append({'platform_work_id': item.id, 'content_type': 'video' if getattr(item, 'is_video', False) else 'text'})
        return {'works': works, 'next_cursor': None, 'coverage_state': 'platform_returned_end_not_completeness_proof'}

    def fetch_work_detail(self, work_ref):
        self._enabled()
        if not POST_ID.fullmatch(work_ref):
            raise ProcessingError('COLLECTOR_INPUT_INVALID', 'Reddit 帖子标识无效。', False)
        raw = self._cache.get(work_ref) or self._browser('detail', work_ref)
        self._cache[work_ref] = raw
        published = None
        if isinstance(raw.get('published_at'), int) and raw['published_at'] > 0:
            published = datetime.fromtimestamp(raw['published_at'], timezone.utc)
        return content_whitelist({
            'platform': 'reddit', 'platform_work_id': work_ref, 'original_url': raw.get('original_url') or '',
            'title': raw.get('title') or work_ref, 'body_text': raw.get('body_text') or '', 'hashtags': [],
            'content_type': raw.get('content_type') if raw.get('content_type') in {'text', 'image', 'video'} else 'text',
            'published_at': published, 'author': {'id': '', 'name': str(raw.get('author') or '')[:100]},
        })

    def obtain_authorized_media(self, work_ref):
        raw = self._cache.get(work_ref) or {}
        kind = raw.get('content_type')
        url = raw.get('media_url') or ''
        if kind in {'image', 'video'} and url:
            return [{'asset_type': kind, 'order': 0, 'urls': [url]}]
        return []

    def normalize_source_url(self, supplied_url):
        self._enabled()
        match = re.search(r'https://(?:www\.|old\.)?reddit\.com/r/[\w-]+/comments/([\w]{3,12})', supplied_url)
        if not match:
            raise ProcessingError('SOURCE_URL_INVALID', '请提供 Reddit 帖子链接。', False)
        post_id = match.group(1)
        url = f'https://www.reddit.com/comments/{post_id}'
        return {'original_url': url, 'canonical_url': url, 'platform_work_id': post_id, 'link_validation': 'identity_resolved'}

    def classify_error(self, exc):
        return exc.code if isinstance(exc, ProcessingError) else 'PLATFORM_BROWSER_FAILED'
