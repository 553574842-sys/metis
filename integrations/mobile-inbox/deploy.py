"""Run on the existing Linux host after uploading this directory; preserves other routes."""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
DEST = Path('/opt/creator-atlas-mobile')
AUTH = Path('/var/lib/creator-atlas-mobile')
SITE = Path('/etc/nginx/conf.d/weizhentian-https.conf')
SNIPPET = Path('/etc/nginx/snippets/creator-atlas-mobile.conf')
UNIT = Path('/etc/systemd/system/creator-atlas-mobile.service')
QUEUE = Path('/root/.openclaw/workspace/.creator-atlas/inbox.db')
INCLUDE = '    include /etc/nginx/snippets/creator-atlas-mobile.conf;\n'
FILES = ['server.py', 'index.html', 'style.css', 'app.js']


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def main():
    original = SITE.read_text()
    if not QUEUE.is_file() or not Path('/root/.openclaw/workspace/skills/creator-atlas-learning/scripts/queue.py').is_file():
        raise RuntimeError('Existing queue or queue implementation is missing')
    if 'listen 443 ssl;' not in original or 'server_name 203.0.113.10;' not in original:
        raise RuntimeError('HTTPS server configuration does not match the inspected target')
    if DEST.exists() and not (DEST / '.creator-atlas-mobile').is_file():
        raise RuntimeError('Refusing to overwrite an unowned directory')
    if UNIT.exists() and 'Creator Atlas mobile' not in UNIT.read_text():
        raise RuntimeError('Refusing to overwrite an unrelated service')
    if SNIPPET.exists() and not SNIPPET.read_text().startswith('# Creator Atlas mobile intake;'):
        raise RuntimeError('Refusing to overwrite an unrelated nginx snippet')
    backup = Path('/root/.creator-atlas-mobile-backups') / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup.mkdir(parents=True, mode=0o700)
    shutil.copy2(SITE, backup / SITE.name)
    previous = {}
    for path in [SNIPPET, UNIT, *[DEST / name for name in FILES]]:
        if path.is_file():
            previous[path] = path.read_bytes()
            (backup / (path.parent.name + '-' + path.name)).write_bytes(previous[path])
    with sqlite3.connect('file:' + str(QUEUE) + '?mode=ro', uri=True) as source:
        with sqlite3.connect(backup / 'inbox.db') as copy:
            source.backup(copy)
        count = source.execute('SELECT count(*) FROM inbox').fetchone()[0]
    DEST.mkdir(mode=0o755, exist_ok=True)
    AUTH.mkdir(mode=0o700, exist_ok=True)
    (DEST / '.creator-atlas-mobile').write_text('Creator Atlas mobile inbox\n')
    for name in FILES:
        shutil.copy2(HERE / name, DEST / name)
    shutil.copy2(HERE / 'nginx.conf', SNIPPET)
    shutil.copy2(HERE / 'creator-atlas-mobile.service', UNIT)
    if INCLUDE not in original:
        anchor = '    location = /device {'
        if original.count(anchor) != 1:
            raise RuntimeError('Expected unique insertion point is missing')
        SITE.write_text(original.replace(anchor, INCLUDE + anchor, 1))
    try:
        run('nginx', '-t')
        run('systemctl', 'daemon-reload')
        run('systemctl', 'enable', 'creator-atlas-mobile.service')
        run('systemctl', 'restart', 'creator-atlas-mobile.service')
        ready = False
        for _ in range(15):
            try:
                with urlopen('http://127.0.0.1:8794/learn/api/health', timeout=2) as response:
                    ready = json.load(response).get('status') == 'alive'
                if ready:
                    break
            except OSError:
                time.sleep(1)
        if not ready:
            raise RuntimeError('Intake health check failed before public route activation')
        run('systemctl', 'reload', 'nginx')
    except Exception:
        SITE.write_text(original)
        for path, value in previous.items():
            path.write_bytes(value)
        run('nginx', '-t')
        run('systemctl', 'reload', 'nginx')
        raise
    result = {'deployed': True, 'backup': str(backup), 'queue_total_before': count,
              'url': 'https://203.0.113.10/learn/', 'other_https_routes_preserved':
              SITE.read_text().replace(INCLUDE, '') == original.replace(INCLUDE, '')}
    (backup / 'deployment.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == '__main__':
    main()
