"""Project-owned, content-only Xiaohongshu collector using an ordinary local browser."""
import json
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit, urljoin, parse_qs

import httpx
from .adapters import ProcessingError, content_whitelist, parse_profile
from .config import ROOT, BUNDLE, settings

_BROWSER_LOCK = threading.Lock()
_ID = re.compile(r'[0-9a-f]{24}')
_CURSOR = re.compile(r'[\w=-]{1,200}')
_TOKEN = re.compile(r'[\w=-]{1,200}')
_PLATFORM_HOSTS = {'www.xiaohongshu.com', 'xiaohongshu.com', 'xhslink.com'}
_NOTE_HOSTS = {'www.xiaohongshu.com', 'xiaohongshu.com'}
_MESSAGES = {
    'PLATFORM_LOGIN_REQUIRED': '读取小红书作品需要登录项目独立的小红书会话，请运行 scripts/xhs-login.cjs。',
    'PLATFORM_VERIFICATION_REQUIRED': '平台要求人工验证，采集已停止。',
    'PLATFORM_ACCESS_RESTRICTED': '平台限制了当前会话，采集已停止。',
    'PLATFORM_CONTENT_UNAVAILABLE': '笔记已失效或当前会话不可访问。',
    'PLATFORM_EMPTY_RESPONSE': '平台返回空响应，不能据此认定笔记已删除或历史已结束。',
    'PLATFORM_CURSOR_STALLED': '平台分页游标未前进，已停止以避免重复扫描。',
    'PLATFORM_CURSOR_UNAVAILABLE': '当前网页未返回所需历史分页，覆盖范围无法证明。',
    'PLATFORM_SCHEMA_CHANGED': '平台响应结构发生变化，未保存不完整结果。',
    'PLATFORM_RATE_LIMITED': '平台要求限流，稍后按指定间隔重试。',
    'PLATFORM_BROWSER_TIMEOUT': '浏览器未在限定时间内返回笔记资料，稍后重试。',
    'XHS_NOTE_TOKEN_MISSING': '笔记详情缺少访问令牌；请先扫描该创作者主页，或粘贴带 xsec_token 的完整分享链接。',
    'BROWSER_RUNTIME_MISSING': '采集运行环境不可用，请检查 Node、项目 Playwright 依赖及浏览器。',
}


def remember_token(note_id, token, source='pc_user'):
    if not _ID.fullmatch(note_id) or not token or not _TOKEN.fullmatch(token):
        return
    if not re.fullmatch(r'\w{1,30}', source):
        source = 'pc_user'
    path = settings.xhs_token_file
    try:
        tokens = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(tokens, dict):
            tokens = {}
    except (OSError, ValueError):
        tokens = {}
    tokens[note_id] = {'token': token, 'ts': int(time.time() * 1000), 'source': source}
    tokens = dict(sorted(tokens.items(), key=lambda pair: pair[1].get('ts', 0), reverse=True)[:2000])
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(tokens), encoding='utf-8')
    temporary.replace(path)


