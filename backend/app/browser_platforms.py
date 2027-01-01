"""Bilibili, TikTok and Instagram collectors using the project browser session.

Pages are opened in the local logged-in browser. yt-dlp reads media and subtitles
from pages that session can see. No request signing, fingerprint spoofing,
captcha handling, comments, danmaku or engagement metrics.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .adapters import ProcessingError, content_whitelist
from .config import BUNDLE, ROOT, settings

LOCK = threading.Lock()
BV = re.compile(r'BV[\w]{10}')
TIKTOK_ID = re.compile(r'\d{5,25}')
IG_ID = re.compile(r'[\w-]{5,20}')

PLATFORMS = {
    'bilibili': {
        'label': 'B站',
        'mode': 'adapter_bilibili_mode',
        'channel': 'bilibili_browser_channel',
        'node': 'bilibili_node_path',
        'session': 'bilibili_session_file',
        'timeout': 'bilibili_browser_timeout',
        'cookie': 'SESSDATA',
    },
    'tiktok': {
        'label': 'TikTok',
        'mode': 'adapter_tiktok_mode',
        'channel': 'tiktok_browser_channel',
        'node': 'tiktok_node_path',
        'session': 'tiktok_session_file',
        'timeout': 'tiktok_browser_timeout',
        'cookie': 'sessionid',
    },
    'instagram': {
        'label': 'Instagram',
        'mode': 'adapter_instagram_mode',
        'channel': 'instagram_browser_channel',
        'node': 'instagram_node_path',
        'session': 'instagram_session_file',
        'timeout': 'instagram_browser_timeout',
        'cookie': 'sessionid',
    },
}


def classify_browser_error(platform: str, exc: Exception) -> ProcessingError:
    text = str(exc)
    label = PLATFORMS[platform]['label']
    if '412' in text or '-352' in text or '风控' in text:
        return ProcessingError('PLATFORM_RISK_CONTROL', f'{label} 返回风控或 412/-352，采集已停止。', False, severe=True)
    if '429' in text or 'rate limit' in text.lower() or '过于频繁' in text:
        return ProcessingError('PLATFORM_RATE_LIMITED', f'{label} 要求降低频率，已暂停后续请求。', True, 900)
    if any(marker in text.lower() for marker in ('captcha', 'challenge', 'checkpoint', '验证码', '验证')):
        return ProcessingError('PLATFORM_VERIFICATION_REQUIRED', f'{label} 要求验证。已停止，不会处理验证码。', False, severe=True)
    if 'login' in text.lower() or '登录' in text or '401' in text or '403' in text:
        return ProcessingError('PLATFORM_LOGIN_REQUIRED', f'请先在设置中登录项目自己的 {label} 会话。', False, severe=True)
    return ProcessingError('PLATFORM_BROWSER_FAILED', f'{label} 采集失败，原始错误未写入日志。', True)


def _session_cookies(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [cookie for cookie in data.get('cookies') or [] if isinstance(cookie, dict)]


def write_netscape_cookies(session: Path, target: Path):
    lines = ['# Netscape HTTP Cookie File']
    for cookie in _session_cookies(session):
        domain = str(cookie.get('domain') or '')
        name = str(cookie.get('name') or '')
        value = str(cookie.get('value') or '')
        if not domain or not name:
            continue
        flag = 'TRUE' if domain.startswith('.') else 'FALSE'
        secure = 'TRUE' if cookie.get('secure') else 'FALSE'
        expires = str(int(cookie.get('expires') or 0))
        lines.append('\t'.join([domain, flag, str(cookie.get('path') or '/'), secure, expires, name, value]))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    try:
        target.chmod(0o600)
    except OSError:
        pass


class BrowserPlatformAdapter:
    def __init__(self, platform, runner=None, ydl_factory=None, instaloader_factory=None):
        self.platform = platform
        self.spec = PLATFORMS[platform]
        self._runner = runner
        self._ydl_factory = ydl_factory
        self._instaloader_factory = instaloader_factory
        self._cache = {}

    def _enabled(self):
        if not settings.platform_requests_enabled or getattr(settings, self.spec['mode']) == 'mock':
            raise ProcessingError('ACCESS_NOT_CONFIGURED', f"{self.spec['label']}采集尚未启用。", False, severe=True)

    def _session(self) -> Path:
        return Path(getattr(settings, self.spec['session']))

    def _require_login(self):
        cookies = _session_cookies(self._session())
        if not any(cookie.get('name') == self.spec['cookie'] and cookie.get('value') for cookie in cookies):
            raise ProcessingError('PLATFORM_LOGIN_REQUIRED', f"请先在设置中登录项目自己的 {self.spec['label']} 会话。", False, severe=True)

    def _pace(self):
        delay = float(settings.browser_request_interval or 0)
        if delay > 0:
            time.sleep(delay)

    def _browser(self, action, url):
        self._enabled()
        self._require_login()
        node = shutil.which(getattr(settings, self.spec['node']))
        if not node and not self._runner:
            raise ProcessingError('BROWSER_RUNTIME_MISSING', '未找到 Node.js，本机浏览器采集不可用。', False, severe=True)
        request = {
            'platform': self.platform, 'action': action, 'url': url,
            'channel': getattr(settings, self.spec['channel']),
            'timeout': getattr(settings, self.spec['timeout']),
            'session': str(self._session()),
        }
        with LOCK:
            self._pace()
            if self._runner:
                payload = self._runner(request)
            else:
                result = subprocess.run(
                    [node, str(BUNDLE / 'scripts' / 'session-browser.cjs')],
                    input=json.dumps(request), text=True, capture_output=True,
                    timeout=getattr(settings, self.spec['timeout']) + 25)
                try:
                    payload = json.loads(result.stdout)
                except ValueError:
                    raise ProcessingError('BROWSER_RUNTIME_MISSING', f"{self.spec['label']}采集器未返回有效结果。", False, severe=True) from None
        if not payload.get('ok'):
            error = payload.get('error') or {}
            code = str(error.get('code') or 'PLATFORM_BROWSER_FAILED')
            messages = {
                'PLATFORM_RISK_CONTROL': f"{self.spec['label']} 返回风控或 412/-352，采集已停止。",
                'PLATFORM_VERIFICATION_REQUIRED': f"{self.spec['label']} 要求验证。已停止，不会处理验证码。",
                'PLATFORM_RATE_LIMITED': f"{self.spec['label']} 要求降低频率，已暂停后续请求。",
                'PLATFORM_LOGIN_REQUIRED': f"请先在设置中登录项目自己的 {self.spec['label']} 会话。",
            }
            raise ProcessingError(code, messages.get(code, f"{self.spec['label']} 浏览器采集失败。"), code == 'PLATFORM_RATE_LIMITED',
                                  severe=code != 'PLATFORM_RATE_LIMITED')
        return payload['result']

    def _cookie_file(self) -> Path:
        target = ROOT / 'runtime' / f'{self.platform}-yt-dlp-cookies.txt'
        write_netscape_cookies(self._session(), target)
        return target

    def _extract(self, url, download=False, outtmpl=None):
        self._enabled()
        self._require_login()
        opts = {'quiet': True, 'no_warnings': True, 'skip_download': not download, 'noplaylist': True,
                'cookiefile': str(self._cookie_file())}
        if outtmpl:
            opts['outtmpl'] = outtmpl
            opts['merge_output_format'] = 'mp4'
        try:
            if self._ydl_factory:
                return self._ydl_factory(url, opts, download)
            import yt_dlp
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=download)
        except ProcessingError:
            raise
        except Exception as exc:
            raise classify_browser_error(self.platform, exc) from None

    def validate_creator(self, url):
        from .platform_registry import parse_profile
        return parse_profile(url, self.platform)

    def _profile_url(self, creator_ref: str) -> str:
        if self.platform == 'bilibili':
            if not re.fullmatch(r'\d{1,20}', creator_ref):
                raise ProcessingError('COLLECTOR_INPUT_INVALID', 'B站账号标识无效。', False)
            return f'https://space.bilibili.com/{creator_ref}/video'
        if self.platform == 'tiktok':
            if not re.fullmatch(r'[\w.]{2,30}', creator_ref):
                raise ProcessingError('COLLECTOR_INPUT_INVALID', 'TikTok 账号标识无效。', False)
            return f'https://www.tiktok.com/@{creator_ref}'
        if not re.fullmatch(r'[\w.]{1,30}', creator_ref):
            raise ProcessingError('COLLECTOR_INPUT_INVALID', 'Instagram 账号标识无效。', False)
        return f'https://www.instagram.com/{creator_ref}/'

    def list_creator_works(self, creator_ref, cursor=None):
        if self.platform == 'instagram' and settings.instagram_instaloader:
            return self._instaloader_list(creator_ref)
        page = self._browser('list', self._profile_url(creator_ref))
        works = []
        for item in page.get('works') or []:
            work_id = str(item.get('platform_work_id') or '')
            if work_id:
                works.append({'platform_work_id': work_id, 'content_type': 'video'})
                self._cache[work_id] = item
        return {'works': works, 'next_cursor': None,
                'coverage_state': page.get('coverage_state') or 'platform_returned_end_not_completeness_proof'}

    def _instaloader_list(self, creator_ref):
        self._enabled()
        self._require_login()
        if self._instaloader_factory:
            posts = self._instaloader_factory(creator_ref)
        else:
            try:
                import instaloader
            except ImportError:
                raise ProcessingError('OSS_TOOL_MISSING', '已启用可选的 instaloader，但当前环境没有安装。', False) from None
            loader = instaloader.Instaloader(download_pictures=False, download_videos=False, download_comments=False,
                                             save_metadata=False, quiet=True)
            sessionid = next((cookie.get('value') for cookie in _session_cookies(self._session()) if cookie.get('name') == 'sessionid'), '')
            loader.context._session.cookies.set('sessionid', sessionid, domain='.instagram.com')
            try:
                profile = instaloader.Profile.from_username(loader.context, creator_ref)
                posts = [{'platform_work_id': post.shortcode, 'content_type': 'video' if post.is_video else 'image'}
                         for index, post in enumerate(profile.get_posts()) if index < 12]
            except Exception as exc:
                raise classify_browser_error('instagram', exc) from None
        works = []
        for item in posts:
            work_id = str(item.get('platform_work_id') or '')
            if IG_ID.fullmatch(work_id):
                works.append({'platform_work_id': work_id, 'content_type': item.get('content_type') or 'image'})
        return {'works': works, 'next_cursor': None, 'coverage_state': 'platform_returned_end_not_completeness_proof'}

    def _work_url(self, work_ref: str) -> str:
        cached = self._cache.get(work_ref) or {}
        if cached.get('original_url'):
            return cached['original_url']
        if self.platform == 'bilibili' and BV.fullmatch(work_ref):
            return f'https://www.bilibili.com/video/{work_ref}'
        if self.platform == 'tiktok' and TIKTOK_ID.fullmatch(work_ref):
            return f'https://www.tiktok.com/@_/video/{work_ref}'
        if self.platform == 'instagram' and IG_ID.fullmatch(work_ref):
            return f'https://www.instagram.com/p/{work_ref}/'
        raise ProcessingError('COLLECTOR_INPUT_INVALID', '作品标识无效。', False)

    def fetch_work_detail(self, work_ref):
        url = self._work_url(work_ref)
        page = self._browser('detail', url)
        info = {}
        try:
            extracted = self._extract(url)
            if isinstance(extracted, dict):
                info = extracted
        except ProcessingError as error:
            if error.code in {'PLATFORM_RISK_CONTROL', 'PLATFORM_VERIFICATION_REQUIRED', 'PLATFORM_LOGIN_REQUIRED', 'PLATFORM_RATE_LIMITED'}:
                raise
        title = str(info.get('title') or page.get('title') or work_ref)[:500]
        body = str(info.get('description') or page.get('body_text') or '')
        content_type = 'video'
        if self.platform == 'instagram' and not info.get('duration') and str(info.get('ext') or '') in {'jpg', 'jpeg', 'png', 'webp'}:
            content_type = 'image'
        published = None
        stamp = info.get('timestamp')
        if isinstance(stamp, int) and stamp > 0:
            published = datetime.fromtimestamp(stamp, timezone.utc)
        raw = {
            'platform_work_id': work_ref, 'original_url': url, 'title': title, 'body_text': body,
            'content_type': content_type, 'published_at': published,
            'author': str(info.get('uploader') or info.get('channel') or page.get('author') or '')[:100],
            'info': info,
        }
        self._cache[work_ref] = raw
        return content_whitelist({
            'platform': self.platform, 'platform_work_id': work_ref, 'original_url': url,
            'title': title, 'body_text': body, 'hashtags': [], 'content_type': content_type,
            'published_at': published, 'author': {'id': '', 'name': raw['author']},
        })

    def fetch_transcript(self, work_ref):
        raw = self._cache.get(work_ref) or {}
        info = raw.get('info') or {}
        for bucket in ('subtitles', 'automatic_captions'):
            tracks = info.get(bucket) or {}
            if not isinstance(tracks, dict):
                continue
            for lang in ('zh-Hans', 'zh-CN', 'zh', 'en'):
                entries = tracks.get(lang) or []
                for entry in entries:
                    url = entry.get('url') if isinstance(entry, dict) else None
                    if not url:
                        continue
                    try:
                        from .podcasts import fetch_bytes
                        text = fetch_bytes(url, limit=2 * 1024 * 1024).decode('utf-8', errors='replace')
                    except ProcessingError:
                        continue
                    lines = [line.strip() for line in text.splitlines()
                             if line.strip() and line.strip() != 'WEBVTT' and '-->' not in line and not line.strip().isdigit()]
                    joined = '\n'.join(lines).strip()
                    if joined:
                        return joined
        return ''

    def obtain_authorized_media(self, work_ref):
        raw = self._cache.get(work_ref) or {}
        if raw.get('content_type') == 'image':
            thumb = ((raw.get('info') or {}).get('thumbnail') or '')
            if str(thumb).startswith('https://'):
                return [{'asset_type': 'image', 'order': 0, 'urls': [thumb]}]
        return [{'asset_type': 'video', 'order': 0, 'urls': [raw.get('original_url') or self._work_url(work_ref)]}]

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
            self._extract(raw['original_url'], download=True, outtmpl=str(root / 'original.%(ext)s'))
            if not target.exists():
                produced = next((path for path in root.glob('original.*') if path.suffix != '.part'), None)
                if produced and produced != target:
                    produced.replace(target)
        if not target.exists():
            raise ProcessingError('PLATFORM_MEDIA_UNAVAILABLE', f"{self.spec['label']} 视频没有下载成功。", False)
        work.temporary_video = target.relative_to(settings.data_dir).as_posix()
        work.content_type = 'video'

    def normalize_source_url(self, supplied_url):
        self._enabled()
        text = supplied_url or ''
        if self.platform == 'bilibili':
            match = re.search(r'https://(?:www\.)?bilibili\.com/video/(BV[\w]{10})', text)
        elif self.platform == 'tiktok':
            match = re.search(r'https://(?:www\.)?tiktok\.com/@[\w.]+/video/(\d{5,25})', text)
        else:
            match = re.search(r'https://(?:www\.)?instagram\.com/(?:p|reel)/([\w-]{5,20})', text)
        if not match:
            raise ProcessingError('SOURCE_URL_INVALID', f"请提供完整的 {self.spec['label']} 作品链接。", False)
        url = match.group(0)
        return {'original_url': url, 'canonical_url': url, 'platform_work_id': match.group(1),
                'link_validation': 'identity_resolved'}

    def classify_error(self, exc):
        return exc.code if isinstance(exc, ProcessingError) else 'PLATFORM_BROWSER_FAILED'


class BilibiliAdapter(BrowserPlatformAdapter):
    def __init__(self, runner=None, ydl_factory=None):
        super().__init__('bilibili', runner=runner, ydl_factory=ydl_factory)


class TiktokAdapter(BrowserPlatformAdapter):
    def __init__(self, runner=None, ydl_factory=None):
        super().__init__('tiktok', runner=runner, ydl_factory=ydl_factory)


class InstagramAdapter(BrowserPlatformAdapter):
    def __init__(self, runner=None, ydl_factory=None, instaloader_factory=None):
        super().__init__('instagram', runner=runner, ydl_factory=ydl_factory, instaloader_factory=instaloader_factory)
