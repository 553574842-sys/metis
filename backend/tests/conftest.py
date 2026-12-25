import os
import sys
import tempfile
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]
(ROOT/'runtime').mkdir(exist_ok=True)
TEST_ROOT = Path(tempfile.mkdtemp(prefix='pytest-',dir=ROOT/'runtime')).resolve()
os.environ.update(DATABASE_URL='sqlite:///'+(TEST_ROOT/'test.db').as_posix(), DATA_DIR=(TEST_ROOT/'data').as_posix(),
                  BACKUP_DIR=(TEST_ROOT/'backups').as_posix(), ADMIN_PASSWORD='test-only-private-password', TASK_MODE='disabled',
                  AI_PROVIDER='mock', CLOUD_CALLS_ENABLED='false', ADAPTER_DOUYIN_MODE='mock', ADAPTER_XHS_MODE='mock', LOCAL_PASSWORDLESS='false',
                  BRAIN_SYNC_ENABLED='false', REFLECTION_ENABLED='false')
sys.path.insert(0,str(ROOT/'backend'))
from app.db import Base, Session, engine
from app import models
from app.config import settings
from app.main import app, login_attempts
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def isolated_database():
    assert Path(engine.url.database).resolve().is_relative_to(TEST_ROOT)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    login_attempts.clear()
    yield


@pytest.fixture
def db():
    with Session() as session:
        yield session


@pytest.fixture
def client():
    with TestClient(app) as client:
        response = client.post('/api/v1/auth/login',json={'password':settings.admin_password})
        assert response.status_code==200
        client.headers.update({'X-CSRF-Token':response.json()['csrf_token']})
        yield client
