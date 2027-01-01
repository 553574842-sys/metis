"""X/Twitter collector using twscrape and the user's own cookies. No paid API."""
from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from .adapters import ProcessingError, content_whitelist
from .config import ROOT, settings

HANDLE = re.compile(r'[A-Za-z0-9_]{1,15}')
TWEET_ID = re.compile(r'\d{5,25}')
PAGE = 20
COOKIE_FILE = ROOT / 'runtime' / 'twitter-cookies.json'
RESERVED = {'home', 'explore', 'i', 'search', 'settings', 'intent', 'share', 'compose', 'notifications', 'messages'}


def cookie_path() -> Path:
    return Path(settings.twitter_cookie_file or COOKIE_FILE)


def cookie_status():
    path = cookie_path()
    if not path.is_file():
        return {'cookie_file_set': False}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'cookie_file_set': False}
    return {'cookie_file_set': bool(data.get('auth_token') and data.get('ct0'))}


def save_cookies(auth_token: str, ct0: str):
    token = (auth_token or '').strip()
    csrf = (ct0 or '').strip()
    if not token or not csrf or len(token) > 500 or len(csrf) > 500:
        raise ProcessingError('PLATFORM_CONFIG_INVALID', '请同时填写你自己的 auth_token 与 ct0。', False)
    path = cookie_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'auth_token': token, 'ct0': csrf}), encoding='utf-8')
    try:
        temporary.chmod(0o600)
    except OSError:
        pass
    temporary.replace(path)
    settings.twitter_cookie_file = str(path)


def _load_cookies():
    path = cookie_path()
    if not path.is_file():
        raise ProcessingError('PLATFORM_LOGIN_REQUIRED', '请先在设置中保存你自己的 X Cookie（auth_token 与 ct0）。', False, severe=True)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise ProcessingError('PLATFORM_LOGIN_REQUIRED', 'X Cookie 文件无法读取。', False, severe=True) from None
    if not data.get('auth_token') or not data.get('ct0'):
        raise ProcessingError('PLATFORM_LOGIN_REQUIRED', 'X Cookie 需要同时包含 auth_token 与 ct0。', False, severe=True)
    return data


def classify_twitter_error(exc: Exception) -> ProcessingError:
    text = str(exc).lower()
    name = type(exc).__name__.lower()
    if '429' in text or 'rate limit' in text or 'too many requests' in text or 'noaccount' in name:
        return ProcessingError('PLATFORM_RATE_LIMITED', 'X 要求限流，或当前账号暂时不可用。已暂停后续请求。', True, 900)
    if any(marker in text for marker in ('locked', 'suspended', 'read-only', 'readonly', 'restricted')):
        return ProcessingError('PLATFORM_ACCESS_RESTRICTED', '当前 X 账号处于锁定、只读或停用状态，采集已停止。', False, severe=True)
    if '401' in text or '403' in text or 'unauthorized' in text:
        return ProcessingError('PLATFORM_LOGIN_REQUIRED', 'X Cookie 无效或已过期，请重新保存。', False, severe=True)
    return ProcessingError('PLATFORM_BROWSER_FAILED', 'X 采集失败，原始错误未写入日志。', True)


