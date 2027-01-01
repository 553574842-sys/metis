"""Runtime, local-only settings editable from the web UI.

Values are stored in ``runtime/settings.json`` (never committed) and applied
to the in-process ``settings`` object so the next provider/worker call picks
them up without restarting the backend.
"""
import json
import os
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from . import providers  # noqa: F401  (kept for patchability in tests)
from .adapters import ProcessingError
from .config import ROOT, settings

SETTINGS_FILE = ROOT / 'runtime' / 'settings.json'

AI_FIELDS = (
    'skill_models',
    'ai_provider', 'ai_base_url', 'ai_api_key', 'ai_text_model', 'ai_vision_model',
    'ai_asr_model', 'ai_embedding_model', 'ai_embedding_base_url', 'ai_embedding_api_key',
    'ai_embedding_provider', 'ai_embedding_dimension', 'cloud_calls_enabled',
)
PLATFORM_FIELDS = (
    'adapter_douyin_mode', 'adapter_xhs_mode', 'adapter_apple_podcasts_mode', 'adapter_xiaoyuzhou_mode',
    'adapter_youtube_mode', 'adapter_reddit_mode', 'adapter_twitter_mode', 'adapter_wechat_mode',
    'adapter_bilibili_mode', 'adapter_tiktok_mode', 'adapter_instagram_mode', 'instagram_instaloader',
    'platform_requests_enabled', 'creator_profile_sync_enabled',
    'youtube_cookie_file', 'twitter_cookie_file', 'reddit_client_id', 'reddit_client_secret',
    'reddit_browser_channel', 'reddit_node_path',
    'wechat_browser_channel', 'wechat_node_path',
    'bilibili_browser_channel', 'bilibili_node_path',
    'tiktok_browser_channel', 'tiktok_node_path',
    'instagram_browser_channel', 'instagram_node_path',
    'douyin_browser_channel', 'xhs_browser_channel', 'douyin_node_path', 'xhs_node_path',
)
FIELDS = AI_FIELDS + PLATFORM_FIELDS
PROVIDERS = {'mock', 'openai', 'compatible', 'minimax', 'local'}
CHANNELS = {'msedge', 'chrome', 'chromium'}
MODES = {'mock', 'browser', 'real'}


def _load_file() -> dict:
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _coerce(key: str, value):
    if key == 'skill_models':
        from .skill_models import merge_roles
        return merge_roles(value, {})
    if key == 'ai_embedding_dimension':
        try:
            return max(1, min(2000, int(value)))
        except (TypeError, ValueError):
            return None
    if key in {'cloud_calls_enabled', 'platform_requests_enabled', 'instagram_instaloader', 'creator_profile_sync_enabled'}:
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {'1', 'true', 'yes', 'on'}
    return str(value).strip()[:2000]


def apply_runtime_settings(data: dict | None = None):
    """Apply persisted overrides onto the shared settings object."""
    data = _load_file() if data is None else data
    for key in FIELDS:
        if key not in data or data[key] is None:
            continue
        value = _coerce(key, data[key])
        if value is not None:
            setattr(settings, key, value)


def load_runtime_settings():
    apply_runtime_settings()


def _save():
    payload = {key: getattr(settings, key) for key in FIELDS}
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = SETTINGS_FILE.with_suffix('.tmp')
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    temp.replace(SETTINGS_FILE)


def mask_key(value: str) -> str:
    if not value:
        return ''
    if len(value) <= 8:
        return '••••' + value[-2:]
    return value[:3] + '…' + value[-4:]


def _validate_url(url: str, *, allow_loopback_http=False):
    if not url:
        return ''
    parsed = urlsplit(url)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ProcessingError('AI_CONFIG_INVALID', 'API 地址不能包含账号、查询参数或锚点。', False)
    if parsed.scheme == 'https' and parsed.hostname:
        return url.rstrip('/')
    if allow_loopback_http and parsed.scheme == 'http' and parsed.hostname in {'127.0.0.1', 'localhost', '::1'}:
        return url.rstrip('/')
    raise ProcessingError('AI_CONFIG_INVALID', 'API 地址必须是有效的 HTTPS 地址。', False)