class BrowserXhsAdapter:
    platform = 'xiaohongshu'

    def __init__(self):
        self._cache = {}

    def _enabled(self):
        if not settings.platform_requests_enabled or settings.adapter_xhs_mode != 'browser':
            raise ProcessingError('ACCESS_NOT_CONFIGURED', '小红书本机采集尚未启用。', False, severe=True)

    def _request(self, action, identity, cursor=None, require_enabled=True):
        if require_enabled:
            self._enabled()
        node = shutil.which(settings.xhs_node_path)
        if not node:
            raise ProcessingError('BROWSER_RUNTIME_MISSING', _MESSAGES['BROWSER_RUNTIME_MISSING'], False, severe=True)
        if not _BROWSER_LOCK.acquire(timeout=5):
            raise ProcessingError('PLATFORM_BROWSER_BUSY', '本机采集会话正在使用，稍后重试。')
        try:
            command = [node, str(BUNDLE / 'scripts' / 'xhs-browser.cjs')]
            request = {'action': action, 'id': identity, 'cursor': cursor,
                       'channel': settings.xhs_browser_channel, 'timeout': settings.xhs_browser_timeout,
                       'session': str(settings.xhs_session_file.resolve()),
                       'token_file': str(settings.xhs_token_file.resolve())}
            result = subprocess.run(command, input=json.dumps(request), text=True, encoding='utf-8',
                                    capture_output=True, timeout=settings.xhs_browser_timeout + 20,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if len(result.stdout) > 8 * 1024 * 1024:
                raise ProcessingError('PLATFORM_RESPONSE_TOO_LARGE', '平台响应超过安全上限。', False)
            try:
                response = json.loads(result.stdout)
            except (ValueError, TypeError):
                raise ProcessingError('BROWSER_RUNTIME_MISSING', _MESSAGES['BROWSER_RUNTIME_MISSING'], False, severe=True) from None
            if not isinstance(response, dict):
                raise ProcessingError('PLATFORM_RESPONSE_INVALID', '采集器未返回有效结果。', False)
            if not response.get('ok'):
                error = response.get('error') or {}
                code = str(error.get('code', 'PLATFORM_BROWSER_FAILED'))
                if not re.fullmatch(r'[A-Z_]{3,80}', code):
                    code = 'PLATFORM_BROWSER_FAILED'
                delay = error.get('retry_after', 0)
                raise ProcessingError(code, _MESSAGES.get(code, '平台采集失败，原始响应未写入日志。'),
                                      error.get('retryable') is True, delay if isinstance(delay, int) else 0,
                                      severe=error.get('retryable') is not True)
            if not isinstance(response.get('result'), dict):
                raise ProcessingError('PLATFORM_RESPONSE_INVALID', '采集器未返回有效资料。', False)
            return response['result']
        except (OSError, subprocess.SubprocessError):
            raise ProcessingError('PLATFORM_BROWSER_FAILED', '本机采集进程暂时不可用，原始错误未记录。') from None
        finally:
            _BROWSER_LOCK.release()

    def validate_creator(self, url):
        return parse_profile(url, 'xiaohongshu')

    def normalize_source_url(self, supplied_url):
        self._enabled()
        match = re.search(r'https://(?:www\.xiaohongshu\.com|xiaohongshu\.com|xhslink\.com)/[^\s<>"\]]+', supplied_url)
        if not match:
            raise ProcessingError('SOURCE_URL_INVALID', '请提供小红书 HTTPS 笔记链接或含链接的分享文案。', False)
        original = match.group(0).rstrip('。，,;；!！)）')
        current = original
        try:
            with httpx.Client(trust_env=False, timeout=15, follow_redirects=False) as client:
                for _ in range(6):
                    parts = urlsplit(current)
                    if parts.scheme != 'https' or parts.hostname not in _PLATFORM_HOSTS or parts.port not in {None, 443} or parts.username or parts.password:
                        raise ProcessingError('SOURCE_URL_INVALID', '链接跳转到了未允许的平台地址。', False)
                    identity = re.search(r'/(?:explore|discovery/item)/([0-9a-f]{24})(?:/|$)', parts.path)
                    if identity:
                        query = parse_qs(parts.query)
                        token = (query.get('xsec_token') or [''])[0]
                        if token:
                            remember_token(identity.group(1), token, (query.get('xsec_source') or ['pc_user'])[0])
                        return {'original_url': original, 'canonical_url': current,
                                'platform_work_id': identity.group(1), 'link_validation': 'identity_resolved'}
                    if parts.hostname != 'xhslink.com':
                        raise ProcessingError('SOURCE_URL_INVALID', '该链接未指向单条小红书笔记。', False)
                    with client.stream('GET', current) as response:
                        if response.status_code == 429:
                            raise ProcessingError('PLATFORM_RATE_LIMITED', _MESSAGES['PLATFORM_RATE_LIMITED'], True, 600)
                        if response.status_code in {401, 403}:
                            raise ProcessingError('PLATFORM_ACCESS_RESTRICTED', _MESSAGES['PLATFORM_ACCESS_RESTRICTED'], False, severe=True)
                        location = response.headers.get('location')
                        if response.status_code not in {301, 302, 303, 307, 308} or not location:
                            raise ProcessingError('SOURCE_URL_UNRESOLVED', '分享链接未返回可验证的笔记地址。', False)
                        current = urljoin(current, location)
        except httpx.HTTPError:
            raise ProcessingError('PLATFORM_NETWORK_FAILED', '小红书分享链接暂时无法连接。') from None
        raise ProcessingError('SOURCE_URL_UNRESOLVED', '分享链接跳转次数超出上限。', False)

    def _source(self, creator_ref):
        # 'favorites' reads the signed-in account's collected notes; 'board:<id>' reads one favorites album (专辑).
        if creator_ref == 'favorites':
            return 'collect', ''
        if creator_ref.startswith('board:') and _ID.fullmatch(creator_ref[6:]):
            return 'board', creator_ref[6:]
        if _ID.fullmatch(creator_ref):
            return 'list', creator_ref
        raise ProcessingError('COLLECTOR_INPUT_INVALID', '创作者标识或游标无效。', False)

    def list_creator_works(self, creator_ref, cursor=None):
        action, identity = self._source(creator_ref)
        if cursor is not None and not _CURSOR.fullmatch(cursor):
            raise ProcessingError('COLLECTOR_INPUT_INVALID', '创作者标识或游标无效。', False)
        page = self._request(action, identity, cursor)
        if not isinstance(page.get('works'), list) or 'next_cursor' not in page or not isinstance(page.get('coverage_state'), str):
            raise ProcessingError('PLATFORM_SCHEMA_CHANGED', _MESSAGES['PLATFORM_SCHEMA_CHANGED'], False)
        result = []
        for item in page['works']:
            if not isinstance(item, dict) or not _ID.fullmatch(str(item.get('platform_work_id', ''))):
                raise ProcessingError('PLATFORM_SCHEMA_CHANGED', _MESSAGES['PLATFORM_SCHEMA_CHANGED'], False)
            result.append({'platform_work_id': item['platform_work_id'], 'content_type': item.get('content_type')})
        next_cursor = page['next_cursor']
        if next_cursor is not None and (not isinstance(next_cursor, str) or not _CURSOR.fullmatch(next_cursor) or next_cursor == str(cursor or '')):
            raise ProcessingError('PLATFORM_CURSOR_STALLED', _MESSAGES['PLATFORM_CURSOR_STALLED'], False)
        return {'works': result, 'next_cursor': next_cursor, 'coverage_state': page['coverage_state']}

    def list_boards(self):
        self._enabled()
        result = self._request('boards', '')
        boards = result.get('boards')
        if not isinstance(boards, list):
            raise ProcessingError('PLATFORM_SCHEMA_CHANGED', _MESSAGES['PLATFORM_SCHEMA_CHANGED'], False)
        items = []
        for board in boards:
            if not isinstance(board, dict) or not _ID.fullmatch(str(board.get('board_id', ''))):
                raise ProcessingError('PLATFORM_SCHEMA_CHANGED', _MESSAGES['PLATFORM_SCHEMA_CHANGED'], False)
            items.append({'board_id': board['board_id'], 'name': str(board.get('name', '')),
                          'note_count': board.get('note_count') if isinstance(board.get('note_count'), int) else None})
        return items

    def fetch_work_detail(self, work_ref):
        if not _ID.fullmatch(work_ref):
            raise ProcessingError('COLLECTOR_INPUT_INVALID', '笔记标识无效。', False)
        raw = self._request('detail', work_ref)
        if raw.get('platform_work_id') != work_ref or raw.get('content_type') not in {'video', 'image'}:
            raise ProcessingError('ADAPTER_IDENTITY_INVALID', '返回笔记身份或类型不一致。', False)
        original = raw.get('original_url', '')
        parts = urlsplit(original)
        if parts.scheme != 'https' or parts.hostname not in _NOTE_HOSTS or not re.search(r'/(?:explore|discovery/item)/' + re.escape(work_ref) + r'(?:/|$)', parts.path):
            raise ProcessingError('ADAPTER_IDENTITY_INVALID', '笔记实际页面地址与笔记身份不一致。', False)
        timestamp = raw.get('published_at')
        try:
            published = datetime.fromtimestamp(timestamp, timezone.utc) if isinstance(timestamp, int) and not isinstance(timestamp, bool) and timestamp > 0 else None
        except (ValueError, OSError, OverflowError):
            raise ProcessingError('PLATFORM_SCHEMA_CHANGED', '笔记发布时间无效。', False) from None
        media = raw.get('media')
        if not isinstance(media, list) or not media or any(not isinstance(item, dict) or not isinstance(item.get('urls'), list) or not item['urls'] for item in media):
            raise ProcessingError('PLATFORM_MEDIA_UNAVAILABLE', '笔记未返回可用媒体地址。', False)
        self._cache[work_ref] = [{'asset_type': item.get('asset_type'), 'order': order,
                                 'urls': [url for url in item['urls'] if isinstance(url, str)]}
                                for order, item in enumerate(media)]
        author = raw.get('author') if isinstance(raw.get('author'), dict) else {}
        return content_whitelist({'platform': 'xiaohongshu', 'platform_work_id': work_ref, 'original_url': original,
                                  'title': raw.get('title', ''), 'body_text': raw.get('body_text', ''),
                                  'hashtags': raw.get('hashtags', []), 'content_type': raw['content_type'], 'published_at': published,
                                  'author': {'id': str(author.get('id', ''))[:64], 'name': str(author.get('name', ''))[:100]}})

    def obtain_authorized_media(self, work_ref):
        self._enabled()
        if work_ref not in self._cache:
            self.fetch_work_detail(work_ref)
        return self._cache[work_ref]

    def session_status(self, verify=True):
        """检查项目独立会话的登录状态；verify=False 只检查会话文件是否存在。"""
        path = settings.xhs_session_file
        exists = path.is_file()
        saved_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat() if exists else None
        result = {'session_exists': exists, 'session_saved_at': saved_at, 'verified': False, 'logged_in': False}
        if not exists:
            result['checked'] = 'session_file_missing'
            return result
        if not verify:
            result['checked'] = 'session_file_present'
            return result
        raw = self._request('status', '', require_enabled=False)
        checked = raw.get('checked') if isinstance(raw.get('checked'), str) and re.fullmatch(r'\w{1,30}', raw['checked']) else ''
        logged = raw.get('logged_in') is True
        result.update({'verified': True, 'logged_in': logged, 'checked': checked or ('user_me' if logged else 'not_logged_in')})
        if logged and isinstance(raw.get('user_id'), str) and _ID.fullmatch(raw['user_id']):
            result['user_id'] = raw['user_id']
        if logged and isinstance(raw.get('nickname'), str) and raw['nickname']:
            result['nickname'] = raw['nickname'][:80]
        return result

    def note_detail(self, ref):
        """实时读取单条笔记详情与媒体地址；ref 可为笔记链接/分享文案或 24 位笔记 ID。"""
        self._enabled()
        value = (ref or '').strip()
        if re.search(r'https://(?:www\.xiaohongshu\.com|xiaohongshu\.com|xhslink\.com)/', value):
            work_ref = self.normalize_source_url(value)['platform_work_id']
        elif _ID.fullmatch(value):
            work_ref = value
        else:
            raise ProcessingError('SOURCE_URL_INVALID', '请提供小红书笔记链接或 24 位笔记 ID。', False)
        detail = self.fetch_work_detail(work_ref)
        media = self.obtain_authorized_media(work_ref)
        published = detail.get('published_at')
        return {**detail, 'published_at': published.isoformat() if isinstance(published, datetime) else None, 'media': media}

    def classify_error(self, error):
        return error.code if isinstance(error, ProcessingError) else 'PLATFORM_BROWSER_FAILED'