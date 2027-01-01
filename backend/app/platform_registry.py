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
YT_DLP = ExternalTool('yt-dlp', '2025.12.08', 'Unlicense', 'cli', True, 'https://github.com/yt-dlp/yt-dlp', 'yt-dlp')
FEEDPARSER = ExternalTool('feedparser', '6.0.11', 'BSD-2-Clause', 'library', True, 'https://github.com/kurtmckee/feedparser')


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
    planned = (
        ('youtube', 'YouTube', 'none', 'oss_wrapper', 'youtube', ('youtube.com', 'www.youtube.com', 'youtu.be', 'm.youtube.com'), (YT_DLP,)),
        ('bilibili', 'B站', 'browser_session', 'builtin_browser', 'bilibili', ('bilibili.com', 'www.bilibili.com', 'b23.tv', 'm.bilibili.com'), (YT_DLP,)),
        ('twitter', 'X', 'none', 'oss_wrapper', 'twitter', ('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'), (YT_DLP,)),
        ('instagram', 'Instagram', 'browser_session', 'builtin_browser', 'instagram', ('instagram.com', 'www.instagram.com'), (YT_DLP,)),
        ('tiktok', 'TikTok', 'browser_session', 'builtin_browser', 'tiktok', ('tiktok.com', 'www.tiktok.com', 'vm.tiktok.com', 'vt.tiktok.com'), (YT_DLP,)),
        ('wechat_mp', '微信公众号', 'browser_session', 'builtin_browser', 'wechat', ('mp.weixin.qq.com',), ()),
        ('xiaoyuzhou', '小宇宙', 'none', 'rss', 'xiaoyuzhou', ('xiaoyuzhoufm.com', 'www.xiaoyuzhoufm.com', 'feed.xyzfm.space'), (FEEDPARSER,)),
        ('apple_podcasts', 'Apple Podcasts', 'none', 'rss', 'apple_podcasts', ('podcasts.apple.com', 'itunes.apple.com'), (FEEDPARSER,)),
        ('reddit', 'Reddit', 'none', 'oss_wrapper', 'reddit', ('reddit.com', 'www.reddit.com', 'old.reddit.com', 'redd.it'), ()),
    )
    for pid, label, auth, kind, icon, hosts, tools in planned:
        register(PlatformSpec(
            pid, label, auth, kind, False, True, icon, hosts=hosts, link_hosts=hosts,
            external_tools=tools,
            notes='已登记，采集适配器尚未接入。后续可用本机浏览器会话或固定版本的免费开源工具包装。不使用付费 API。',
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
        raise ValueError('请使用抖音 /user/ 或小红书 /user/profile/ 主页链接；小红书也可粘贴自己的收藏页（/user/profile/<ID>?tab=fav）或收藏专辑（/board/<ID>）链接。')
    if not identity or (platform and platform != detected):
        raise ValueError('无法识别创作者主页或平台不匹配')
    return {'platform': detected, 'platform_creator_id': identity, 'normalized_profile_url': normalized}
