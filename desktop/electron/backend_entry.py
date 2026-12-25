"""Packaged backend entry point built with PyInstaller.

Electron starts this executable with METIS_HOME (writable per-user folder)
and METIS_BUNDLE (read-only resources folder containing frontend/dist,
scripts, fixtures, ffmpeg and alembic). It prepares local config, runs
migrations, seeds the mock demo on a fresh install and serves the app on a
random localhost port.
"""
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import threading
import time
from urllib.request import urlopen

HOME = Path(os.environ.get('METIS_HOME') or Path.home() / '.metis')
BUNDLE = Path(os.environ.get('METIS_BUNDLE') or Path(__file__).resolve().parents[2])
os.environ['METIS_HOME'] = str(HOME)
os.environ['METIS_BUNDLE'] = str(BUNDLE)


def prepare_home():
    HOME.mkdir(parents=True, exist_ok=True)
    example = BUNDLE / '.env.example'
    target = HOME / '.env'
    if not target.exists() and example.is_file():
        value = example.read_text(encoding='utf-8').replace(
            'ADMIN_PASSWORD=CHANGE_ME_USE_INIT_SCRIPT', 'ADMIN_PASSWORD=' + secrets.token_urlsafe(24)).replace(
            'POSTGRES_PASSWORD=CHANGE_ME_USE_INIT_SCRIPT', 'POSTGRES_PASSWORD=' + secrets.token_urlsafe(24))
        target.write_text(value, encoding='utf-8')
    local = HOME / '.env.local'
    if not local.exists():
        local.write_text(
            'DATABASE_URL=sqlite:///' + (HOME / 'data' / 'atlas.db').as_posix() + '\n'
            'TASK_MODE=local\n'
            'DATA_DIR=' + (HOME / 'data').as_posix() + '\n'
            'BACKUP_DIR=' + (HOME / 'backups').as_posix() + '\n'
            'LOCAL_PASSWORDLESS=true\n', encoding='utf-8')
    (HOME / 'runtime').mkdir(exist_ok=True)


prepare_home()
sys.path.insert(0, str(BUNDLE / 'backend'))

from alembic import command as alembic_command  # noqa: E402
from alembic.config import Config as AlembicConfig  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import Session  # noqa: E402
from app.main import add_creator, app  # noqa: E402
from app.models import Creator  # noqa: E402
from app.schemas import CreatorInput  # noqa: E402
from app.security import initialize_admin  # noqa: E402


def migrate():
    config = AlembicConfig(str(BUNDLE / 'backend' / 'alembic.ini'))
    config.set_main_option('script_location', str(BUNDLE / 'backend' / 'alembic'))
    alembic_command.upgrade(config, 'head')
    with Session() as db:
        initialize_admin(db)


def seed_demo():
    if (HOME / '.metis-started').exists():
        return
    with Session() as db:
        empty = db.scalar(select(Creator.id).limit(1)) is None
    if empty and settings.ai_provider == settings.adapter_douyin_mode == settings.adapter_xhs_mode == 'mock':
        from app.jobs import run_until_idle
        from app.knowledge import daily_report
        from datetime import datetime
        from zoneinfo import ZoneInfo
        creators = json.loads((BUNDLE / 'fixtures' / 'mock_creators.json').read_text(encoding='utf-8'))
        with Session() as db:
            for creator in creators:
                add_creator(db, CreatorInput(**creator))
        run_until_idle()
        with Session() as db:
            daily_report(db, datetime.now(ZoneInfo(settings.app_timezone)).date().isoformat())
    (HOME / '.metis-started').touch()


def open_when_ready(url):
    for _ in range(100):
        try:
            with urlopen(url + '/health', timeout=1) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.3)


def serve():
    if (BUNDLE / 'ffmpeg' / 'bin').is_dir():
        os.environ['PATH'] = str(BUNDLE / 'ffmpeg' / 'bin') + os.pathsep + os.environ['PATH']
    migrate()
    seed_demo()
    import uvicorn
    runtime = HOME / 'runtime'
    runtime.mkdir(parents=True, exist_ok=True)
    with socket.socket() as listener:
        port = int(os.environ.get('METIS_PORT') or 0)
        listener.bind(('127.0.0.1', port))
        url = f'http://127.0.0.1:{listener.getsockname()[1]}'
        settings.app_base_url = url
        settings.allowed_origins = url
        (runtime / 'portable-url.txt').write_text(url, encoding='ascii')
        print(f'Metis  {url}', flush=True)
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, proxy_headers=False))
        server.run(sockets=[listener])


if __name__ == '__main__':
    serve()
