"""Metis cloud account service (registration + login).

Run locally for development:
    python -m uvicorn server:app --app-dir account_server --host 127.0.0.1 --port 8100
Deploy behind HTTPS for production and point desktop clients at it with
ACCOUNT_SERVER_URL in .env.
"""
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

DB_PATH = Path(os.environ.get('ACCOUNT_DB_PATH', Path(__file__).resolve().parent / 'accounts.db'))
SESSION_DAYS = int(os.environ.get('ACCOUNT_SESSION_DAYS', '30'))
EMAIL_RE = re.compile(r'^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$')


def _connect():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def _init():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _connect() as db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id),
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
        ''')


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    value = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return salt.hex() + ':' + value.hex()


def _password_matches(password: str, encoded: str) -> bool:
    try:
        salt, expected = encoded.split(':')
        value = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(value.hex(), expected)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _public(row) -> dict:
    return {'id': row['id'], 'email': row['email'], 'name': row['name']}


def _create_session(db, user_id: str) -> str:
    token = secrets.token_urlsafe(40)
    created = _now()
    db.execute('INSERT INTO sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)',
               (_digest(token), user_id, _iso(created + timedelta(days=SESSION_DAYS)), _iso(created)))
    return token


def _bearer(request: Request) -> str:
    header = request.headers.get('authorization', '')
    if not header.startswith('Bearer '):
        raise HTTPException(401, '请先登录')
    return header[7:].strip()


def _session_user(db, request: Request):
    token = _bearer(request)
    row = db.execute('''SELECT users.*, sessions.expires_at AS session_expires_at
                        FROM sessions JOIN users ON users.id = sessions.user_id
                        WHERE sessions.token_hash = ?''', (_digest(token),)).fetchone()
    if not row:
        raise HTTPException(401, '登录已失效，请重新登录')
    if datetime.fromisoformat(row['session_expires_at']) <= _now():
        db.execute('DELETE FROM sessions WHERE token_hash = ?', (_digest(token),))
        db.commit()
        raise HTTPException(401, '登录已过期，请重新登录')
    return row


attempts: dict[str, deque] = defaultdict(deque)
lock = threading.Lock()


def _limit_login(request: Request):
    address = request.client.host if request.client else 'unknown'
    with lock:
        queue = attempts[address]
        cutoff = _now() - timedelta(minutes=5)
        while queue and queue[0] < cutoff:
            queue.popleft()
        if len(queue) >= 10:
            raise HTTPException(429, '尝试次数过多，请 5 分钟后重试')
        queue.append(_now())


@asynccontextmanager
async def lifespan(app):
    _init()
    yield


app = FastAPI(title='Metis Account Service', version='1.0.0', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(HTTPException)
async def http_error(request: Request, error: HTTPException):
    return JSONResponse({'error': {'code': f'ACCOUNT_HTTP_{error.status_code}', 'message': error.detail}}, status_code=error.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    return JSONResponse({'error': {'code': 'INVALID_INPUT', 'message': '输入格式不正确，请检查后重试。'}}, status_code=422)


@app.middleware('http')
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.get('/health')
def health():
    return {'status': 'ok'}


class RegisterInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(default='', max_length=60)


class LoginInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


@app.post('/api/v1/auth/register')
def register(payload: RegisterInput, request: Request):
    email = payload.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(422, '请输入有效的邮箱地址')
    name = payload.name.strip() or email.split('@')[0]
    if len(payload.password) < 8:
        raise HTTPException(422, '密码至少需要 8 位')
    now = _iso(_now())
    with _connect() as db:
        if db.execute('SELECT 1 FROM users WHERE email = ?', (email,)).fetchone():
            raise HTTPException(409, '该邮箱已注册，请直接登录')
        user_id = secrets.token_hex(12)
        try:
            db.execute('INSERT INTO users (id, email, name, password_hash, created_at) VALUES (?, ?, ?, ?, ?)',
                       (user_id, email, name[:60], _hash_password(payload.password), now))
        except sqlite3.IntegrityError:
            raise HTTPException(409, '该邮箱已注册，请直接登录') from None
        token = _create_session(db, user_id)
        db.commit()
        row = db.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    return {'token': token, 'user': _public(row)}


@app.post('/api/v1/auth/login')
def login(payload: LoginInput, request: Request):
    _limit_login(request)
    email = payload.email.strip().lower()
    with _connect() as db:
        row = db.execute('SELECT * FROM users WHERE email = ?', (email,)).fetchone()
        if not row or not _password_matches(payload.password, row['password_hash']):
            raise HTTPException(401, '邮箱或密码不正确')
        token = _create_session(db, row['id'])
        db.commit()
    return {'token': token, 'user': _public(row)}


@app.get('/api/v1/auth/me')
def me(request: Request):
    with _connect() as db:
        row = _session_user(db, request)
        return {'user': _public(row)}


@app.post('/api/v1/auth/logout')
def logout(request: Request):
    token = _bearer(request)
    with _connect() as db:
        db.execute('DELETE FROM sessions WHERE token_hash = ?', (_digest(token),))
        db.commit()
    return {'status': 'logged_out'}