def ai_configured(provider: str | None = None) -> bool:
    provider = provider or settings.ai_provider
    if provider == 'mock':
        return True
    if provider == 'local':
        return settings.ai_embedding_provider == 'local' and all(
            (settings.ai_text_model, settings.ai_vision_model, settings.ai_asr_model, settings.ai_embedding_model))
    if provider == 'compatible':
        return bool(settings.cloud_calls_enabled and settings.ai_api_key and settings.ai_base_url and settings.ai_text_model)
    if provider == 'minimax':
        return bool(settings.cloud_calls_enabled and settings.ai_api_key and settings.ai_text_model
                    and settings.ai_vision_model and settings.ai_asr_model and settings.ai_embedding_model
                    and (settings.ai_embedding_provider == 'local' or (settings.ai_embedding_base_url and settings.ai_embedding_api_key)))
    return bool(settings.cloud_calls_enabled and settings.ai_api_key and settings.ai_text_model
                and settings.ai_vision_model and settings.ai_asr_model and settings.ai_embedding_model)


def ai_view() -> dict:
    return {
        'provider': settings.ai_provider,
        'skill_models': {role: dict(mode=row['mode'], base_url=row['base_url'], model=row['model'],
                                    api_key_set=bool(row.get('api_key'))) for role,row in settings.skill_models.items()},
        'base_url': settings.ai_base_url,
        'text_model': settings.ai_text_model,
        'vision_model': settings.ai_vision_model,
        'asr_model': settings.ai_asr_model,
        'embedding_model': settings.ai_embedding_model,
        'embedding_base_url': settings.ai_embedding_base_url,
        'embedding_provider': settings.ai_embedding_provider,
        'embedding_dimension': settings.ai_embedding_dimension,
        'cloud_calls_enabled': settings.cloud_calls_enabled,
        'api_key_set': bool(settings.ai_api_key),
        'api_key_masked': mask_key(settings.ai_api_key),
        'embedding_api_key_set': bool(settings.ai_embedding_api_key),
        'embedding_api_key_masked': mask_key(settings.ai_embedding_api_key),
        'configured': ai_configured(),
    }


def update_ai(payload: dict) -> dict:
    provider = str(payload.get('provider', settings.ai_provider)).strip()
    if provider not in PROVIDERS:
        raise ProcessingError('AI_CONFIG_INVALID', '不支持的服务商类型。', False)
    base_url = _validate_url(str(payload.get('base_url', settings.ai_base_url)).strip(),
                             allow_loopback_http=provider == 'local')
    if provider != 'local' and not base_url:
        raise ProcessingError('AI_CONFIG_INVALID', '请填写 API 地址。', False)
    values = {key: str(payload.get(key, '') or '').strip()[:500] if key in payload else None
              for key in ('text_model', 'vision_model', 'asr_model', 'embedding_model')}
    embedding_provider = str(payload.get('embedding_provider', settings.ai_embedding_provider) or 'api')
    if embedding_provider not in {'api', 'local'}:
        raise ProcessingError('AI_CONFIG_INVALID', '向量服务只能选择 api 或 local。', False)
    embedding_base_url = _validate_url(str(payload.get('embedding_base_url', settings.ai_embedding_base_url) or '').strip())
    try:
        dimension = int(payload.get('embedding_dimension', settings.ai_embedding_dimension))
    except (TypeError, ValueError):
        raise ProcessingError('AI_CONFIG_INVALID', '向量维度必须是数字。', False) from None
    if not 1 <= dimension <= 2000:
        raise ProcessingError('AI_CONFIG_INVALID', '向量维度需在 1 到 2000 之间。', False)

    from .skill_models import merge_roles
    settings.skill_models = merge_roles(payload.get('skill_models',{}), settings.skill_models)
    settings.ai_provider = provider
    settings.ai_base_url = base_url
    settings.ai_embedding_provider = embedding_provider
    settings.ai_embedding_base_url = embedding_base_url
    settings.ai_embedding_dimension = dimension
    settings.cloud_calls_enabled = bool(payload.get('cloud_calls_enabled', settings.cloud_calls_enabled))
    for key, field in (('text_model', 'ai_text_model'), ('vision_model', 'ai_vision_model'),
                       ('asr_model', 'ai_asr_model'), ('embedding_model', 'ai_embedding_model')):
        if values[key] is not None:
            setattr(settings, field, values[key])
    if payload.get('clear_api_key'):
        settings.ai_api_key = ''
    elif str(payload.get('api_key', '') or '').strip():
        settings.ai_api_key = str(payload['api_key']).strip()[:2000]
    if payload.get('clear_embedding_api_key'):
        settings.ai_embedding_api_key = ''
    elif str(payload.get('embedding_api_key', '') or '').strip():
        settings.ai_embedding_api_key = str(payload['embedding_api_key']).strip()[:2000]
    _save()
    return ai_view()


