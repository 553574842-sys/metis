"""Free podcast collectors: Apple Lookup + RSS, and Xiaoyuzhou public pages or RSS."""
from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

import feedparser
import httpx

from .adapters import ProcessingError, content_whitelist, safe_url
from .config import settings

PAGE_SIZE = 40
APPLE_ID = re.compile(r'/id(\d{5,20})(?:/|$)')
XYZ_PODCAST = re.compile(r'/podcast/([0-9a-f]{24})(?:/|$)')
XYZ_EPISODE = re.compile(r'/episode/([0-9a-f]{24})(?:/|$)')
XYZ_FEED = re.compile(r'https://feed\.xyzfm\.space/[A-Za-z0-9_-]{4,80}')
WORK_REF = re.compile(r'[\w.|:-]{1,200}')


def _public_https(url: str):
    parts = urlsplit(url)
    host = parts.hostname or ''
    if parts.scheme != 'https' or not host or parts.username or parts.password or parts.port not in {None, 443}:
        raise ProcessingError('SOURCE_URL_INVALID', '只接受公开的 HTTPS 地址。', False)
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        raise ProcessingError('PLATFORM_NETWORK_FAILED', '播客地址暂时无法解析。') from None
    if not addresses or not all(ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise ProcessingError('MEDIA_ADDRESS_REJECTED', '播客地址未通过公网检查。', False)
    return url


def fetch_bytes(url: str, limit: int = 8 * 1024 * 1024) -> bytes:
    current = _public_https(url)
    try:
        with httpx.Client(trust_env=False, timeout=20, follow_redirects=False, headers={'User-Agent': 'Metis/1.0'}) as client:
            for _ in range(5):
                _public_https(current)
                with client.stream('GET', current) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get('location')
                        if not location:
                            raise ProcessingError('SOURCE_URL_UNRESOLVED', '播客地址跳转缺少目标。', False)
                        current = urljoin(current, location)
                        continue
                    if response.status_code == 429:
                        raise ProcessingError('PLATFORM_RATE_LIMITED', '播客源要求稍后重试。', True, 600)
                    if response.status_code >= 400:
                        raise ProcessingError('PLATFORM_CONTENT_UNAVAILABLE', '播客源返回失败。', response.status_code >= 500)
                    data = bytearray()
                    for chunk in response.iter_bytes(64 * 1024):
                        data.extend(chunk)
                        if len(data) > limit:
                            raise ProcessingError('PLATFORM_RESPONSE_TOO_LARGE', '播客响应超过安全上限。', False)
                    return bytes(data)
    except httpx.HTTPError:
        raise ProcessingError('PLATFORM_NETWORK_FAILED', '播客源暂时无法连接。') from None
    raise ProcessingError('SOURCE_URL_UNRESOLVED', '播客地址跳转次数超出上限。', False)


def _when(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        parsed = parsedate_to_datetime(str(value))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, IndexError):
        try:
            parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def _work_id(show_id: str, episode_id: str) -> str:
    raw = f'{show_id}|{episode_id}'
    if WORK_REF.fullmatch(raw) and len(raw) <= 200:
        return raw
    digest = hashlib.sha256(episode_id.encode()).hexdigest()[:32]
    return f'{show_id}|{digest}'


def _transcript_text(payload: bytes, mime: str) -> str:
    text = payload.decode('utf-8', errors='replace')
    if 'vtt' in mime or text.lstrip().startswith('WEBVTT') or '-->' in text[:400]:
        lines = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped == 'WEBVTT' or '-->' in stripped or stripped.isdigit():
                continue
            lines.append(stripped)
        return '\n'.join(lines).strip()
    return text.strip()


class PodcastAdapter:
    platform = ''
    open_media = True

    def __init__(self):
        self._episodes = {}
        self._feeds = {}

    def _enabled(self):
        if not settings.platform_requests_enabled:
            raise ProcessingError('ACCESS_NOT_CONFIGURED', '播客采集尚未启用。请在设置中打开平台访问。', False, severe=True)

    def _remember(self, show_id, episode):
        ref = _work_id(show_id, episode['episode_id'])
        episode = {**episode, 'platform_work_id': ref, 'show_id': show_id}
        self._episodes[ref] = episode
        return episode

    def list_creator_works(self, creator_ref, cursor=None):
        self._enabled()
        episodes = self._load_show(creator_ref)
        offset = int(cursor or 0)
        if offset < 0 or offset > 5000:
            raise ProcessingError('COLLECTOR_INPUT_INVALID', '播客分页游标无效。', False)
        page = episodes[offset:offset + PAGE_SIZE]
        nxt = str(offset + PAGE_SIZE) if offset + PAGE_SIZE < len(episodes) else None
        return {
            'works': [{'platform_work_id': item['platform_work_id'], 'content_type': 'audio'} for item in page],
            'next_cursor': nxt,
            'coverage_state': 'more_available' if nxt else 'platform_returned_end_not_completeness_proof',
        }

    def fetch_work_detail(self, work_ref):
        self._enabled()
        episode = self._episode(work_ref)
        published = episode.get('published_at')
        return content_whitelist({
            'platform': self.platform, 'platform_work_id': work_ref, 'original_url': episode['original_url'],
            'title': episode['title'], 'body_text': episode.get('body_text') or '', 'hashtags': [],
            'content_type': 'audio', 'published_at': published,
            'author': {'id': episode['show_id'], 'name': episode.get('author') or ''},
        })

    def obtain_authorized_media(self, work_ref):
        self._enabled()
        episode = self._episode(work_ref)
        if not episode.get('audio_url'):
            raise ProcessingError('PLATFORM_MEDIA_UNAVAILABLE', '这一集没有可下载的音频地址。', False)
        return [{'asset_type': 'audio', 'order': 0, 'urls': [episode['audio_url']]}]

    def fetch_transcript(self, work_ref):
        episode = self._episode(work_ref)
        url = episode.get('transcript_url')
        if not url:
            return ''
        try:
            payload = fetch_bytes(url, limit=2 * 1024 * 1024)
        except ProcessingError:
            return ''
        return _transcript_text(payload, episode.get('transcript_type') or '')

    def _episode(self, work_ref):
        if work_ref not in self._episodes:
            show_id = work_ref.split('|', 1)[0]
            self._load_show(show_id)
        episode = self._episodes.get(work_ref)
        if not episode:
            raise ProcessingError('PLATFORM_CONTENT_UNAVAILABLE', '订阅源里找不到这一集。', False)
        return episode

    def _load_show(self, creator_ref):
        raise NotImplementedError


class ApplePodcastsAdapter(PodcastAdapter):
    platform = 'apple_podcasts'

    def validate_creator(self, url):
        from .platform_registry import parse_profile
        return parse_profile(url, self.platform)

    def normalize_source_url(self, supplied_url):
        self._enabled()
        match = re.search(r'https://podcasts\.apple\.com/[^\s<>"\]]+', supplied_url)
        if not match:
            raise ProcessingError('SOURCE_URL_INVALID', '请提供 Apple Podcasts 节目或单集链接。', False)
        original = match.group(0).rstrip('。，,;；')
        parts = urlsplit(original)
        show = APPLE_ID.search(parts.path)
        episode = (parse_qs(parts.query).get('i') or [''])[0]
        if not show or not episode.isdigit():
            raise ProcessingError('SOURCE_URL_INVALID', '该链接未指向单集。请添加节目主页，或粘贴带单集编号的链接。', False)
        ref = _work_id(show.group(1), episode)
        self._load_show(show.group(1))
        if ref not in self._episodes:
            # Lookup episode ids are not always the RSS guid; match by title is unsafe, so require the guid/id hit.
            found = next((item for item in self._episodes.values() if item.get('apple_episode_id') == episode), None)
            if not found:
                raise ProcessingError('PLATFORM_CONTENT_UNAVAILABLE', 'RSS 中没有这一集。', False)
            ref = found['platform_work_id']
        return {'original_url': original, 'canonical_url': original, 'platform_work_id': ref, 'link_validation': 'identity_resolved'}

    def _load_show(self, creator_ref):
        if creator_ref in self._feeds:
            return self._feeds[creator_ref]
        if creator_ref.startswith('feed:'):
            feed_url = creator_ref[5:]
            meta = {'title': '', 'author': ''}
        elif creator_ref.isdigit():
            lookup = fetch_bytes(f'https://itunes.apple.com/lookup?id={creator_ref}&entity=podcast')
            import json
            try:
                payload = json.loads(lookup.decode())
            except ValueError:
                raise ProcessingError('PLATFORM_SCHEMA_CHANGED', 'Apple Lookup 未返回有效资料。', False) from None
            rows = payload.get('results') or []
            if not rows or not rows[0].get('feedUrl'):
                raise ProcessingError('PLATFORM_CONTENT_UNAVAILABLE', 'Apple Podcasts 没有返回该节目的 RSS。', False)
            feed_url = rows[0]['feedUrl']
            meta = {'title': rows[0].get('collectionName') or '', 'author': rows[0].get('artistName') or ''}
        else:
            raise ProcessingError('COLLECTOR_INPUT_INVALID', 'Apple Podcasts 节目标识无效。', False)
        episodes = parse_rss(feed_url, creator_ref if creator_ref.isdigit() else 'feed', meta)
        remembered = [self._remember(creator_ref, item) for item in episodes]
        self._feeds[creator_ref] = remembered
        return remembered


class XiaoyuzhouAdapter(PodcastAdapter):
    platform = 'xiaoyuzhou'

    def validate_creator(self, url):
        from .platform_registry import parse_profile
        return parse_profile(url, self.platform)

    def normalize_source_url(self, supplied_url):
        self._enabled()
        match = re.search(r'https://(?:www\.)?xiaoyuzhoufm\.com/episode/[0-9a-f]{24}', supplied_url)
        if not match:
            raise ProcessingError('SOURCE_URL_INVALID', '请提供小宇宙单集链接。', False)
        original = match.group(0)
        episode_id = original.rsplit('/', 1)[-1]
        html = fetch_bytes(original).decode('utf-8', errors='replace')
        podcast = next_podcast(html)
        show_id = podcast.get('pid') or ''
        if not re.fullmatch(r'[0-9a-f]{24}', show_id):
            raise ProcessingError('PLATFORM_SCHEMA_CHANGED', '小宇宙单集页没有节目标识。', False)
        self._load_show(show_id)
        ref = _work_id(show_id, episode_id)
        if ref not in self._episodes:
            parsed = episode_from_xyz(podcast, episode_id)
            if not parsed:
                raise ProcessingError('PLATFORM_CONTENT_UNAVAILABLE', '公开页没有这一集的音频。', False)
            self._remember(show_id, parsed)
        return {'original_url': original, 'canonical_url': original, 'platform_work_id': ref, 'link_validation': 'identity_resolved'}

    def _load_show(self, creator_ref):
        if creator_ref in self._feeds:
            return self._feeds[creator_ref]
        if creator_ref.startswith('feed:'):
            feed_url = creator_ref[5:]
            episodes = parse_rss(feed_url, 'feed', {})
        elif re.fullmatch(r'[0-9a-f]{24}', creator_ref):
            html = fetch_bytes(f'https://www.xiaoyuzhoufm.com/podcast/{creator_ref}').decode('utf-8', errors='replace')
            feed = XYZ_FEED.search(html)
            if feed:
                episodes = parse_rss(feed.group(0), creator_ref, {})
            else:
                episodes = episodes_from_xyz(next_podcast(html), creator_ref)
        else:
            raise ProcessingError('COLLECTOR_INPUT_INVALID', '小宇宙节目标识无效。', False)
        remembered = [self._remember(creator_ref, item) for item in episodes]
        self._feeds[creator_ref] = remembered
        return remembered


def parse_rss(feed_url, show_id, meta):
    safe_url(feed_url)
    parsed = feedparser.parse(fetch_bytes(feed_url))
    if getattr(parsed, 'bozo', False) and not parsed.entries:
        raise ProcessingError('PLATFORM_SCHEMA_CHANGED', 'RSS 无法解析。', False)
    author = meta.get('author') or (parsed.feed.get('author') if parsed.feed else '') or ''
    episodes = []
    for entry in parsed.entries:
        episode_id = str(entry.get('id') or entry.get('guid') or '')
        audio = ''
        for link in entry.get('enclosures') or []:
            href = link.get('href') or link.get('url')
            if href:
                audio = href
                break
        if not episode_id or not audio:
            continue
        transcript_url, transcript_type = '', ''
        transcript = entry.get('podcast_transcript') or []
        if isinstance(transcript, dict):
            transcript = [transcript]
        for item in transcript:
            if isinstance(item, dict) and item.get('url'):
                transcript_url, transcript_type = item['url'], item.get('type') or ''
                break
        if not transcript_url:
            raw = entry.get('links') or []
            for link in raw:
                if link.get('rel') == 'transcript' and link.get('href'):
                    transcript_url, transcript_type = link['href'], link.get('type') or ''
                    break
        body = entry.get('summary') or entry.get('description') or ''
        if isinstance(body, str) and '<' in body:
            body = re.sub(r'<[^>]+>', ' ', body)
            body = re.sub(r'\s+', ' ', body).strip()
        episodes.append({
            'episode_id': episode_id, 'title': entry.get('title') or episode_id,
            'body_text': body, 'audio_url': audio, 'published_at': _when(entry.get('published') or entry.get('updated')),
            'original_url': entry.get('link') or feed_url, 'author': author,
            'transcript_url': transcript_url, 'transcript_type': transcript_type,
            'apple_episode_id': (parse_qs(urlsplit(entry.get('link') or '').query).get('i') or [''])[0],
        })
    return episodes


def next_podcast(html: str) -> dict:
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not match:
        raise ProcessingError('PLATFORM_SCHEMA_CHANGED', '小宇宙页面没有公开节目资料。', False)
    import json
    try:
        data = json.loads(match.group(1))
    except ValueError:
        raise ProcessingError('PLATFORM_SCHEMA_CHANGED', '小宇宙页面资料无法解析。', False) from None
    podcast = (((data.get('props') or {}).get('pageProps') or {}).get('podcast')
               or ((data.get('props') or {}).get('pageProps') or {}).get('episode'))
    if not isinstance(podcast, dict):
        raise ProcessingError('PLATFORM_SCHEMA_CHANGED', '小宇宙页面结构已变化。', False)
    if podcast.get('type') == 'EPISODE' and isinstance(podcast.get('podcast'), dict):
        return {**podcast['podcast'], 'episodes': [podcast]}
    return podcast


def episode_from_xyz(podcast, episode_id):
    for item in podcast.get('episodes') or []:
        if item.get('eid') == episode_id:
            rows = episodes_from_xyz({'pid': podcast.get('pid'), 'author': podcast.get('author'), 'episodes': [item]}, podcast.get('pid') or '')
            return rows[0] if rows else None
    return None


def episodes_from_xyz(podcast, show_id):
    episodes = []
    for item in podcast.get('episodes') or []:
        if item.get('payType') not in {None, 'FREE'} or item.get('isPrivateMedia'):
            continue
        enclosure = item.get('enclosure') if isinstance(item.get('enclosure'), dict) else {}
        media = item.get('media') if isinstance(item.get('media'), dict) else {}
        source = media.get('source') if isinstance(media.get('source'), dict) else {}
        audio = enclosure.get('url') or source.get('url') or ''
        episode_id = item.get('eid') or ''
        if not episode_id or not audio:
            continue
        body = item.get('shownotes') or item.get('description') or ''
        if isinstance(body, str) and '<' in body:
            body = re.sub(r'<[^>]+>', ' ', body)
            body = re.sub(r'\s+', ' ', body).strip()
        episodes.append({
            'episode_id': episode_id, 'title': item.get('title') or episode_id, 'body_text': body or '',
            'audio_url': audio, 'published_at': _when(item.get('pubDate')),
            'original_url': f'https://www.xiaoyuzhoufm.com/episode/{episode_id}',
            'author': podcast.get('author') or '', 'transcript_url': '', 'transcript_type': '',
        })
    return episodes
