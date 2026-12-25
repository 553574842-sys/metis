"""Small authenticated HTTPS-proxied intake for the existing OpenClaw queue."""
import argparse
from collections import defaultdict, deque
from contextlib import contextmanager
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import secrets
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit


BASE = '/learn'
DEVICE_SECONDS = 90 * 86400


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Devices:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS pairing (
                    code_hash TEXT PRIMARY KEY, expires REAL NOT NULL, consumed INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS devices (
                    token_hash TEXT PRIMARY KEY, created REAL NOT NULL, expires REAL NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0);
            ''')
        self.path.chmod(0o600)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def new_pairing(self):
        code = ''.join(secrets.choice('0123456789') for _ in range(8))
        expiry = time.time() + 1800
        with self.connect() as db:
            db.execute('DELETE FROM pairing')
            db.execute('INSERT INTO pairing(code_hash,expires) VALUES(?,?)', (digest(code), expiry))
        return {'code': code, 'expires_at': expiry}

    def pair(self, code):
        if not isinstance(code, str) or not re.fullmatch(r'\d{8}', code):
            raise ValueError('请输入 8 位配对码。')
        token = secrets.token_urlsafe(32)
        with self.connect() as db:
            changed = db.execute('UPDATE pairing SET consumed=1 WHERE code_hash=? AND expires>? AND consumed=0',
                                 (digest(code), time.time()))
            if changed.rowcount != 1:
                raise ValueError('配对码无效、已使用或已过期。')
            db.execute('INSERT INTO devices VALUES(?,?,?,0)',
                       (digest(token), time.time(), time.time() + DEVICE_SECONDS))
        return token

    def valid(self, token):
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
            return False
        with self.connect() as db:
            return bool(db.execute('SELECT 1 FROM devices WHERE token_hash=? AND expires>? AND revoked=0',
                                   (digest(token), time.time())).fetchone())

    def revoke_all(self):
        with self.connect() as db:
            db.execute('UPDATE devices SET revoked=1')
            db.execute('DELETE FROM pairing')


class Intake(HTTPServer):
    # ponytail: one small serial intake; nginx buffers requests, learning runs in the existing worker.
    def __init__(self, address, devices, queue_class, queue_path, origin):
        super().__init__(address, Handler)
        self.devices, self.queue_class, self.queue_path = devices, queue_class, queue_path
        self.origin = origin.rstrip('/')
        self.limits = defaultdict(deque)

    def limited(self, key, count, seconds):
        if len(self.limits) > 4096:
            self.limits.clear()
        history, stamp = self.limits[key], time.monotonic()
        while history and history[0] <= stamp - seconds:
            history.popleft()
        if len(history) >= count:
            return True
        history.append(stamp)
        return False


class Handler(BaseHTTPRequestHandler):
    server_version = 'LearningInbox'

    def log_message(self, *_):
        pass  # No links, pairing codes, authorization headers or request bodies in access logs.

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def respond(self, status, value, mime='application/json; charset=utf-8'):
        if status >= 400 and isinstance(value, dict) and 'error' in value:
            value = {**value, 'message': '未提交成功：' + value['error']}
        body = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def dispatch(self):
        target = urlsplit(self.path)
        if target.path == BASE + '/api/status' and self.command == 'GET':
            self.path = target.path
        if self.path not in {BASE + '/', BASE + '/app.js', BASE + '/style.css',
                             BASE + '/api/pair', BASE + '/api/submissions', BASE + '/api/status',
                             BASE + '/api/health'}:
            return self.respond(404, {'error': '没有这个入口。'})
        if self.command == 'GET' and self.path in {BASE + '/', BASE + '/app.js', BASE + '/style.css'}:
            file, mime = {
                BASE + '/': ('index.html', 'text/html; charset=utf-8'),
                BASE + '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                BASE + '/style.css': ('style.css', 'text/css; charset=utf-8'),
            }[self.path]
            return self.respond(200, Path(__file__).with_name(file).read_bytes(), mime)
        if self.command == 'GET' and self.path == BASE + '/api/health':
            return self.respond(200, {'status': 'alive'})
        origin = self.headers.get('Origin')
        if origin and origin != self.server.origin:
            return self.respond(403, {'error': '请从手机收件箱或已配置的快捷指令提交。'})
        token = self.headers.get('Authorization', '').removeprefix('Bearer ')
        pairing = self.path == BASE + '/api/pair' and self.command == 'POST'
        if pairing:
            peer = self.headers.get('X-Real-IP', self.client_address[0])
            if self.server.limited('pair-global', 30, 600) or self.server.limited('pair:' + peer, 6, 600):
                return self.respond(429, {'error': '配对尝试过多，请稍后重试。'})
        elif not self.server.devices.valid(token):
            return self.respond(401, {'error': '请先配对；设备授权可能已经过期或被撤销。'})
        if self.command == 'GET' and self.path == BASE + '/api/status':
            if self.server.limited('status:' + digest(token), 60, 60):
                return self.respond(429, {'error': '刷新过于频繁。'})
            queue = self.server.queue_class(self.server.queue_path)
            try:
                try:
                    params = parse_qs(target.query, max_num_fields=4)
                    result = queue.status(view=params.get('view', ['recent'])[0], offset=int(params.get('offset', ['0'])[0]))
                except ValueError:
                    return self.respond(400, {'error': '查看范围无效。'})
                return self.respond(200, result)
            finally:
                queue.db.close()
        if self.command != 'POST' or self.path not in {BASE + '/api/pair', BASE + '/api/submissions'}:
            return self.respond(405, {'error': '请求方式不支持。'})
        if not pairing and self.server.limited('submit:' + digest(token), 10, 60):
            return self.respond(429, {'error': '每分钟最多提交 10 次，请稍后重试。'})
        if self.headers.get('Content-Type', '').split(';')[0].strip() != 'application/json':
            return self.respond(415, {'error': '请使用 JSON 请求体。'})
        if self.headers.get('Transfer-Encoding'):
            return self.respond(400, {'error': '请求格式不支持。'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            return self.respond(400, {'error': '请求长度无效。'})
        if not 0 < length <= 32768:
            return self.respond(413, {'error': '请求体为空或过大。'})
        raw = self.rfile.read(length)
        if len(raw) != length:
            return self.respond(400, {'error': '请求体不完整。'})
        try:
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError('请求体必须是对象。')
            if pairing:
                token = self.server.devices.pair(payload.get('code'))
                return self.respond(200, {'token': token, 'expires_in_days': 90})
            text = payload.get('share_text')
            if not isinstance(text, str) or not 1 <= len(text) <= 8000:
                raise ValueError('请提供一条抖音作品链接或分享文案。')
            queue = self.server.queue_class(self.server.queue_path)
            try:
                result = queue.submit(text)
            finally:
                queue.db.close()
            # Acknowledge only after Inbox.submit has committed the durable queue.
            progress = result['item']['progress']
            if progress.get('knowledge_done'):
                message = '这条作品已学完，可在收件箱查看。'
            elif progress.get('state') == 'submission_failed':
                message = '这条链接已有失败记录，请到收件箱查看原因。'
            else:
                message = '已收到，电脑后台会继续处理。' if result['learning_service_ready'] else '已收到并保存，等待电脑后台上线。'
            return self.respond(200, {**result, 'message': message})
        except (ValueError, UnicodeError):
            return self.respond(400, {'error': '请检查配对码，或提交且只提交一条有效的抖音作品链接。'})

    def do_GET(self):
        self.safe_dispatch()

    def do_POST(self):
        self.safe_dispatch()

    def safe_dispatch(self):
        try:
            self.dispatch()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception:
            self.respond(503, {'error': '收件服务暂时不可用，尚未确认收到，请稍后重试。'})


def load_queue(path):
    spec = importlib.util.spec_from_file_location('atlas_cloud_queue', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Inbox


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['serve', 'pair', 'revoke-all'])
    parser.add_argument('--auth-db', required=True, type=Path)
    parser.add_argument('--queue-script', type=Path)
    parser.add_argument('--queue-db', type=Path)
    parser.add_argument('--origin', default='https://203.0.113.10')
    parser.add_argument('--port', type=int, default=8794)
    args = parser.parse_args()
    devices = Devices(args.auth_db)
    if args.command == 'pair':
        print(json.dumps(devices.new_pairing()))
    elif args.command == 'revoke-all':
        devices.revoke_all()
        print('{"revoked": true}')
    else:
        if not args.queue_script or not args.queue_db:
            parser.error('serve requires --queue-script and --queue-db')
        if not args.queue_db.is_file():
            parser.error('existing queue database is missing; refusing to create an empty replacement')
        Intake(('127.0.0.1', args.port), devices, load_queue(args.queue_script), args.queue_db, args.origin).serve_forever()


if __name__ == '__main__':
    main()