def _http_error_message(status: int, body: str) -> str:
    detail = ''
    try:
        data = json.loads(body)
        if isinstance(data, dict):
            error = data.get('error')
            if isinstance(error, dict):
                detail = str(error.get('message') or '')
            elif isinstance(error, str):
                detail = error
            detail = detail or str(data.get('message') or data.get('base_resp', {}).get('status_msg') or '')
    except ValueError:
        detail = ''
    detail = ' '.join(detail.split())[:180]
    base = {401: 'API Key 无效或没有权限', 403: 'API Key 没有访问该模型的权限', 404: '接口地址或模型名称不存在',
            429: '请求过于频繁或账户额度不足'}.get(status)
    if not base:
        base = '服务商暂时不可用' if status >= 500 else f'服务商返回 HTTP {status}'
    return f'{base}：{detail}' if detail else base


def test_ai(payload: dict) -> dict:
    """Make one lightweight text call with the submitted (or saved) values."""
    provider = str(payload.get('provider', settings.ai_provider)).strip()
    base_url = str(payload.get('base_url', settings.ai_base_url) or '').strip().rstrip('/')
    api_key = str(payload.get('api_key', '') or '').strip() or settings.ai_api_key
    model = str(payload.get('text_model', settings.ai_text_model) or '').strip()
    start = time.monotonic()
    if provider == 'mock':
        return {'ok': True, 'message': 'Mock 演示模式不需要连接测试。', 'latency_ms': 0}
    try:
        base_url = _validate_url(base_url, allow_loopback_http=provider == 'local')
    except ProcessingError as error:
        return {'ok': False, 'message': error.message, 'latency_ms': 0}
    if not base_url:
        return {'ok': False, 'message': '请先填写 API 地址。', 'latency_ms': 0}
    if provider == 'local':
        try:
            with httpx.Client(timeout=8, trust_env=False, follow_redirects=False) as client:
                response = client.get(base_url + '/api/tags')
            if response.status_code >= 400:
                return {'ok': False, 'message': _http_error_message(response.status_code, response.text), 'latency_ms': 0}
            names = [str(x.get('name', '')) for x in response.json().get('models', []) if isinstance(x, dict)]
            if model and names and model not in names:
                return {'ok': False, 'message': f'本机 Ollama 未找到模型 {model}。', 'latency_ms': int((time.monotonic() - start) * 1000)}
            return {'ok': True, 'message': '已连接本机 Ollama。', 'latency_ms': int((time.monotonic() - start) * 1000)}
        except (httpx.HTTPError, ValueError):
            return {'ok': False, 'message': '无法连接本机 Ollama，请确认服务已启动。', 'latency_ms': 0}
    if not api_key:
        return {'ok': False, 'message': '请先填写 API Key。', 'latency_ms': 0}
    if not model:
        return {'ok': False, 'message': '请先填写文本模型名称。', 'latency_ms': 0}
    payload_json = {'model': model, 'stream': False,
                    'messages': [{'role': 'user', 'content': '只回复 OK'}], 'max_tokens': 8}
    try:
        with httpx.Client(timeout=25, trust_env=False, follow_redirects=False) as client:
            response = client.post(base_url + '/chat/completions', json=payload_json,
                                   headers={'Authorization': 'Bearer ' + api_key})
        latency = int((time.monotonic() - start) * 1000)
        if response.status_code >= 400:
            return {'ok': False, 'message': _http_error_message(response.status_code, response.text), 'latency_ms': latency}
        try:
            data = response.json()
        except ValueError:
            return {'ok': False, 'message': '服务商返回的不是有效 JSON。', 'latency_ms': latency}
        if isinstance(data, dict) and isinstance(data.get('base_resp'), dict) and data['base_resp'].get('status_code', 0) not in {0, None}:
            status = data['base_resp']
            return {'ok': False, 'message': f"MiniMax 返回状态 {status.get('status_code')}：{status.get('status_msg', '')}".strip(), 'latency_ms': latency}
        choices = data.get('choices') if isinstance(data, dict) else None
        if not isinstance(choices, list) or not choices:
            return {'ok': False, 'message': '服务商响应中没有 choices，请确认模型名称和支持的接口。', 'latency_ms': latency}
        return {'ok': True, 'message': f'连接成功，模型 {model} 可用。', 'latency_ms': latency}
    except httpx.TimeoutException:
        return {'ok': False, 'message': '连接超时，请检查网络或代理。', 'latency_ms': int((time.monotonic() - start) * 1000)}
    except httpx.HTTPError:
        return {'ok': False, 'message': '无法连接服务商，请检查 API 地址和网络。', 'latency_ms': int((time.monotonic() - start) * 1000)}


