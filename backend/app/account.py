"""Client for the optional Metis cloud account service.

The local backend owns the cloud token (stored in runtime/account.json) and
exchanges it for a local session cookie, so the browser never sees the token.
When ``ACCOUNT_SERVER_URL`` is empty the app keeps its existing local login.
"""
import json
import os

import httpx

from .adapters import ProcessingError
from .config import ROOT, settings

ACCOUNT_FILE = ROOT / 'runtime' / 'account.json'


def server_url() -> str:
    return (settings.account_server_url or '').strip().rstrip('/')


def _load() -> dict:
    try:
        data = json.loads(ACCOUNT_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict):
    ACCOUNT_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = ACCOUNT_FILE.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    try:
        os.chmod(temp, 0o600)
    except OSError:
        pass
    temp.replace(ACCOUNT_FILE)


def clear():
    ACCOUNT_FILE.unlink(missing_ok=True)


def stored_user() -> dict | None:
    user = _load().get('user')
    return user if isinstance(user, dict) else None


def _call(method: str, path: str, payload: dict | None = None, token: str | None = None) -> dict:
    base = server_url()
    if not base:
        raise ProcessingError('ACCOUNT_SERVER_MISSING', '尚未配置账号服务器地址。', False)
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    try:
        with httpx.Client(timeout=settings.account_timeout, follow_redirects=False) as client:
            response = client.request(method, base + path, json=payload, headers=headers)
    except httpx.HTTPError:
        raise ProcessingError('ACCOUNT_SERVER_UNREACHABLE', '无法连接账号服务器，请检查网络后重试。', True) from None
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code >= 400:
        error = data.get('error') if isinstance(data, dict) else None
        message = error.get('message') if isinstance(error, dict) else None
        if not isinstance(message, str) or not message:
            message = f'账号服务返回 HTTP {response.status_code}'
        raise ProcessingError(f'ACCOUNT_HTTP_{response.status_code}', message[:200], response.status_code >= 500,
                              severe=response.status_code in {400, 401, 403, 404, 409, 422})
    return data if isinstance(data, dict) else {}


def register(email: str, password: str, name: str = '') -> dict:
    data = _call('POST', '/api/v1/auth/register', {'email': email, 'password': password, 'name': name})
    _remember(data)
    return data.get('user') or {}


def login(email: str, password: str) -> dict:
    data = _call('POST', '/api/v1/auth/login', {'email': email, 'password': password})
    _remember(data)
    return data.get('user') or {}


def _remember(data: dict):
    token = data.get('token')
    user = data.get('user')
    if not isinstance(token, str) or not token or not isinstance(user, dict):
        raise ProcessingError('ACCOUNT_SERVER_INVALID', '账号服务返回的数据无效。', False)
    _save({'token': token, 'user': user})


def verify_saved() -> dict | None:
    """Check the stored cloud token; returns the user when still valid."""
    stored = _load()
    token = stored.get('token')
    if not isinstance(token, str) or not token or not server_url():
        return None
    try:
        data = _call('GET', '/api/v1/auth/me', token=token)
    except ProcessingError as error:
        if error.code == 'ACCOUNT_HTTP_401':
            clear()
        return None
    user = data.get('user')
    if isinstance(user, dict):
        _save({'token': token, 'user': user})
        return user
    return None


def logout():
    stored = _load()
    token = stored.get('token')
    if isinstance(token, str) and token and server_url():
        try:
            _call('POST', '/api/v1/auth/logout', token=token)
        except ProcessingError:
            pass
    clear()
