import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.config import settings
from app.main import app
from app.models import Key, Principal
from app.security import initialize_admin


@pytest.fixture
def local_client(monkeypatch):
    monkeypatch.setattr(settings, 'local_passwordless', True)
    with TestClient(app, base_url='http://127.0.0.1:8000', client=('127.0.0.1', 45000)) as client:
        yield client


def test_local_passwordless_session_keeps_csrf_and_agent_scope(local_client, db):
    assert local_client.get('/api/v1/overview').status_code == 401
    response = local_client.post('/api/v1/auth/local', headers={'Origin': 'http://127.0.0.1:8000', 'Sec-Fetch-Site': 'same-origin'})
    assert response.status_code == 200
    assert local_client.get('/api/v1/auth/me').json()['local_passwordless'] is True
    assert local_client.get('/api/v1/overview').status_code == 200
    assert db.scalar(select(Key).where(Key.kind == 'local_session'))
    assert local_client.post('/api/v1/system/api-keys', json={'name': 'local-agent'}).status_code == 403
    local_client.headers['X-CSRF-Token'] = response.json()['csrf_token']
    created = local_client.post('/api/v1/system/api-keys', json={'name': 'local-agent'})
    assert created.status_code == 200
    with TestClient(app, base_url='http://127.0.0.1:8000', client=('127.0.0.1', 45001)) as agent:
        agent.headers['Authorization'] = 'Bearer ' + created.json()['key']
        assert agent.get('/api/v1/knowledge/search').status_code == 200
        assert agent.post('/api/v1/auth/local').status_code == 403
        assert agent.post('/api/v1/system/api-keys', json={'name': 'escalate'}).status_code == 403
    assert local_client.post('/api/v1/auth/logout').status_code == 200
    assert local_client.get('/api/v1/overview').status_code == 401
    assert local_client.post('/api/v1/auth/local').status_code == 200


@pytest.mark.parametrize('headers', [
    {'Origin': 'https://attacker.invalid'},
    {'Origin': 'null'},
    {'Origin': 'http://localhost:8000'},
    {'Sec-Fetch-Site': 'cross-site'},
    {'Sec-Fetch-Site': 'same-site'},
    {'Host': 'attacker.invalid'},
    {'Host': '127.0.0.1.attacker.invalid'},
    {'Host': '127.0.0.1:invalid'},
    {'X-Forwarded-For': '100.64.0.5'},
    {'Forwarded': 'for=100.64.0.5'},
    {'X-Forwarded-Host': 'computer.tailnet.ts.net'},
    {'X-Forwarded-Proto': 'https'},
    {'X-Real-IP': '100.64.0.5'},
    {'Tailscale-User-Login': 'remote-user'},
])
def test_remote_origins_hosts_and_proxies_cannot_use_local_entry(local_client, headers):
    assert local_client.post('/api/v1/auth/local', headers=headers).status_code == 403


def test_local_cookie_is_rejected_from_remote_and_proxy(local_client):
    assert local_client.post('/api/v1/auth/local').status_code == 200
    with TestClient(app, base_url='http://127.0.0.1:8000', client=('192.168.1.20', 45001)) as remote:
        remote.cookies.update(local_client.cookies)
        assert remote.post('/api/v1/auth/local').status_code == 403
        assert remote.get('/api/v1/overview').status_code == 401
    assert local_client.get('/api/v1/overview', headers={'X-Forwarded-For': '100.64.0.5'}).status_code == 401
    assert local_client.get('/api/v1/overview', headers={'Host': 'computer.tailnet.ts.net'}).status_code == 401


def test_passwordless_disabled_requires_login(local_client, monkeypatch):
    monkeypatch.setattr(settings, 'local_passwordless', False)
    assert local_client.post('/api/v1/auth/local').status_code == 403
    assert local_client.get('/api/v1/overview').status_code == 401


def test_local_only_initialization_does_not_require_password(db, monkeypatch):
    monkeypatch.setattr(settings, 'local_passwordless', True)
    monkeypatch.setattr(settings, 'admin_password', '')
    initialize_admin(db)
    assert db.scalar(select(Principal)) is None
    with TestClient(app, base_url='http://localhost:8000', client=('::1', 45000)) as client:
        assert client.post('/api/v1/auth/local', headers={'Origin': 'http://localhost:8000'}).status_code == 200
        assert client.get('/api/v1/overview').status_code == 200
