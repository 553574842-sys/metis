"""YouTube collector wrapping pinned yt-dlp. Does not bypass bot checks or captchas."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from .adapters import ProcessingError, content_whitelist
from .config import settings

VIDEO_ID = re.compile(r'[\w-]{11}')
CHANNEL_ID = re.compile(r'UC[\w-]{22}')
PAGE = 30
BOT_MARKERS = ('sign in to confirm', 'not a bot', 'confirm you’re not a bot', "confirm you're not a bot")


def _bot_or_forbidden(message: str) -> bool:
    text = (message or '').lower()
    return any(marker in text for marker in BOT_MARKERS) or 'http error 403' in text or '403' in text and 'forbidden' in text


def classify_youtube_error(exc: Exception) -> ProcessingError:
    message = str(exc)
    if _bot_or_forbidden(message):
        return ProcessingError(
            'PLATFORM_VERIFICATION_REQUIRED',
            'YouTube 要求登录确认或返回 403。请在设置中提供你自己导出的浏览器 Cookie 文件后重试。系统不会处理验证码。',
            False, severe=True)
    if 'private' in message.lower() or 'unavailable' in message.lower():
        return ProcessingError('PLATFORM_CONTENT_UNAVAILABLE', '该视频不可用或不是公开视频。', False)
    return ProcessingError('PLATFORM_BROWSER_FAILED', 'YouTube 采集失败，原始错误未写入日志。', True)


def _subtitle_text(info: dict) -> str:
    for bucket in ('subtitles', 'automatic_captions'):
        tracks = info.get(bucket) or {}
        if not isinstance(tracks, dict):
            continue
        for lang in ('zh-Hans', 'zh-CN', 'zh', 'en'):
            entries = tracks.get(lang) or []
            if entries:
                return ''  # URL fetched separately by caller when present
    return ''


class YoutubeAdapter:
    platform = 'youtube'

    def __init__(self, ydl_factory=None, transcript_api=None):
        self._ydl_factory = ydl_factory
        self._transcript_api = transcript_api
        self._cache = {}

    def _enabled(self):
        if not settings.platform_requests_enabled or settings.adapter_youtube_mode == 'mock':
            raise ProcessingError('ACCESS_NOT_CONFIGURED', 'YouTube 采集尚未启用。', False, severe=True)

    def _opts(self, extra=None):
        opts = {'quiet': True, 'no_warnings': True, 'skip_download': True, 'noplaylist': True}
        cookie = Path(settings.youtube_cookie_file) if settings.youtube_cookie_file else None
        if cookie and cookie.is_file():
            opts['cookiefile'] = str(cookie)
        if extra:
            opts.update(extra)
        return opts

    def _extract(self, url, extra=None):
        self._enabled()
        try:
            if self._ydl_factory:
                return self._ydl_factory(url, self._opts(extra))
            import yt_dlp
            with yt_dlp.YoutubeDL(self._opts(extra)) as ydl:
                return ydl.extract_info(url, download=False)
        except ProcessingError:
            raise
        except Exception as exc:
            raise classify_youtube_error(exc) from None

    def validate_creator(self, url):
        from .platform_registry import parse_profile
        return parse_profile(url, 'youtube')

    def list_creator_works(self, creator_ref, cursor=None):
        offset = int(cursor or 0)
        if offset < 0 or offset > 5000:
            raise ProcessingError('COLLECTOR_INPUT_INVALID', 'YouTube 分页游标无效。', False)
        url = creator_ref if creator_ref.startswith('http') else (
            f'https://www.youtube.com/channel/{creator_ref}/videos' if CHANNEL_ID.fullmatch(creator_ref)
            else f'https://www.youtube.com/{creator_ref}/videos')
        info = self._extract(url, {'extract_flat': True, 'skip_download': True, 'noplaylist': False,
                                   'playliststart': offset + 1, 'playlistend': offset + PAGE})
        entries = info.get('entries') if isinstance(info, dict) else None
        if not isinstance(entries, list):
            raise ProcessingError('PLATFORM_SCHEMA_CHANGED', 'YouTube 频道列表结构无法识别。', False)
        works = []
        for entry in entries:
            video_id = str((entry or {}).get('id') or '')
            if VIDEO_ID.fullmatch(video_id):
                works.append({'platform_work_id': video_id, 'content_type': 'video'})
        nxt = str(offset + PAGE) if len(entries) >= PAGE else None
        return {'works': works, 'next_cursor': nxt,
                'coverage_state': 'more_available' if nxt else 'platform_returned_end_not_completeness_proof'}

    def fetch_work_detail(self, work_ref):
        if not VIDEO_ID.fullmatch(work_ref):
            raise ProcessingError('COLLECTOR_INPUT_INVALID', 'YouTube 视频标识无效。', False)
        info = self._extract(f'https://www.youtube.com/watch?v={work_ref}')
        if not isinstance(info, dict) or info.get('id') != work_ref:
            raise ProcessingError('ADAPTER_IDENTITY_INVALID', '返回视频身份不一致。', False)
        published = None
        stamp = info.get('timestamp')
        if isinstance(stamp, int) and stamp > 0:
            published = datetime.fromtimestamp(stamp, timezone.utc)
        self._cache[work_ref] = info
        return content_whitelist({
            'platform': 'youtube', 'platform_work_id': work_ref,
            'original_url': f'https://www.youtube.com/watch?v={work_ref}',
            'title': info.get('title') or work_ref, 'body_text': info.get('description') or '',
            'hashtags': [tag for tag in (info.get('tags') or []) if isinstance(tag, str)][:30],
            'content_type': 'video', 'published_at': published,
            'author': {'id': str(info.get('channel_id') or ''), 'name': str(info.get('channel') or info.get('uploader') or '')[:100]},
        })

    def obtain_authorized_media(self, work_ref):
        return [{'asset_type': 'video', 'order': 0, 'urls': [f'https://www.youtube.com/watch?v={work_ref}']}]

    def fetch_transcript(self, work_ref):
        info = self._cache.get(work_ref)
        if info is None:
            self.fetch_work_detail(work_ref)
            info = self._cache.get(work_ref) or {}
        text = self._captions_from_info(info)
        if len(text.strip()) >= 40:
            return text
        return self._transcript_fallback(work_ref)

    def _captions_from_info(self, info):
        tracks = []
        for bucket in ('subtitles', 'automatic_captions'):
            group = info.get(bucket) or {}
            if isinstance(group, dict):
                for lang in ('zh-Hans', 'zh-CN', 'zh', 'en'):
                    tracks.extend(group.get(lang) or [])
        for track in tracks:
            url = track.get('url') if isinstance(track, dict) else None
            if not url:
                continue
            try:
                from .podcasts import fetch_bytes
                raw = fetch_bytes(url, limit=2 * 1024 * 1024).decode('utf-8', errors='replace')
            except ProcessingError:
                continue
            lines = [line.strip() for line in raw.splitlines()
                     if line.strip() and line.strip() != 'WEBVTT' and '-->' not in line and not line.strip().isdigit()]
            text = '\n'.join(lines).strip()
            if text:
                return text
        return ''

    def _transcript_fallback(self, work_ref):
        try:
            if self._transcript_api:
                rows = self._transcript_api(work_ref)
            else:
                from youtube_transcript_api import YouTubeTranscriptApi
                rows = YouTubeTranscriptApi().fetch(work_ref)
            parts = []
            for row in rows:
                text = row.get('text') if isinstance(row, dict) else getattr(row, 'text', '')
                if text:
                    parts.append(str(text))
            return '\n'.join(parts).strip()
        except Exception as exc:
            if _bot_or_forbidden(str(exc)):
                raise classify_youtube_error(exc) from None
            return ''

    def download_authorized_media(self, work, mode='deep'):
        self._enabled()
        audio_only = mode == 'text'
        root = settings.data_dir / ('temporary_audio' if audio_only else 'temporary_video') / work.id
        root.mkdir(parents=True, exist_ok=True)
        target = root / ('original.audio' if audio_only else 'original.mp4')
        if target.exists():
            work.temporary_video = target.relative_to(settings.data_dir).as_posix()
            if audio_only:
                work.content_type = 'audio'
            return
        opts = self._opts({
            'skip_download': False,
            'outtmpl': str(target.with_suffix('')) + '.%(ext)s',
            'format': 'bestaudio/best' if audio_only else 'bv*+ba/b',
            'merge_output_format': 'mp4',
        })
        try:
            if self._ydl_factory:
                self._ydl_factory(f'https://www.youtube.com/watch?v={work.platform_work_id}', opts, download=True)
            else:
                import yt_dlp
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.download([f'https://www.youtube.com/watch?v={work.platform_work_id}'])
        except Exception as exc:
            raise classify_youtube_error(exc) from None
        produced = next((path for path in root.glob('original.*') if path.suffix != '.part'), None)
        if produced is None or not produced.is_file():
            raise ProcessingError('PLATFORM_MEDIA_UNAVAILABLE', 'YouTube 没有写出可处理的媒体文件。', False)
        if produced != target:
            produced.replace(target)
        work.temporary_video = target.relative_to(settings.data_dir).as_posix()
        if audio_only:
            work.content_type = 'audio'

    def normalize_source_url(self, supplied_url):
        self._enabled()
        match = re.search(r'(?:v=|youtu\.be/|/shorts/)([\w-]{11})', supplied_url)
        if not match:
            raise ProcessingError('SOURCE_URL_INVALID', '请提供 YouTube 视频链接。', False)
        video_id = match.group(1)
        url = f'https://www.youtube.com/watch?v={video_id}'
        return {'original_url': url, 'canonical_url': url, 'platform_work_id': video_id, 'link_validation': 'identity_resolved'}

    def classify_error(self, exc):
        return exc.code if isinstance(exc, ProcessingError) else 'PLATFORM_BROWSER_FAILED'