class TwitterAdapter:
    platform = 'twitter'

    def __init__(self, client=None):
        self._client = client
        self._cache = {}

    def _enabled(self):
        if not settings.platform_requests_enabled or settings.adapter_twitter_mode == 'mock':
            raise ProcessingError('ACCESS_NOT_CONFIGURED', 'X 采集尚未启用。', False, severe=True)

    def _pace(self):
        delay = float(settings.twitter_request_interval or 0)
        if delay > 0:
            time.sleep(delay)

    def _run(self, coro):
        try:
            return asyncio.run(coro)
        except ProcessingError:
            raise
        except Exception as exc:
            raise classify_twitter_error(exc) from None

    async def _api(self):
        if self._client is not None:
            return self._client
        try:
            from twscrape import API, AccountsPool
        except ImportError:
            raise ProcessingError('OSS_TOOL_MISSING', '未安装 twscrape 0.22.0。', False) from None
        cookies = _load_cookies()
        pool = AccountsPool(str(ROOT / 'runtime' / 'twitter-accounts.db'), raise_when_no_account=True, wait_timeout=0)
        await pool.add_account_cookies('metis-local', f"auth_token={cookies['auth_token']}; ct0={cookies['ct0']}")
        info = await pool.accounts_info()
        if any(row.get('restricted') for row in info):
            raise ProcessingError('PLATFORM_ACCESS_RESTRICTED', '当前 X 账号处于锁定、只读或停用状态，采集已停止。', False, severe=True)
        self._client = API(pool, raise_when_no_account=True, wait_timeout=0)
        return self._client

    def validate_creator(self, url):
        from .platform_registry import parse_profile
        return parse_profile(url, 'twitter')

    def list_creator_works(self, creator_ref, cursor=None):
        self._enabled()
        if not HANDLE.fullmatch(creator_ref) or creator_ref.lower() in RESERVED:
            raise ProcessingError('COLLECTOR_INPUT_INVALID', 'X 账号标识无效。', False)
        try:
            offset = int(cursor or 0)
        except (TypeError, ValueError):
            raise ProcessingError('COLLECTOR_INPUT_INVALID', 'X 分页游标无效。', False) from None
        if offset < 0 or offset > 200:
            raise ProcessingError('COLLECTOR_INPUT_INVALID', 'X 分页游标无效。', False)
        self._pace()
        tweets = self._run(self._timeline(creator_ref, offset + PAGE))
        page = tweets[offset:offset + PAGE]
        works = []
        for tweet in page:
            item = self._normalize(tweet)
            self._cache[item['platform_work_id']] = item
            works.append({'platform_work_id': item['platform_work_id'], 'content_type': item['content_type']})
        nxt = str(offset + PAGE) if len(tweets) >= offset + PAGE and offset + PAGE <= 200 else None
        return {'works': works, 'next_cursor': nxt,
                'coverage_state': 'more_available' if nxt else 'platform_returned_end_not_completeness_proof'}

    async def _timeline(self, handle, limit):
        api = await self._api()
        user = await api.user_by_login(handle)
        if user is None:
            raise ProcessingError('PLATFORM_CONTENT_UNAVAILABLE', '找不到这个 X 账号。', False)
        if getattr(user, 'protected', False) or getattr(user, 'suspended', False):
            raise ProcessingError('PLATFORM_ACCESS_RESTRICTED', '该 X 账号受保护、锁定或不可读取。', False, severe=True)
        rows = []
        async for tweet in api.user_tweets(user.id, limit=limit):
            rows.append(tweet)
            if len(rows) >= limit:
                break
        return rows

    def fetch_work_detail(self, work_ref):
        self._enabled()
        if not TWEET_ID.fullmatch(work_ref):
            raise ProcessingError('COLLECTOR_INPUT_INVALID', 'X 帖子标识无效。', False)
        raw = self._cache.get(work_ref)
        if raw is None:
            self._pace()
            tweet = self._run(self._tweet(work_ref))
            raw = self._normalize(tweet)
            self._cache[work_ref] = raw
        return content_whitelist({
            'platform': 'twitter', 'platform_work_id': work_ref, 'original_url': raw['original_url'],
            'title': raw['title'], 'body_text': raw['body_text'], 'hashtags': [],
            'content_type': raw['content_type'], 'published_at': raw.get('published_at'),
            'author': {'id': raw.get('author_id') or '', 'name': str(raw.get('author') or '')[:100]},
        })

    async def _tweet(self, tweet_id):
        api = await self._api()
        tweet = await api.tweet_details(int(tweet_id))
        if tweet is None:
            raise ProcessingError('PLATFORM_CONTENT_UNAVAILABLE', '这条 X 帖子不可读取。', False)
        return tweet

    def _normalize(self, tweet):
        if isinstance(tweet, dict):
            tweet_id = str(tweet.get('id') or '')
            text = str(tweet.get('text') or '')
            photos = [url for url in tweet.get('images') or [] if str(url).startswith('https://')]
            video = bool(tweet.get('video'))
            handle = str(tweet.get('author') or '')
            author_id = str(tweet.get('author_id') or '')
            created = tweet.get('published_at')
        else:
            tweet_id = str(getattr(tweet, 'id', '') or '')
            text = str(getattr(tweet, 'rawContent', None) or getattr(tweet, 'content', None) or '')
            user = getattr(tweet, 'user', None)
            media = getattr(tweet, 'media', None)
            photos = []
            video = False
            if media is not None:
                photos = [photo.url for photo in (getattr(media, 'photos', None) or [])
                          if str(getattr(photo, 'url', '')).startswith('https://')]
                video = bool(getattr(media, 'videos', None) or getattr(media, 'animated', None))
            handle = getattr(user, 'username', '') if user is not None else ''
            author_id = str(getattr(user, 'id', '') or '')
            created = getattr(tweet, 'date', None)
        if isinstance(created, datetime) and created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if not TWEET_ID.fullmatch(tweet_id):
            raise ProcessingError('ADAPTER_IDENTITY_INVALID', 'X 返回的帖子标识无效。', False)
        content_type = 'video' if video else 'image' if photos else 'text'
        return {
            'platform_work_id': tweet_id,
            'title': (text.splitlines()[0] if text else tweet_id)[:200],
            'body_text': text,
            'original_url': f'https://x.com/{handle or "i"}/status/{tweet_id}',
            'published_at': created if isinstance(created, datetime) else None,
            'content_type': content_type,
            'images': photos[:16],
            'author': handle,
            'author_id': author_id,
        }

    def obtain_authorized_media(self, work_ref):
        raw = self._cache.get(work_ref) or {}
        if raw.get('content_type') == 'image':
            return [{'asset_type': 'image', 'order': order, 'urls': [url]} for order, url in enumerate(raw.get('images') or [])]
        return []

    def download_authorized_media(self, work, mode='deep'):
        raw = self._cache.get(work.platform_work_id)
        if raw is None:
            self.fetch_work_detail(work.platform_work_id)
            raw = self._cache.get(work.platform_work_id) or {}
        if raw.get('content_type') != 'video':
            return
        root = settings.data_dir / 'temporary_video' / work.id
        root.mkdir(parents=True, exist_ok=True)
        target = root / 'original.mp4'
        if not target.exists():
            import yt_dlp
            opts = {'quiet': True, 'no_warnings': True, 'outtmpl': str(root / 'original.%(ext)s'),
                    'merge_output_format': 'mp4', 'noplaylist': True}
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.download([raw['original_url']])
            except Exception as exc:
                raise classify_twitter_error(exc) from None
            if not target.exists():
                produced = next((path for path in root.glob('original.*') if path.suffix != '.part'), None)
                if produced and produced != target:
                    produced.replace(target)
        if not target.exists():
            raise ProcessingError('PLATFORM_MEDIA_UNAVAILABLE', 'X 视频没有下载成功。', False)
        work.temporary_video = target.relative_to(settings.data_dir).as_posix()
        work.content_type = 'video'

    def normalize_source_url(self, supplied_url):
        self._enabled()
        match = re.search(r'https://(?:www\.)?(?:x|twitter)\.com/(?:[^/\s]+|i)/status/(\d{5,25})', supplied_url or '')
        if not match:
            raise ProcessingError('SOURCE_URL_INVALID', '请提供 X 帖子链接。', False)
        tweet_id = match.group(1)
        url = f'https://x.com/i/status/{tweet_id}'
        return {'original_url': match.group(0), 'canonical_url': url, 'platform_work_id': tweet_id,
                'link_validation': 'identity_resolved'}

    def classify_error(self, exc):
        return exc.code if isinstance(exc, ProcessingError) else 'PLATFORM_BROWSER_FAILED'
