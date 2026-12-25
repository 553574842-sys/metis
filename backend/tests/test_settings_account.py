import importlib.util
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import account, platform_auth, settings_store
from app.adapters import ProcessingError
from app.config import ROOT, settings
from app.main import app
from app.providers import CompatibleProvider, provider_for


@pytest.fixture
def runtime_file(tmp_path, monkeypatch):
    target = tmp_path / 'settings.json'
    monkeypatch.setattr(settings_store, 'SETTINGS_FILE', target)
    return target


def test_ai_settings_update_masks_key_and_persists(client, runtime_file, monkeypatch):
    for field, value in dict(ai_provider='mock', ai_api_key='', ai_base_url='https://api.openai.com/v1',
                             ai_text_model='', ai_vision_model='', ai_asr_model='', ai_embedding_model='',
                             ai_embedding_base_url='', ai_embedding_api_key='', ai_embedding_provider='api',
                             ai_embedding_dimension=96, cloud_calls_enabled=False).items():
        monkeypatch.setattr(settings, field, value)
    initial = client.get('/api/v1/settings/ai').json()
    assert initial['provider'] == 'mock' and initial['configured'] is True and initial['api_key_set'] is False

    secret = 'sk-test-secret-12345678'
    saved = client.post('/api/v1/settings/ai', json={
        'provider': 'compatible', 'base_url': 'https://api.deepseek.com/v1/', 'api_key': secret,
        'text_model': 'deepseek-chat', 'cloud_calls_enabled': True})
    assert saved.status_code == 200
    view = saved.json()
    assert view['provider'] == 'compatible' and view['configured'] is True
    assert view['api_key_set'] is True and secret not in json.dumps(view)
    assert view['api_key_masked'].endswith('5678') and '…' in view['api_key_masked']
    assert settings.ai_base_url == 'https://api.deepseek.com/v1'
    stored = json.loads(runtime_file.read_text(encoding='utf-8'))
    assert stored['ai_api_key'] == secret

    # Leaving the key blank keeps the stored value; clear_api_key removes it.
    kept = client.post('/api/v1/settings/ai', json={
        'provider': 'compatible', 'base_url': 'https://api.deepseek.com/v1', 'text_model': 'deepseek-chat',
        'cloud_calls_enabled': True})
    assert kept.json()['api_key_set'] is True
    cleared = client.post('/api/v1/settings/ai', json={
        'provider': 'compatible', 'base_url': 'https://api.deepseek.com/v1', 'text_model': 'deepseek-chat',
        'clear_api_key': True})
    assert cleared.json()['api_key_set'] is False and settings.ai_api_key == ''

    bad = client.post('/api/v1/settings/ai', json={'provider': 'compatible', 'base_url': 'http://insecure.example/v1'})
    assert bad.status_code == 409 and 'HTTPS' in bad.json()['error']['message']


def test_ai_connection_test_reports_success_and_auth_failure(monkeypatch):
    def transport(request: httpx.Request) -> httpx.Response:
        assert request.url.path == '/v1/chat/completions'
        if request.headers.get('authorization') == 'Bearer good-key':
            return httpx.Response(200, json={'choices': [{'message': {'content': 'OK'}}]})
        return httpx.Response(401, json={'error': {'message': 'invalid api key'}})

    original = httpx.Client
    monkeypatch.setattr(settings_store.httpx, 'Client', lambda **kwargs: original(transport=httpx.MockTransport(transport), **kwargs))
    ok = settings_store.test_ai({'provider': 'compatible', 'base_url': 'https://api.deepseek.com/v1',
                                 'api_key': 'good-key', 'text_model': 'deepseek-chat'})
    assert ok['ok'] is True and 'deepseek-chat' in ok['message']
    denied = settings_store.test_ai({'provider': 'compatible', 'base_url': 'https://api.deepseek.com/v1',
                                     'api_key': 'bad-key', 'text_model': 'deepseek-chat'})
    assert denied['ok'] is False and 'API Key 无效' in denied['message']


def test_compatible_provider_parses_chat_completions_and_falls_back_to_hash_vectors(monkeypatch):
    for field, value in dict(ai_provider='compatible', cloud_calls_enabled=True, ai_api_key='test-key',
                             ai_base_url='https://api.deepseek.com/v1', ai_text_model='deepseek-chat',
                             ai_vision_model='', ai_asr_model='', ai_embedding_model='').items():
        monkeypatch.setattr(settings, field, value)

    def transport(request: httpx.Request) -> httpx.Response:
        assert request.url.path == '/v1/chat/completions'
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop',
            'message': {'content': '```json\n{"ok": true, "items": [1, 2]}\n```'}}]})

    original = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kwargs: original(transport=httpx.MockTransport(transport), **kwargs))
    provider = provider_for()
    assert isinstance(provider, CompatibleProvider)
    assert provider.structured('验证', {'type': 'object'}) == {'ok': True, 'items': [1, 2]}
    vectors = provider.embed_texts(['一', '二'])
    assert len(vectors) == 2 and len(vectors[0]) == settings.ai_embedding_dimension
    with pytest.raises(ProcessingError) as error:
        provider.transcribe_audio('unused.wav')
    assert error.value.code == 'AI_WAITING_CONFIGURATION'


