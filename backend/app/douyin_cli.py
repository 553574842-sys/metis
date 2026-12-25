"""Read-only official CLI adapter. Never starts login or returns credentials."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from .config import settings
from .adapters import ProcessingError


class DouyinCLI:
    def __init__(self):
        configured = settings.douyin_cli_path
        local = Path(os.environ.get('LOCALAPPDATA', '')) / 'douyin-open-cli/bin/douyin-open-cli.exe'
        self.executable = configured or shutil.which('douyin-open-cli') or (str(local) if local.is_file() else '')

    @staticmethod
    def _parse_stdout(stdout):
        # `auth login` prints a QR preview before the JSON envelope; accept the last JSON document line.
        try:
            if len(stdout) > 8 * 1024 * 1024:
                raise ValueError
            for line in reversed(stdout.strip().splitlines()):
                line = line.strip()
                if not (line.startswith('{') and line.endswith('}')):
                    continue
                try:
                    envelope = json.loads(line)
                except ValueError:
                    continue
                if isinstance(envelope, dict):
                    data = envelope.get('data') or {}
                    if isinstance(data, dict):
                        return envelope, data
            raise ValueError
        except (ValueError, AttributeError):
            raise ProcessingError('CLI_RESPONSE_INVALID', '官方 CLI 未返回有效资料。') from None

    def call(self, *args):
        if not settings.douyin_cli_enabled or not settings.platform_requests_enabled:
            raise ProcessingError('CLI_DISABLED', '官方抖音读取尚未启用。', False)
        if not self.executable:
            raise ProcessingError('CLI_NOT_INSTALLED', '请先安装官方 douyin-open-cli。', False)
        try:
            result = subprocess.run([self.executable, *args], capture_output=True, text=True, encoding='utf-8',
                                    timeout=settings.douyin_cli_timeout,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired:
            raise ProcessingError('CLI_TIMEOUT', '官方读取超时，任务保留等待重试。') from None
        except OSError:
            raise ProcessingError('CLI_UNAVAILABLE', '官方 CLI 无法启动，请检查安装路径。', False) from None
        envelope, data = self._parse_stdout(result.stdout)
        if result.returncode or envelope.get('ok') is not True:
            error = envelope.get('error') or {}
            if not isinstance(error, dict):
                raise ProcessingError('CLI_RESPONSE_INVALID', '官方 CLI 返回的错误结构无效。', False)
            code = str(error.get('code', 'CLI_REQUEST_FAILED'))
            if not re.fullmatch(r'[A-Z_]{3,60}', code):
                code = 'CLI_REQUEST_FAILED'
            auth = code.startswith('AUTH_')
            own_only = data.get('err_no') == 28001007
            if own_only:
                code = 'CLI_TEXT_OWN_ONLY'
            exc = ProcessingError(code, '当前官方接口仅允许读取自己的视频，已回退媒体采集。' if own_only else '抖音授权不可用，请检查登录状态。' if auth else '官方读取失败，请查看脱敏诊断。',
                                  not auth and code in {'REQUEST_TIMEOUT', 'REQUEST_CANCELED', 'CLI_REQUEST_FAILED'})
            exc.log_id = str(data.get('log_id') or error.get('log_id') or '')[:120]
            details = error.get('details') or {}
            if not isinstance(details, dict):
                details = {}
            exc.diagnostic = {'service': {key: data.get(key) for key in ('err_no', 'err_msg', 'log_id')},
                              'request': {key: details.get(key) for key in ('phase', 'elapsed_ms', 'timeout_ms', 'response_received', 'response_complete')}}
            raise exc
        return data

    def auth_status(self):
        data = self.call('auth', 'status')
        return {key: data.get(key) for key in ('logged_in', 'open_id', 'expires_at', 'credential_status', 'missing_scopes')}

    def auth_login_begin(self):
        data = self.call('auth', 'login', '--begin', '--output', 'json')
        return {key: data.get(key) for key in ('status', 'expires_at', 'qr_image_path', 'retry_after_seconds')}

    def auth_login_complete(self):
        data = self.call('auth', 'login', '--complete', '--output', 'json')
        return {key: data.get(key) for key in ('status', 'expires_at', 'retry_after_seconds')}

    def account_key(self):
        import hashlib
        status = self.auth_status()
        if not status.get('open_id'):
            raise ProcessingError('AUTH_REQUIRED', '请先通过官方 CLI 扫码授权。', False)
        # Business commands may refresh an expired token; status alone must not force login.
        return hashlib.sha256(status['open_id'].encode()).hexdigest()

    def business(self, *args):
        result = self.call(*args)
        if result.get('err_no') != 0:
            exc = ProcessingError('CLI_BUSINESS_ERROR', '官方接口未返回可用内容，已保留请求标识。', False)
            exc.log_id = str(result.get('log_id', ''))[:120]
            raise exc
        data = result.get('data')
        if not isinstance(data, dict):
            raise ProcessingError('CLI_SCHEMA_CHANGED', '官方接口资料结构发生变化。', False)
        return data, str(result.get('log_id', ''))[:120]

    def fetch_video_text(self, video_id):
        if not re.fullmatch(r'\d{10,25}', str(video_id)):
            raise ProcessingError('CLI_INPUT_INVALID', '作品 ID 无效。', False)
        data, log_id = self.business('video', 'text', '--video-id', str(video_id))
        text = data.get('high_quality_text')
        if not isinstance(text, str) or not text.strip():
            raise ProcessingError('CLI_TEXT_EMPTY', '作品未提供可用文本。', False)
        return {'text': text, 'log_id': log_id}

    def list_favorites(self, cursor, since=0, count=30):
        data, log_id = self.business('user', 'favorites', '--count', str(count), '--min-time', str(since), '--max-time', str(cursor))
        if not isinstance(data.get('Items'), list) or type(data.get('HasMore')) is not bool:
            raise ProcessingError('CLI_SCHEMA_CHANGED', '收藏列表结构发生变化。', False)
        next_cursor = data.get('Cursor')
        if data['HasMore'] and (type(next_cursor) is not int or not since < next_cursor < cursor):
            raise ProcessingError('CLI_CURSOR_STALLED', '收藏游标未前进，已保留当前进度。', False)
        items = []
        for item in data['Items']:
            try:
                base = item['ItemInfo']['BaseInfo']
                identity = str(base['Id'])
                if not re.fullmatch(r'\d{10,25}', identity):
                    raise ValueError
                authors = [value['BaseInfo'] for value in item.get('RelatedUserInfo', {}).values()
                           if value.get('BaseInfo', {}).get('OpenId') == base.get('OpenUserId')]
                author = authors[0] if authors else {}
                items.append({'id': identity, 'title': base.get('ItemTitle') or base.get('Desc') or '抖音作品 '+identity,
                              'body_text': base.get('Desc') or '', 'published_at': base.get('CreateTime'),
                              'author': {key: author.get(key, '') for key in ('OpenId', 'Nickname', 'UniqueId')}})
            except (KeyError, TypeError, ValueError, AttributeError):
                raise ProcessingError('CLI_SCHEMA_CHANGED', '收藏作品资料不完整，游标未推进。', False) from None
        return {'items': items, 'cursor': next_cursor, 'has_more': data['HasMore'], 'log_id': log_id}
