"""Start the self-contained desktop/portable build on the local computer."""
import os
from pathlib import Path
import socket
import subprocess
import sys
from threading import Thread
import time
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser


BUNDLE = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get('METIS_HOME') or BUNDLE)
os.environ.setdefault('METIS_BUNDLE', str(BUNDLE))
os.environ.setdefault('METIS_HOME', str(ROOT))


def open_when_ready(url):
    if os.environ.get('METIS_NO_BROWSER') == '1':
        return
    for _ in range(100):
        try:
            with urlopen(url + '/health', timeout=1) as response:
                if response.status == 200:
                    webbrowser.open(url)
                    return
        except (OSError, URLError):
            time.sleep(0.3)


def serve():
    ffmpeg = BUNDLE / 'ffmpeg' / 'bin'
    if ffmpeg.is_dir():
        os.environ['PATH'] = str(ffmpeg) + os.pathsep + os.environ['PATH']
    sys.path.insert(0, str(BUNDLE / 'backend'))

    # Seed only an empty installation. Keep migration and seed processes isolated
    # so settings created during initialization are read afresh on startup.
    manage = str(BUNDLE / 'scripts' / 'manage.py')
    subprocess.run([sys.executable, manage, 'init'], check=True, env=os.environ.copy())
    from app.config import settings
    from app.db import Session
    from app.models import Creator
    from sqlalchemy import select
    if not (ROOT / '.metis-started').exists():
        with Session() as db:
            empty = db.scalar(select(Creator.id).limit(1)) is None
        if empty and settings.ai_provider == settings.adapter_douyin_mode == settings.adapter_xhs_mode == 'mock':
            subprocess.run([sys.executable, manage, 'demo'], check=True, env=os.environ.copy())
        (ROOT / '.metis-started').touch()

    import uvicorn
    runtime = ROOT / 'runtime'
    runtime.mkdir(parents=True, exist_ok=True)
    with socket.socket() as listener:
        port = int(os.environ.get('METIS_PORT') or 0)
        listener.bind(('127.0.0.1', port))
        url = f'http://127.0.0.1:{listener.getsockname()[1]}'
        settings.app_base_url = url
        settings.allowed_origins = url
        (runtime / 'portable-url.txt').write_text(url, encoding='ascii')
        print(f'Metis  {url}', flush=True)
        Thread(target=open_when_ready, args=(url,), daemon=True).start()
        server = uvicorn.Server(uvicorn.Config('app.main:app', access_log=False, proxy_headers=False))
        server.run(sockets=[listener])


def main():
    from filelock import FileLock, Timeout

    ROOT.mkdir(parents=True, exist_ok=True)
    os.chdir(ROOT)
    runtime = ROOT / 'runtime'
    runtime.mkdir(exist_ok=True)
    try:
        with FileLock(runtime / 'portable.lock', timeout=0):
            address = runtime / 'portable-url.txt'
            address.unlink(missing_ok=True)
            serve()
    except Timeout:
        address = runtime / 'portable-url.txt'
        if address.is_file() and os.environ.get('METIS_NO_BROWSER') != '1':
            webbrowser.open(address.read_text(encoding='ascii'))
        else:
            print('Metis 正在启动，请稍候。')


if __name__ == '__main__':
    main()
