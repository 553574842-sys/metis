"""Private, durable OpenClaw inbox. Only SSH carries the desktop exchange."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from uuid import uuid4


LINK = re.compile(r'https://(?:v\.douyin\.com/[A-Za-z0-9_-]+/?|(?:www\.)?douyin\.com/(?:video|note)/\d{10,25})(?=[/?\s\]）。，,;；!！)#]|$)')
UUID = re.compile(r'^[a-f0-9-]{32,36}$')
PROFILE = re.compile(r'https://www\.douyin\.com/user/[A-Za-z0-9_-]{8,200}')
PAGE_SIZE = 10
WORK_STATUS = """CASE
    WHEN request_kind='creator' AND json_extract(snapshot,'$.state')='tracking_registered' THEN 'registered'
    WHEN json_extract(snapshot,'$.knowledge_done')=1 THEN 'learned'
    WHEN json_extract(snapshot,'$.state') IN ('submission_failed','failed_retryable')
      OR nullif(json_extract(snapshot,'$.error_code'),'') IS NOT NULL
      OR nullif(json_extract(snapshot,'$.error'),'') IS NOT NULL THEN 'attention'
    ELSE 'pending' END"""
FOLDER_STATES = {'ready': '读取正常', 'paused': '同步暂停', 'waiting_retry': '读取失败，等待重试',
                 'waiting_folder': '等待创建收藏夹', 'disabled': '同步未开启',
                 'stale': '长时间未收到检查回执', 'unknown': '尚无检查回执'}
FOLDER_ERRORS = {'PLATFORM_LOGIN_REQUIRED': '抖音登录已失效，需要重新登录。',
                 'PLATFORM_VERIFICATION_REQUIRED': '抖音要求完成安全验证。',
                 'PLATFORM_ACCESS_RESTRICTED': '抖音限制了收藏夹读取。',
                 'PLATFORM_RATE_LIMITED': '抖音暂时限制访问频率。',
                 'COLLECTION_SCHEMA_CHANGED': '抖音返回的收藏夹数据格式异常。',
                 'COLLECTION_READ_INCOMPLETE': '本轮未能读完整个收藏夹。',
                 'COLLECTION_BROWSER_FAILED': '读取收藏夹时浏览器连接异常。',
                 'COLLECTION_ACCOUNT_CHANGED': '当前抖音账号与已配置账号不符。',
                 'COLLECTION_IDENTITY_CHANGED': '收藏夹身份与已配置收藏夹不符。'}


def folder_status(value, name):
    if not isinstance(value, dict):
        value = {}
    state = value.get('state')
    state = state if isinstance(state, str) and state in FOLDER_STATES else 'unknown'
    checked = value.get('last_attempt_at')
    try:
        # A normal check repeats after ~2 minutes, retries can wait 30 minutes.
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(value.get('seen_at') or '')).total_seconds()
        if age > (600 if state == 'ready' else 2700) and state not in {'paused', 'disabled'}:
            state = 'stale'
    except (ValueError, TypeError):
        pass
    code = value.get('error_code')
    code = code if isinstance(code, str) and re.fullmatch(r'[A-Z_]{3,80}', code) else None
    return {'name': name, 'state': state, 'label': FOLDER_STATES[state], 'error_code': code,
            'error': FOLDER_ERRORS.get(code, '需要检查收藏夹读取。') if code else None,
            'last_check_at': checked if isinstance(checked, str) else None,
            'next_retry_at': value.get('next_retry_at') if isinstance(value.get('next_retry_at'), str) and state != 'stale' else None}


def source_url(text):
    if not isinstance(text, str) or not 1 <= len(text) <= 8000:
        raise ValueError('请提供一条抖音作品链接。')
    links = list(dict.fromkeys(m.group(0) for m in LINK.finditer(text)))
    if len(links) != 1:
        raise ValueError('每次只接收一条抖音视频或图文链接；不自动采集整个账号。')
    return links[0]


class Inbox:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(path, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS inbox (
                id TEXT PRIMARY KEY, source_url TEXT NOT NULL UNIQUE,
                work_id TEXT, snapshot TEXT NOT NULL DEFAULT '{}',
                finished INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
                next_attempt_at REAL NOT NULL DEFAULT 0,
                last_delivery_id TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL, updated_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS metadata (name TEXT PRIMARY KEY, value TEXT NOT NULL);
        ''')
        # Additive migration: existing work requests and their IDs stay unchanged.
        columns = {row[1] for row in self.db.execute('PRAGMA table_info(inbox)')}
        with self.db:
            if 'request_kind' not in columns:
                self.db.execute("ALTER TABLE inbox ADD COLUMN request_kind TEXT NOT NULL DEFAULT 'work'")
            if 'creator_id' not in columns:
                self.db.execute('ALTER TABLE inbox ADD COLUMN creator_id TEXT')
        if os.name != 'nt':
            path.chmod(0o600)

    @staticmethod
    def record(row):
        return {**{key: row[key] for key in ('id', 'source_url', 'work_id', 'created_at', 'updated_at')},
                **({'request_kind': 'creator', 'creator_id': row['creator_id']} if row['request_kind'] == 'creator' else {}),
                'status': row['visible_status'] if 'visible_status' in row.keys() else None,
                'retry_at': row['next_attempt_at'] or None,
                'progress': json.loads(row['snapshot'])}

    def worker(self):
        values = dict(self.db.execute('SELECT name,value FROM metadata'))
        seen = float(values.get('seen_at', '0'))
        return {'desktop_online': time.time() - seen < 90,
                'learning_service_ready': values.get('service_ready') == 'true' and time.time() - seen < 90}

    def submit(self, text):
        url = source_url(text)
        stamp = time.time()
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO inbox(id,source_url,created_at,updated_at) VALUES(?,?,?,?)',
                            (uuid4().hex, url, stamp, stamp))
        row = self.db.execute('SELECT * FROM inbox WHERE source_url=?', (url,)).fetchone()
        return {'accepted': True, 'item': self.record(row), **self.worker()}

    def submit_creator(self, url, name=''):
        if (not isinstance(url, str) or not PROFILE.fullmatch(url) or not isinstance(name, str)
                or len(name) > 80 or any(ord(c) < 32 for c in name)):
            raise ValueError('整号学习账号无效。')
        stamp = time.time()
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO inbox(id,source_url,snapshot,created_at,updated_at,request_kind) VALUES(?,?,?,?,?,?)',
                            (uuid4().hex, url, json.dumps({'creator_name': name}, ensure_ascii=False), stamp, stamp, 'creator'))
        row = self.db.execute('SELECT * FROM inbox WHERE source_url=?', (url,)).fetchone()
        if row['request_kind'] != 'creator':
            raise ValueError('整号学习记录类型不匹配。')
        return {'accepted': True, 'item': self.record(row), **self.worker()}

    def status(self, identity=None, *, view='recent', offset=0):
        query = 'SELECT *, ' + WORK_STATUS + ' AS visible_status FROM inbox'
        counts = dict(self.db.execute('SELECT ' + WORK_STATUS + ' AS state,count(*) FROM inbox GROUP BY state'))
        if view not in {'recent', 'pending', 'learned', 'attention'} or type(offset) is not int or not 0 <= offset <= 100000:
            raise ValueError('查看范围无效。')
        if identity:
            if not re.fullmatch(r'[a-f0-9]{8,32}', identity):
                raise ValueError('学习编号无效。')
            rows = self.db.execute(query + ' WHERE id LIKE ? ORDER BY created_at DESC', (identity + '%',)).fetchall()
            if len(rows) != 1:
                raise ValueError('未找到唯一的学习记录，请使用完整编号。')
        else:
            rows = self.db.execute('SELECT * FROM (' + query + ') WHERE ?=\'recent\' OR visible_status=? '
                                   'ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?',
                                   (view, view, PAGE_SIZE, offset)).fetchall()
        values = dict(self.db.execute("SELECT name,value FROM metadata WHERE name IN ('collection_sync','creator_collection_sync')"))
        folders = []
        for key, name in [('collection_sync', '待学习'), ('creator_collection_sync', '整号学习')]:
            try:
                value = json.loads(values.get(key, '{}'))
            except (ValueError, TypeError):
                value = {}
            folders.append(folder_status(value, name))
        return {'items': [self.record(row) for row in rows], 'collections': folders, 'counts': counts,
                'offset': offset, 'page_size': PAGE_SIZE, 'total': sum(counts.values()) if view == 'recent' else counts.get(view, 0),
                **self.worker()}

    def exchange(self, payload):
        # ponytail: one paired desktop; add leased claims only for multiple computers.
        if not isinstance(payload, dict):
            raise ValueError('交换请求无效。')
        worker = payload.get('worker_id', '')
        updates = payload.get('updates', [])
        if not isinstance(worker, str) or not UUID.fullmatch(worker) or not isinstance(updates, list) or len(updates) > 100:
            raise ValueError('交换请求无效。')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            owner = self.db.execute("SELECT value FROM metadata WHERE name='worker_id'").fetchone()
            if owner and owner[0] != worker:
                raise ValueError('该收件箱已连接另一台电脑，未更改连接。')
            stamp = time.time()
            for update in updates:
                if not isinstance(update, dict):
                    raise ValueError('学习进度无效。')
                identity, work, progress = update.get('id', ''), update.get('work_id'), update.get('progress')
                creator = update.get('creator_id')
                delivery = update.get('delivery_id', '')
                if (not isinstance(identity, str) or not re.fullmatch(r'[a-f0-9]{32}', identity)
                        or not isinstance(delivery, str) or not re.fullmatch(r'[a-f0-9]{32}', delivery)
                        or (work is not None and (not isinstance(work, str) or not UUID.fullmatch(work)))
                        or (creator is not None and (not isinstance(creator, str) or not UUID.fullmatch(creator)))
                        or not isinstance(progress, dict) or len(json.dumps(progress, ensure_ascii=False)) > 48000):
                    raise ValueError('学习进度无效。')
                row = self.db.execute('SELECT work_id,creator_id,request_kind,attempts,last_delivery_id FROM inbox WHERE id=?', (identity,)).fetchone()
                if (not row or (row['work_id'] and row['work_id'] != work)
                        or (row['creator_id'] and row['creator_id'] != creator)
                        or (row['request_kind'] == 'work' and creator is not None)
                        or (row['request_kind'] == 'creator' and work is not None)):
                    raise ValueError('学习记录身份不匹配。')
                if row['last_delivery_id'] == delivery:
                    continue  # A lost SSH acknowledgement cannot spend a second retry.
                finished = (bool(creator and progress.get('state') == 'tracking_registered') if row['request_kind'] == 'creator'
                            else bool(progress.get('knowledge_done') and progress.get('brain_state') in {'completed', 'not_started', 'canceled'}))
                attempts, next_attempt = row['attempts'], 0
                if progress.get('state') == 'submission_failed':
                    attempts += 1
                    retryable = progress.get('retryable') is True and attempts <= 3
                    delay = progress.get('retry_after_seconds', 0)
                    delay = delay if type(delay) is int and 0 <= delay <= 86400 else 0
                    next_attempt = stamp + max(delay, (600, 1800, 3600)[min(attempts - 1, 2)]) if retryable else 0
                    finished = not retryable
                self.db.execute('UPDATE inbox SET work_id=?,creator_id=?,snapshot=?,finished=?,attempts=?,next_attempt_at=?,last_delivery_id=?,updated_at=? WHERE id=?',
                                (work, creator, json.dumps(progress, ensure_ascii=False), int(finished), attempts, next_attempt, delivery, stamp, identity))
            for key, value in {'worker_id': worker, 'seen_at': str(stamp),
                               'service_ready': json.dumps(payload.get('service_ready') is True),
                               'accept_creator_requests': json.dumps(payload.get('accept_creator_requests') is True)}.items():
                self.db.execute('INSERT INTO metadata(name,value) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value', (key, value))
        # An older desktop cannot accidentally treat a profile as a work URL.
        creator_capable = int(payload.get('accept_creator_requests') is True)
        pending = self.db.execute("SELECT * FROM inbox WHERE work_id IS NULL AND creator_id IS NULL AND finished=0 AND next_attempt_at<=? AND (request_kind='work' OR ?=1) ORDER BY created_at LIMIT 3", (time.time(), creator_capable)).fetchall()
        active = self.db.execute('SELECT * FROM inbox WHERE work_id IS NOT NULL AND finished=0 ORDER BY updated_at LIMIT 97').fetchall()
        return {'items': [self.record(row) for row in pending + active], **self.worker()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['submit', 'status', 'rpc'])
    parser.add_argument('value', nargs='?')
    parser.add_argument('--database', type=Path, default=Path(__file__).resolve().parents[3] / '.creator-atlas' / 'inbox.db')
    args = parser.parse_args()
    inbox = Inbox(args.database)
    if args.command == 'submit':
        result = inbox.submit(args.value or '')
    elif args.command == 'status':
        result = inbox.status(args.value)
    else:
        raw = sys.stdin.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError('交换请求过大。')
        result = inbox.exchange(json.loads(raw))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, sqlite3.Error, OSError) as exc:
        print(json.dumps({'error': str(exc) if isinstance(exc, ValueError) else type(exc).__name__}, ensure_ascii=False))
        sys.exit(1)
