"""Platform registry: one spec per source, including optional open-source wrappers.

Implemented platforms keep their current adapters. Planned platforms are listed so
later phases can register a browser-session adapter or a thin wrapper around a
pinned free open-source tool without changing dispatch. Unknown ids are rejected.
Paid APIs are not part of this registry.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlunsplit, urlsplit

from .oss_tools import ExternalTool

# Declared for later adapters. P0 does not invoke these tools.
YT_DLP = ExternalTool('yt-dlp', '2026.12.12', 'Unlicense', 'library', True, 'https://github.com/yt-dlp/yt-dlp', 'yt-dlp')
TRANSCRIPT_API = ExternalTool('youtube-transcript-api', '1.2.6', 'MIT', 'library', True, 'https://github.com/jdepoix/youtube-transcript-api')
PRAW = ExternalTool('praw', '8.0.3', 'BSD-2-Clause', 'library', True, 'https://github.com/praw-dev/praw')
FEEDPARSER = ExternalTool('feedparser', '6.0.11', 'BSD-2-Clause', 'library', True, 'https://github.com/kurtmckee/feedparser')
INSTALOADER = ExternalTool('instaloader', '4.16.2', 'MIT', 'library', True, 'https://github.com/instaloader/instaloader')
TWSCRAPE = ExternalTool('twscrape', '0.22.0', 'MIT', 'library', True, 'https://github.com/vladkens/twscrape')


@dataclass(frozen=True)
class PlatformSpec:
    id: str
    label: str
    auth_kind: str
    adapter_kind: str
    implemented: bool
    manual_import: bool
    icon: str
    hosts: tuple[str, ...] = ()
    link_hosts: tuple[str, ...] = ()
    media_hosts: tuple[str, ...] = ()
    referer: str = ''
    mode_attr: str = ''
    channel_attr: str = ''
    node_attr: str = ''
    login_script: str = ''
    session_attr: str = ''
    open_media: bool = False
    external_tools: tuple[ExternalTool, ...] = ()
    notes: str = ''

    def as_dict(self):
        return {
            'id': self.id, 'label': self.label, 'auth_kind': self.auth_kind,
            'adapter_kind': self.adapter_kind, 'implemented': self.implemented,
            'manual_import': self.manual_import, 'icon': self.icon,
            'external_tools': [tool.as_dict() for tool in self.external_tools],
            'notes': self.notes,
        }


_DOUYIN_MEDIA = (
    'douyinvod.com', 'zjcdn.com', 'bytecdn.cn', 'bytecdn.com', 'douyinpic.com',
    'douyinstatic.com', 'byteimg.com', 'ibytedtos.com', 'snssdk.com', 'amemv.com', 'douyin.com',
)
_XHS_MEDIA = ('xhscdn.com', 'xiaohongshu.com')

_REGISTRY: dict[str, PlatformSpec] = {}


def register(spec: PlatformSpec):
    if not re.fullmatch(r'[a-z][a-z0-9_]{1,31}', spec.id):
        raise ValueError('平台标识无效')
    _REGISTRY[spec.id] = spec
    return spec


def _builtin():
    if _REGISTRY:
        return
    register(PlatformSpec(
        'douyin', '抖音', 'browser_session', 'builtin_browser', True, True, 'douyin',
        hosts=('www.douyin.com', 'douyin.com'),
        link_hosts=('v.douyin.com', 'www.douyin.com', 'douyin.com', 'www.iesdouyin.com', 'm.douyin.com'),
        media_hosts=_DOUYIN_MEDIA, referer='https://www.douyin.com/',
        mode_attr='adapter_douyin_mode', channel_attr='douyin_browser_channel', node_attr='douyin_node_path',
        login_script='douyin-login.cjs', session_attr='douyin_session_file',
        notes='现有本机浏览器采集与官方收藏 CLI。',
    ))
    register(PlatformSpec(
        'xiaohongshu', '小红书', 'browser_session', 'builtin_browser', True, True, 'xiaohongshu',
        hosts=('www.xiaohongshu.com', 'xiaohongshu.com'),
        link_hosts=('www.xiaohongshu.com', 'xiaohongshu.com', 'xhslink.com'),
        media_hosts=_XHS_MEDIA, referer='https://www.xiaohongshu.com/',
        mode_attr='adapter_xhs_mode', channel_attr='xhs_browser_channel', node_attr='xhs_node_path',
        login_script='xhs-login.cjs', session_attr='xhs_session_file',
        notes='现有本机有头浏览器采集。',
    ))
    register(PlatformSpec(
        'bilibili', 'B站', 'browser_session', 'builtin_browser', True, True, 'bilibili',
        hosts=('space.bilibili.com', 'www.bilibili.com', 'bilibili.com'),
        link_hosts=('www.bilibili.com', 'bilibili.com', 'm.bilibili.com'),
        media_hosts=('bilivideo.com', 'hdslb.com', 'bilibili.com'), referer='https://www.bilibili.com/',
        mode_attr='adapter_bilibili_mode', channel_attr='bilibili_browser_channel', node_attr='bilibili_node_path',
        login_script='bilibili-login.cjs', session_attr='bilibili_session_file', external_tools=(YT_DLP,),
        notes='本机浏览器登录后读取空间投稿。字幕和视频由 yt-dlp 使用项目会话 Cookie 提取。遇到 412/-352 或验证时停止。不采集弹幕和评论。',
    ))
    register(PlatformSpec(
        'tiktok', 'TikTok', 'browser_session', 'builtin_browser', True, True, 'tiktok',
        hosts=('www.tiktok.com', 'tiktok.com'),
        link_hosts=('www.tiktok.com', 'tiktok.com'),
        media_hosts=('tiktok.com', 'tiktokcdn.com', 'tiktokv.com', 'byteoversea.com'), referer='https://www.tiktok.com/',
        mode_attr='adapter_tiktok_mode', channel_attr='tiktok_browser_channel', node_attr='tiktok_node_path',
        login_script='tiktok-login.cjs', session_attr='tiktok_session_file', external_tools=(YT_DLP,),
        notes='本机浏览器登录后读取主页和作品页。视频和字幕由 yt-dlp 提取。遇到验证或限流时停止。不采集评论。',
    ))
    register(PlatformSpec(
        'instagram', 'Instagram', 'browser_session', 'builtin_browser', True, True, 'instagram',
        hosts=('www.instagram.com', 'instagram.com'),
        link_hosts=('www.instagram.com', 'instagram.com'),
        media_hosts=('cdninstagram.com', 'fbcdn.net', 'instagram.com'), referer='https://www.instagram.com/',
        mode_attr='adapter_instagram_mode', channel_attr='instagram_browser_channel', node_attr='instagram_node_path',
        login_script='instagram-login.cjs', session_attr='instagram_session_file', external_tools=(YT_DLP, INSTALOADER),
        notes='本机浏览器登录后读取主页和单帖。可选 instaloader 列出主页。遇到验证时停止。不采集评论。',
    ))
    register(PlatformSpec(
        'twitter', 'X', 'none', 'oss_wrapper', True, True, 'twitter',
        hosts=('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'),
        link_hosts=('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'),
        media_hosts=('twimg.com', 'twitter.com', 'x.com'), referer='https://x.com/',
        mode_attr='adapter_twitter_mode', external_tools=(TWSCRAPE, YT_DLP),
        notes='twscrape 使用你自己的登录 Cookie。帖子文字和图片直接保存，视频由 yt-dlp 下载。遇到限流、锁定或只读账号时停止。不使用付费 API。',
    ))
    register(PlatformSpec(
        'wechat_mp', '微信公众号', 'browser_session', 'builtin_browser', True, True, 'wechat',
        hosts=('mp.weixin.qq.com',),
        link_hosts=('mp.weixin.qq.com',),
        media_hosts=('qpic.cn', 'qlogo.cn'), referer='https://mp.weixin.qq.com/',
        mode_attr='adapter_wechat_mode', channel_attr='wechat_browser_channel', node_attr='wechat_node_path',
        notes='本机浏览器打开单篇公开文章。遇到验证页立即停止。不列出公众号历史文章。',
    ))
    register(PlatformSpec(
        'youtube', 'YouTube', 'none', 'oss_wrapper', True, True, 'youtube',
        hosts=('youtube.com', 'www.youtube.com', 'youtu.be', 'm.youtube.com'),
        link_hosts=('youtube.com', 'www.youtube.com', 'youtu.be', 'm.youtube.com'),
        media_hosts=('googlevideo.com', 'ytimg.com', 'youtube.com'), referer='https://www.youtube.com/',
        mode_attr='adapter_youtube_mode', external_tools=(YT_DLP, TRANSCRIPT_API),
        notes='yt-dlp 读取频道和字幕。遇到登录确认或 403 时停止，可选用用户自己的 Cookie 文件。不处理验证码。',
    ))
    register(PlatformSpec(
        'reddit', 'Reddit', 'browser_session', 'builtin_browser', True, True, 'reddit',
        hosts=('reddit.com', 'www.reddit.com', 'old.reddit.com'),
        link_hosts=('reddit.com', 'www.reddit.com', 'old.reddit.com', 'redd.it'),
        media_hosts=('redd.it', 'redditmedia.com', 'reddituploads.com', 'reddit.com'), referer='https://www.reddit.com/',
        mode_attr='adapter_reddit_mode', channel_attr='reddit_browser_channel', node_attr='reddit_node_path',
        login_script='reddit-login.cjs', session_attr='reddit_session_file', external_tools=(PRAW,),
        notes='本机浏览器会话读取帖子列表。不采集评论。可选免费 PRAW client_id。',
    ))
    register(PlatformSpec(
        'apple_podcasts', 'Apple Podcasts', 'none', 'rss', True, True, 'apple_podcasts',
        hosts=('podcasts.apple.com', 'itunes.apple.com'),
        link_hosts=('podcasts.apple.com',),
        media_hosts=(), referer='https://podcasts.apple.com/',
        mode_attr='adapter_apple_podcasts_mode', open_media=True, external_tools=(FEEDPARSER,),
        notes='免费 Lookup 与 RSS。无需登录。有 podcast:transcript 时直接使用，否则 ASR。',
    ))
    register(PlatformSpec(
        'xiaoyuzhou', '小宇宙', 'none', 'rss', True, True, 'xiaoyuzhou',
        hosts=('www.xiaoyuzhoufm.com', 'xiaoyuzhoufm.com', 'feed.xyzfm.space'),
        link_hosts=('www.xiaoyuzhoufm.com', 'xiaoyuzhoufm.com', 'feed.xyzfm.space'),
        media_hosts=('media.xyzcdn.net', 'xyzcdn.net'), referer='https://www.xiaoyuzhoufm.com/',
        mode_attr='adapter_xiaoyuzhou_mode', open_media=True, external_tools=(FEEDPARSER,),
        notes='公开节目页或官方 RSS。无需登录。无逐字稿时 ASR。',
    ))


def all_platforms() -> list[PlatformSpec]:
    _builtin()
    return list(_REGISTRY.values())


def implemented_platforms() -> list[PlatformSpec]:
    return [spec for spec in all_platforms() if spec.implemented]


def get_platform(platform: str) -> PlatformSpec | None:
    _builtin()
    return _REGISTRY.get(platform)


def require_platform(platform: str, *, implemented: bool = False) -> PlatformSpec:
    from .adapters import ProcessingError
    spec = get_platform(platform)
    if spec is None:
        raise ProcessingError('PLATFORM_UNKNOWN', '不支持的平台。', False)
    if implemented and not spec.implemented:
        raise ProcessingError('PLATFORM_NOT_IMPLEMENTED', f'{spec.label}采集尚未接入。', False)
    return spec


def adapter_mode(platform: str) -> str:
    from .config import settings
    spec = get_platform(platform)
    if spec is None or not spec.mode_attr:
        return 'mock'
    return getattr(settings, spec.mode_attr)


def media_hosts(platform: str | None = None) -> tuple[str, ...]:
    if platform:
        spec = get_platform(platform)
        return spec.media_hosts if spec else ()
    hosts = []
    for spec in implemented_platforms():
        hosts.extend(spec.media_hosts)
    return tuple(dict.fromkeys(hosts))


def referer_for(platform: str) -> str:
    spec = get_platform(platform)
    return spec.referer if spec and spec.referer else 'https://www.douyin.com/'


def detect_link_platform(share_text: str) -> str | None:
    text = share_text or ''
    for spec in all_platforms():
        for host in spec.link_hosts:
            if re.search(r'https://(?:www\.)?' + re.escape(host) + r'/', text) or re.search(r'https://' + re.escape(host) + r'/', text):
                return spec.id
    return None


def catalog() -> dict:
    return {'items': [spec.as_dict() for spec in all_platforms()], 'paid_apis': False}


def parse_profile(url: str, platform=None):
    from .adapters import safe_url
    safe_url(url)
    parts = urlsplit(url.strip())
    host = (parts.hostname or '').lower()
    identity, detected, normalized = None, None, None
    if host in {'www.douyin.com', 'douyin.com'}:
        match = re.fullmatch(r'/user/([\w-]+)/?', parts.path)
        detected = 'douyin'
        if match:
            identity = match.group(1)
            normalized = urlunsplit((parts.scheme, host, parts.path.rstrip('/'), '', ''))
    elif host in {'www.xiaohongshu.com', 'xiaohongshu.com'}:
        detected = 'xiaohongshu'
        board = re.fullmatch(r'/board/([0-9a-f]{24})/?', parts.path)
        profile = re.fullmatch(r'/user/profile/([\w-]+)/?', parts.path)
        if board:
            identity = 'board:' + board.group(1)
            normalized = urlunsplit((parts.scheme, host, '/board/' + board.group(1), '', ''))
        elif profile and 'fav' in parse_qs(parts.query).get('tab', []):
            identity = 'favorites'
            normalized = urlunsplit((parts.scheme, host, profile.group(0).rstrip('/'), 'tab=fav', ''))
        elif profile:
            identity = profile.group(1)
            normalized = urlunsplit((parts.scheme, host, parts.path.rstrip('/'), '', ''))
    elif host == 'podcasts.apple.com':
        match = re.search(r'/id(\d{5,20})(?:/|$)', parts.path)
        detected = 'apple_podcasts'
        if match:
            identity = match.group(1)
            normalized = urlunsplit(('https', 'podcasts.apple.com', parts.path.rstrip('/'), '', ''))
    elif host in {'www.xiaoyuzhoufm.com', 'xiaoyuzhoufm.com'}:
        match = re.fullmatch(r'/podcast/([0-9a-f]{24})/?', parts.path)
        detected = 'xiaoyuzhou'
        if match:
            identity = match.group(1)
            normalized = urlunsplit(('https', 'www.xiaoyuzhoufm.com', '/podcast/' + identity, '', ''))
    elif host == 'feed.xyzfm.space':
        token = parts.path.strip('/')
        detected = 'xiaoyuzhou'
        if re.fullmatch(r'[A-Za-z0-9_-]{4,80}', token or ''):
            identity = 'feed:https://feed.xyzfm.space/' + token
            normalized = 'https://feed.xyzfm.space/' + token
    elif host in {'youtube.com', 'www.youtube.com', 'm.youtube.com'}:
        detected = 'youtube'
        channel = re.fullmatch(r'/channel/(UC[\w-]{22})/?', parts.path)
        handle = re.fullmatch(r'/@([\w.-]{3,30})/?', parts.path)
        if channel:
            identity = channel.group(1)
            normalized = urlunsplit(('https', 'www.youtube.com', '/channel/' + identity, '', ''))
        elif handle:
            identity = '@' + handle.group(1)
            normalized = urlunsplit(('https', 'www.youtube.com', '/@' + handle.group(1), '', ''))
    elif host in {'reddit.com', 'www.reddit.com', 'old.reddit.com'}:
        detected = 'reddit'
        sub = re.fullmatch(r'/r/([\w-]{2,30})/?', parts.path)
        user = re.fullmatch(r'/(?:user|u)/([\w-]{2,30})/?', parts.path)
        if sub:
            identity = 'r/' + sub.group(1)
            normalized = urlunsplit(('https', 'www.reddit.com', '/r/' + sub.group(1), '', ''))
        elif user:
            identity = 'user/' + user.group(1)
            normalized = urlunsplit(('https', 'www.reddit.com', '/user/' + user.group(1), '', ''))
    elif host in {'x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'}:
        detected = 'twitter'
        match = re.fullmatch(r'/([A-Za-z0-9_]{1,15})/?', parts.path)
        reserved = {'home', 'explore', 'i', 'search', 'settings', 'intent', 'share', 'compose', 'notifications', 'messages'}
        if match and match.group(1).lower() not in reserved:
            identity = match.group(1)
            normalized = urlunsplit(('https', 'x.com', '/' + identity, '', ''))
    elif host == 'space.bilibili.com':
        detected = 'bilibili'
        match = re.fullmatch(r'/(\d{1,20})(?:/video)?/?', parts.path)
        if match:
            identity = match.group(1)
            normalized = urlunsplit(('https', 'space.bilibili.com', '/' + identity, '', ''))
    elif host in {'www.tiktok.com', 'tiktok.com'}:
        detected = 'tiktok'
        match = re.fullmatch(r'/@([\w.]{2,30})/?', parts.path)
        if match:
            identity = match.group(1)
            normalized = urlunsplit(('https', 'www.tiktok.com', '/@' + identity, '', ''))
    elif host in {'www.instagram.com', 'instagram.com'}:
        detected = 'instagram'
        match = re.fullmatch(r'/([\w.]{1,30})/?', parts.path)
        reserved = {'p', 'reel', 'reels', 'stories', 'explore', 'accounts', 'direct', 'about'}
        if match and match.group(1).lower() not in reserved:
            identity = match.group(1)
            normalized = urlunsplit(('https', 'www.instagram.com', '/' + identity, '', ''))
    elif host == 'mp.weixin.qq.com':
        raise ValueError('微信公众号不支持按账号添加。请粘贴单篇公开文章链接。')
    elif host == 'example.invalid':
        match = re.fullmatch(r'/mock/(douyin|xiaohongshu)/user/([\w-]+)/?', parts.path)
        if match:
            detected = match.group(1)
            identity = match.group(2)
            normalized = urlunsplit((parts.scheme, host, parts.path.rstrip('/'), '', ''))
    else:
        planned = next((spec for spec in all_platforms() if not spec.implemented and host in spec.hosts), None)
        if planned:
            raise ValueError(f'{planned.label}采集尚未接入。')
        raise ValueError('请使用已接入平台的主页链接。')
    if not identity or (platform and platform != detected):
        raise ValueError('无法识别创作者主页或平台不匹配')
    return {'platform': detected, 'platform_creator_id': identity, 'normalized_profile_url': normalized}
