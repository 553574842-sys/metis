"""Sync only the signed-in owner's saved items. Other creators' profiles stay behind a flag."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from .adapters import ProcessingError, adapter_for
from .config import ROOT, settings
from .db import now
from .models import Creator, Work
from .pipeline import enqueue

ACCOUNT_PLATFORMS = {'douyin', 'xiaohongshu', 'youtube', 'bilibili', 'twitter', 'instagram', 'tiktok', 'reddit'}
SAVED_PLATFORMS = ('youtube', 'bilibili', 'twitter', 'instagram', 'tiktok', 'reddit')
PAGE = 20
STATUS_FILE = ROOT / 'runtime' / 'saved-sync.json'


def profile_scan_allowed(creator) -> bool:
    if creator.source_mode == 'mock' or creator.platform not in ACCOUNT_PLATFORMS:
        return True
    if 'example.invalid' in (creator.normalized_profile_url or '') or 'example.invalid' in (creator.profile_url or ''):
        return True
    if settings.creator_profile_sync_enabled:
        return True
    identity = creator.platform_creator_id or ''
    if creator.platform == 'xiaohongshu' and (identity == 'favorites' or identity.startswith('board:')):
        return True
    return creator.access_state in {'official_favorites', 'xhs_favorites', 'own_saved'}


def reject_profile_add(parsed: dict):
    host = ''
    try:
        from urllib.parse import urlsplit
        host = urlsplit(parsed.get('normalized_profile_url') or '').hostname or ''
    except ValueError:
        host = ''
    if host == 'example.invalid' or parsed.get('platform') not in ACCOUNT_PLATFORMS:
        return
    if settings.creator_profile_sync_enabled:
        return
    raise ProcessingError(
        'CREATOR_PROFILE_SYNC_DISABLED',
        '账号平台默认只同步自己的收藏。添加他人主页已关闭；单条作品链接仍可粘贴采集。',
        False)


def _status() -> dict:
    try:
        data = json.loads(STATUS_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def saved_status() -> dict:
    data = _status()
    return {'items': [{'platform': platform, **(data.get(platform) or {'status': 'never', 'new_count': 0, 'known_count': 0})}
                      for platform in SAVED_PLATFORMS]}


def _write_status(platform: str, payload: dict):
    data = _status()
    data[platform] = payload
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def enqueue_saved_sync(db, platform: str, processing_mode='text'):
    if platform not in SAVED_PLATFORMS:
        raise ProcessingError('PLATFORM_CONFIG_INVALID', '该平台没有自己的收藏同步。', False)
    creator = _saved_creator(db, platform)
    job = enqueue(db, f'saved:{platform}:{int(now().timestamp())}', 'sync_saved', creator.id,
                  payload={'platform': platform, 'processing_mode': processing_mode})
    db.commit()
    return job


def _saved_creator(db, platform: str):
    key = 'saved:' + platform
    creator = db.scalar(select(Creator).where(Creator.normalized_profile_url == key))
    if creator:
        return creator
    creator = Creator(platform=platform, platform_creator_id='saved', profile_url='', normalized_profile_url=key,
                      display_name='我的收藏 · ' + platform, source_mode='real', tracking_state='stopped',
                      access_state='own_saved', history_scan_state='not_applicable')
    db.add(creator)
    db.flush()
    creator.next_check_at = None
    return creator


def sync_saved(db, job):
    platform = job.payload['platform']
    try:
        items = list_saved(platform)
        creator = db.get(Creator, job.creator_id) or _saved_creator(db, platform)
        created = known = 0
        for item in items[:PAGE]:
            work_id = str(item['platform_work_id'])
            existing = db.scalar(select(Work).where(Work.platform == platform, Work.platform_work_id == work_id))
            if existing:
                known += 1
                continue
            work = Work(creator_id=creator.id, platform=platform, platform_work_id=work_id,
                        original_url=item.get('original_url') or '', title=item.get('title') or '等待获取作品内容',
                        content_type=item.get('content_type') or 'video', source_mode='real',
                        processing_state='pending_capture',
                        rights_statement='用户自己账号中的收藏或保存内容；通过项目登录会话或用户自己的 Cookie 读取。')
            db.add(work)
            db.flush()
            enqueue(db, 'capture:' + work.id, 'capture', creator.id, work.id,
                    {'single_capture': True, 'processing_mode': job.payload.get('processing_mode', 'text')})
            created += 1
        _write_status(platform, {'status': 'completed', 'last_sync_at': datetime.now(timezone.utc).isoformat(),
                                 'new_count': created, 'known_count': known, 'message': ''})
        job.state = 'completed'
        db.commit()
    except ProcessingError as error:
        _write_status(platform, {'status': 'failed', 'last_sync_at': datetime.now(timezone.utc).isoformat(),
                                 'new_count': 0, 'known_count': 0, 'message': error.message, 'code': error.code})
        db.commit()
        raise


def list_saved(platform: str, hooks: dict | None = None) -> list[dict]:
    hooks = hooks or {}
    if platform == 'youtube':
        return _youtube_saved(hooks.get('youtube'))
    if platform == 'bilibili':
        return _bilibili_saved(hooks.get('bilibili'))
    if platform == 'twitter':
        return _twitter_saved(hooks.get('twitter'))
    if platform == 'instagram':
        if settings.instagram_instaloader:
            return _instagram_saved_instaloader(hooks.get('instaloader'))
        return _browser_saved('instagram', 'https://www.instagram.com/saved/', hooks.get('instagram'))
    if platform == 'tiktok':
        return _browser_saved('tiktok', 'https://www.tiktok.com/favorites', hooks.get('tiktok'))
    if platform == 'reddit':
        return _reddit_saved(hooks.get('reddit'))
    raise ProcessingError('PLATFORM_CONFIG_INVALID', '该平台没有自己的收藏同步。', False)


def _youtube_saved(factory=None):
    if not settings.platform_requests_enabled or settings.adapter_youtube_mode == 'mock':
        raise ProcessingError('ACCESS_NOT_CONFIGURED', 'YouTube 采集尚未启用。', False, severe=True)
    cookie = Path(settings.youtube_cookie_file) if settings.youtube_cookie_file else None
    if not cookie or not cookie.is_file():
        raise ProcessingError('PLATFORM_LOGIN_REQUIRED', '同步喜欢的视频和稍后观看需要你自己的 YouTube Cookie 文件。', False, severe=True)
    items = []
    for source in (':ytfav', ':ytwatchlater'):
        info = _ydl(source, {'cookiefile': str(cookie), 'extract_flat': True, 'skip_download': True,
                             'noplaylist': False, 'playlistend': 10}, factory)
        for entry in (info or {}).get('entries') or []:
            video_id = str((entry or {}).get('id') or '')
            if len(video_id) == 11:
                items.append({'platform_work_id': video_id, 'content_type': 'video',
                              'original_url': 'https://www.youtube.com/watch?v=' + video_id,
                              'title': (entry or {}).get('title') or video_id})
    return items[:PAGE]


def _bilibili_saved(factory=None):
    from .browser_platforms import BilibiliAdapter, _session_cookies
    adapter = BilibiliAdapter()
    adapter._enabled()
    adapter._require_login()
    mid = next((str(cookie.get('value') or '') for cookie in _session_cookies(settings.bilibili_session_file)
                if cookie.get('name') == 'DedeUserID'), '')
    if not mid.isdigit():
        raise ProcessingError('PLATFORM_LOGIN_REQUIRED', 'B站会话里没有账号标识，请重新登录项目浏览器。', False, severe=True)
    page = adapter._browser('list', f'https://space.bilibili.com/{mid}/favlist')
    folder_ids = []
    for href in page.get('hrefs') or []:
        marker = 'fid='
        if marker in href:
            fid = href.split(marker, 1)[1].split('&', 1)[0]
            if fid.isdigit() and fid not in folder_ids:
                folder_ids.append(fid)
    items = []
    cookiefile = str(adapter._cookie_file())
    targets = [f'https://space.bilibili.com/{mid}/favlist?fid={fid}' for fid in folder_ids[:3]]
    targets.append('https://www.bilibili.com/watchlater/')
    for url in targets:
        info = _ydl(url, {'cookiefile': cookiefile, 'extract_flat': True, 'skip_download': True,
                          'noplaylist': False, 'playlistend': 10}, factory)
        for entry in (info or {}).get('entries') or []:
            bvid = str((entry or {}).get('id') or (entry or {}).get('bvid') or '')
            if bvid.startswith('BV'):
                items.append({'platform_work_id': bvid, 'content_type': 'video',
                              'original_url': 'https://www.bilibili.com/video/' + bvid,
                              'title': (entry or {}).get('title') or bvid})
    if not items:
        for work in page.get('works') or []:
            items.append({'platform_work_id': work['platform_work_id'], 'content_type': 'video',
                          'original_url': work.get('original_url') or '', 'title': work['platform_work_id']})
    return items[:PAGE]


def _twitter_saved(client=None):
    from .twitter import TwitterAdapter
    adapter = TwitterAdapter(client=client)
    adapter._enabled()
    adapter._pace()

    async def load():
        api = await adapter._api()
        rows = []
        async for tweet in api.bookmarks(limit=PAGE):
            rows.append(adapter._normalize(tweet))
            if len(rows) >= PAGE:
                break
        return rows

    rows = adapter._run(load())
    return [{'platform_work_id': row['platform_work_id'], 'content_type': row['content_type'],
             'original_url': row['original_url'], 'title': row['title']} for row in rows]


def _browser_saved(platform, url, runner=None):
    from .browser_platforms import BrowserPlatformAdapter
    adapter = BrowserPlatformAdapter(platform, runner=runner)
    page = adapter._browser('list', url)
    items = []
    for work in page.get('works') or []:
        items.append({'platform_work_id': work['platform_work_id'],
                      'content_type': 'image' if platform == 'instagram' else 'video',
                      'original_url': work.get('original_url') or '', 'title': work['platform_work_id']})
    return items[:PAGE]


def _instagram_saved_instaloader(factory=None):
    if not settings.platform_requests_enabled or settings.adapter_instagram_mode == 'mock':
        raise ProcessingError('ACCESS_NOT_CONFIGURED', 'Instagram 采集尚未启用。', False, severe=True)
    if factory:
        posts = factory()
    else:
        try:
            import instaloader
        except ImportError:
            raise ProcessingError('OSS_TOOL_MISSING', '已启用可选的 instaloader，但当前环境没有安装。', False) from None
        from .browser_platforms import _session_cookies
        sessionid = next((cookie.get('value') for cookie in _session_cookies(settings.instagram_session_file)
                          if cookie.get('name') == 'sessionid'), '')
        if not sessionid:
            raise ProcessingError('PLATFORM_LOGIN_REQUIRED', '请先登录项目自己的 Instagram 会话。', False, severe=True)
        loader = instaloader.Instaloader(download_pictures=False, download_videos=False, download_comments=False,
                                         save_metadata=False, quiet=True)
        loader.context._session.cookies.set('sessionid', sessionid, domain='.instagram.com')
        try:
            posts = []
            for index, post in enumerate(loader.get_saved_posts()):
                posts.append({'platform_work_id': post.shortcode, 'content_type': 'video' if post.is_video else 'image',
                              'original_url': 'https://www.instagram.com/p/' + post.shortcode + '/', 'title': post.shortcode})
                if index + 1 >= PAGE:
                    break
        except Exception as exc:
            raise ProcessingError('PLATFORM_VERIFICATION_REQUIRED', 'Instagram 保存列表读取失败或要求验证，已停止。', False, severe=True) from None
    return posts[:PAGE]


def _reddit_saved(runner=None):
    from .reddit import RedditAdapter
    adapter = RedditAdapter(runner=runner)
    adapter._enabled()
    client = adapter._praw()
    if client is not None:
        items = []
        for item in client.user.me().saved(limit=PAGE):
            if getattr(item, 'name', '').startswith('t3_') or getattr(item, 'id', ''):
                items.append({'platform_work_id': item.id, 'content_type': 'video' if getattr(item, 'is_video', False) else 'text',
                              'original_url': 'https://www.reddit.com' + getattr(item, 'permalink', ''),
                              'title': getattr(item, 'title', item.id)})
        return items[:PAGE]
    page = adapter._browser('saved', 'me')
    items = []
    for item in page.get('works') or []:
        adapter._cache[item['platform_work_id']] = item
        items.append({'platform_work_id': item['platform_work_id'], 'content_type': item.get('content_type') or 'text',
                      'original_url': item.get('original_url') or '', 'title': item.get('title') or item['platform_work_id']})
    return items[:PAGE]


def _ydl(url, opts, factory=None):
    try:
        if factory:
            return factory(url, opts)
        import yt_dlp
        with yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True, **opts}) as ydl:
            return ydl.extract_info(url, download=False)
    except ProcessingError:
        raise
    except Exception as exc:
        text = str(exc).lower()
        if 'login' in text or 'cookie' in text or 'sign in' in text:
            raise ProcessingError('PLATFORM_LOGIN_REQUIRED', '收藏列表需要有效登录，已停止。', False, severe=True) from None
        if '412' in text or '-352' in text:
            raise ProcessingError('PLATFORM_RISK_CONTROL', '平台返回风控，收藏同步已停止。', False, severe=True) from None
        if '429' in text:
            raise ProcessingError('PLATFORM_RATE_LIMITED', '平台要求降低频率，收藏同步已暂停。', True, 900) from None
        raise ProcessingError('PLATFORM_BROWSER_FAILED', '收藏列表读取失败，原始错误未写入日志。', True) from None