def test_platform_login_spawns_script_and_reports_status(client, runtime_file, monkeypatch, tmp_path):
    settings.douyin_session_file = tmp_path / 'douyin-session.json'
    settings.xhs_session_file = tmp_path / 'xhs-session.json'
    settings.adapter_douyin_mode = 'mock'
    settings.adapter_xhs_mode = 'mock'
    settings.platform_requests_enabled = False
    monkeypatch.setattr(platform_auth, '_running', {})
    monkeypatch.setattr(platform_auth, '_resolve_node', lambda path: '/usr/bin/node')
    spawned = {}

    class FakeProcess:
        def __init__(self, command, **kwargs):
            spawned['command'] = command
            spawned['kwargs'] = kwargs

        def poll(self):
            return None

    monkeypatch.setattr(platform_auth.subprocess, 'Popen', FakeProcess)
    result = client.post('/api/v1/platforms/douyin/login', json={'channel': 'chrome'})
    assert result.status_code == 200
    body = result.json()
    assert body['started'] is True and body['login_running'] is True
    assert spawned['command'][-2:].__str__().find('douyin-login.cjs') >= 0
    assert spawned['command'][-1] == 'chrome'
    assert settings.adapter_douyin_mode == 'browser' and settings.platform_requests_enabled is True

    status = client.get('/api/v1/platforms/status').json()['items']
    douyin = next(item for item in status if item['platform'] == 'douyin')
    assert douyin['login_running'] is True and douyin['session_exists'] is False


def _load_account_server(tmp_path, monkeypatch):
    monkeypatch.setenv('ACCOUNT_DB_PATH', str(tmp_path / 'accounts.db'))
    spec = importlib.util.spec_from_file_location('metis_account_server', ROOT / 'account_server' / 'server.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cloud_account_register_login_and_restore_flow(tmp_path, monkeypatch):
    server_module = _load_account_server(tmp_path, monkeypatch)
    cloud = TestClient(server_module.app)

    class Proxy:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def request(self, method, url, json=None, headers=None):
            path = url.removeprefix('http://account.test')
            response = cloud.request(method, path, json=json, headers=headers)
            return httpx.Response(response.status_code, content=response.content, headers=response.headers)

    monkeypatch.setattr(account, 'ACCOUNT_FILE', tmp_path / 'account.json')
    monkeypatch.setattr(account.httpx, 'Client', lambda **kwargs: Proxy())
    monkeypatch.setattr(settings, 'account_server_url', 'http://account.test')
    monkeypatch.setattr(settings, 'account_required', True)
    monkeypatch.setattr(settings, 'local_passwordless', True)

    with TestClient(app) as browser, cloud:
        assert browser.get('/api/v1/account/config').json() == {'required': True, 'server_configured': True}
        assert browser.post('/api/v1/auth/local').status_code == 403

        registered = browser.post('/api/v1/account/register', json={
            'email': 'demo@example.com', 'password': 'correct-horse-battery', 'name': '演示用户'})
        assert registered.status_code == 200
        data = registered.json()
        assert data['user']['email'] == 'demo@example.com' and data['user']['name'] == '演示用户'
        browser.headers.update({'X-CSRF-Token': data['csrf_token']})
        profile = browser.get('/api/v1/auth/me').json()
        assert profile['account']['email'] == 'demo@example.com'

        # A fresh browser without cookies can restore a local session from the saved cloud token.
        other = TestClient(app)
        restored = other.post('/api/v1/account/restore')
        assert restored.status_code == 200 and restored.json()['user']['email'] == 'demo@example.com'

        status = browser.get('/api/v1/account/status').json()
        assert status['logged_in'] is True and status['user']['email'] == 'demo@example.com'

        duplicate = browser.post('/api/v1/account/register', json={
            'email': 'demo@example.com', 'password': 'correct-horse-battery'})
        assert duplicate.status_code == 409

        browser.post('/api/v1/account/logout')
        assert not account.ACCOUNT_FILE.exists()
        fresh = TestClient(app)
        failed = fresh.post('/api/v1/account/login', json={'email': 'demo@example.com', 'password': 'wrong-password'})
        assert failed.status_code in {401, 409}
        logged = fresh.post('/api/v1/account/login', json={'email': 'demo@example.com', 'password': 'correct-horse-battery'})
        assert logged.status_code == 200 and logged.json()['user']['email'] == 'demo@example.com'