def platform_view() -> dict:
    from .platform_registry import implemented_platforms
    view = {'requests_enabled': settings.platform_requests_enabled,
            'creator_profile_sync_enabled': settings.creator_profile_sync_enabled}
    for spec in implemented_platforms():
        if not spec.mode_attr:
            continue
        mode = getattr(settings, spec.mode_attr)
        view[spec.id] = {
            'enabled': mode != 'mock',
            'mode': mode,
            'channel': getattr(settings, spec.channel_attr) if spec.channel_attr else '',
            'node_path': getattr(settings, spec.node_attr) if spec.node_attr else '',
            'auth_kind': spec.auth_kind,
            'label': spec.label,
        }
        if spec.id == 'youtube':
            view[spec.id]['cookie_file_set'] = bool(settings.youtube_cookie_file)
        if spec.id == 'reddit':
            view[spec.id]['client_id_set'] = bool(settings.reddit_client_id)
            view[spec.id]['client_secret_set'] = bool(settings.reddit_client_secret)
        if spec.id == 'twitter':
            from .twitter import cookie_status
            view[spec.id].update(cookie_status())
        if spec.id == 'instagram':
            view[spec.id]['instaloader'] = bool(settings.instagram_instaloader)
    return view


def update_platform(payload: dict) -> dict:
    from .platform_registry import implemented_platforms, require_platform
    platform = str(payload.get('platform', '')).strip()
    spec = require_platform(platform)
    if not spec.implemented or not spec.mode_attr or spec.auth_kind not in {'browser_session', 'none'}:
        raise ProcessingError('PLATFORM_CONFIG_INVALID', '不支持的平台。', False)
    channel = str(payload.get('channel', '') or '').strip()
    node_path = str(payload.get('node_path', '') or '').strip()
    if channel:
        if channel not in CHANNELS:
            raise ProcessingError('PLATFORM_CONFIG_INVALID', '浏览器只能选择 Edge、Chrome 或 Chromium。', False)
        if not spec.channel_attr:
            raise ProcessingError('PLATFORM_CONFIG_INVALID', '该平台不使用浏览器通道。', False)
        setattr(settings, spec.channel_attr, channel)
    if node_path:
        if not spec.node_attr:
            raise ProcessingError('PLATFORM_CONFIG_INVALID', '该平台不使用 Node 路径。', False)
        setattr(settings, spec.node_attr, node_path[:500])
    if spec.id == 'youtube' and 'cookie_file' in payload:
        settings.youtube_cookie_file = str(payload.get('cookie_file') or '').strip()[:500]
    if spec.id == 'reddit':
        if 'client_id' in payload:
            settings.reddit_client_id = str(payload.get('client_id') or '').strip()[:200]
        if 'client_secret' in payload:
            settings.reddit_client_secret = str(payload.get('client_secret') or '').strip()[:200]
    if spec.id == 'twitter' and ('auth_token' in payload or 'ct0' in payload):
        from .twitter import save_cookies
        save_cookies(str(payload.get('auth_token') or ''), str(payload.get('ct0') or ''))
    if spec.id == 'instagram' and 'instaloader' in payload:
        settings.instagram_instaloader = bool(payload.get('instaloader'))
    if 'enabled' in payload:
        mode = ('browser' if spec.auth_kind == 'browser_session' else 'feed') if payload.get('enabled') else 'mock'
        setattr(settings, spec.mode_attr, mode)
    browser_on = any(getattr(settings, item.mode_attr) not in {'', 'mock'} for item in implemented_platforms() if item.mode_attr)
    if browser_on:
        settings.platform_requests_enabled = True
    elif 'enabled' in payload and not payload.get('enabled') and not browser_on:
        settings.platform_requests_enabled = False
    _save()
    return platform_view()
