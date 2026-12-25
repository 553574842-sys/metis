"""Read the pinned learning folder and durably enqueue its unseen works."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time


PAUSE_CODES = {
    'PLATFORM_LOGIN_REQUIRED', 'PLATFORM_VERIFICATION_REQUIRED', 'PLATFORM_ACCESS_RESTRICTED',
    'COLLECTION_ACCOUNT_CHANGED', 'COLLECTION_IDENTITY_CHANGED', 'COLLECTION_NAME_AMBIGUOUS',
    'COLLECTION_SCHEMA_CHANGED', 'COLLECTION_CURSOR_INVALID', 'COLLECTION_CURSOR_STALLED',
    'COLLECTION_PAGE_LIMIT', 'COLLECTION_SNAPSHOT_INVALID',
    'COLLECTION_AUTHOR_INVALID',
}
READ_RETRY_CODES = {'COLLECTION_BROWSER_FAILED', 'COLLECTION_READ_INCOMPLETE'}


class CollectionError(Exception):
    def __init__(self, code, diagnostic=None):
        super().__init__(code)
        self.diagnostic = diagnostic or {}


def safe_diagnostic(value):
    result = {}
    if not isinstance(value, dict):
        return result
    for key in ['error_type', 'operation', 'network_error']:
        item = value.get(key)
        allowed = (key == 'error_type' and item in ['TimeoutError', 'TargetClosedError', 'Error', 'SyntaxError', 'OtherError', 'ProcessTimeout']
                   or key == 'operation' and isinstance(item, str) and re.fullmatch(r'(?:page|locator|browserType|browser|browserContext)\.[A-Za-z]{1,40}', item)
                   or key == 'network_error' and isinstance(item, str) and re.fullmatch(r'net::ERR_[A-Z_]{1,70}', item))
        if allowed:
            result[key] = item
    for key in ['timeout_ms', 'elapsed_ms', 'stderr_length']:
        if type(value.get(key)) is int and 0 <= value[key] <= 10_000_000:
            result[key] = value[key]
    return result


def load_queue(path):
    spec = importlib.util.spec_from_file_location('atlas_cloud_queue', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Inbox


def validate_snapshot(config, snapshot):
    if (not isinstance(snapshot, dict) or snapshot.get('state') != 'folder_read'
            or snapshot.get('has_more') is not False or snapshot.get('coverage') != 'observed_folder_end'
            or snapshot.get('account', {}).get('verified') is not True
            or snapshot['account'].get('identity_hash') != config['account_hash']
            or snapshot.get('folder', {}).get('id') != config['folder_id']
            or snapshot['folder'].get('name') != config['folder_name']):
        raise CollectionError('COLLECTION_SNAPSHOT_INVALID')
    items = snapshot.get('items')
    if not isinstance(items, list) or len(items) > 1000:
        raise CollectionError('COLLECTION_SNAPSHOT_INVALID')
    result = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get('id'), str) or not re.fullmatch(r'\d{10,25}', item['id']):
            raise CollectionError('COLLECTION_SNAPSHOT_INVALID')
        if item.get('source_url') not in {'https://www.douyin.com/video/' + item['id'], 'https://www.douyin.com/note/' + item['id']}:
            raise CollectionError('COLLECTION_SNAPSHOT_INVALID')
        normalized = {'id': item['id'], 'source_url': item['source_url']}
        if config.get('queue_kind', 'work') == 'creator':
            ref, name = item.get('creator_ref'), item.get('creator_name', '')
            if (not isinstance(ref, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,200}', ref)
                    or not isinstance(name, str) or len(name) > 80 or any(ord(c) < 32 for c in name)):
                raise CollectionError('COLLECTION_AUTHOR_INVALID')
            normalized.update(creator_ref=ref, creator_name=name, profile_url='https://www.douyin.com/user/' + ref)
        result[item['id']] = normalized
    return list(result.values())


def store(path):
    db = sqlite3.connect(path, timeout=15)
    db.executescript('''
        CREATE TABLE IF NOT EXISTS seen (
            id TEXT PRIMARY KEY, source_url TEXT NOT NULL,
            state TEXT NOT NULL, submission_id TEXT, updated REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS control (name TEXT PRIMARY KEY, value TEXT NOT NULL);
    ''')
    Path(path).chmod(0o600)
    return db


def enqueue_snapshot(config, snapshot, inbox_class):
    items = validate_snapshot(config, snapshot)  # Validate every item before any enqueue.
    db = store(config['state_db'])
    inbox = inbox_class(config['queue_db'])
    ignored = set(config.get('ignored_ids', []))
    accepted = []
    try:
        for item in items:
            creator_mode = config.get('queue_kind', 'work') == 'creator'
            identity = item['creator_ref'] if creator_mode else item['id']
            target_url = item['profile_url'] if creator_mode else item['source_url']
            old = db.execute('SELECT state FROM seen WHERE id=?', (identity,)).fetchone()
            if old and old[0] == 'queued':
                continue
            if item['id'] in ignored:
                with db:
                    db.execute('INSERT INTO seen VALUES(?,?,?,NULL,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state,updated=excluded.updated',
                               (identity, target_url, 'ignored', time.time()))
                continue
            if len(accepted) >= 10:
                break  # Remaining unseen items are retried on the next check, never marked as queued.
            result = inbox.submit_creator(target_url, item['creator_name']) if creator_mode else inbox.submit(target_url)
            submission = result.get('item', {}).get('id')
            if result.get('accepted') is not True or not isinstance(submission, str) or not re.fullmatch(r'[a-f0-9]{32}', submission):
                raise CollectionError('COLLECTION_QUEUE_NOT_ACKNOWLEDGED')
            with db:
                db.execute('INSERT INTO seen VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state,submission_id=excluded.submission_id,updated=excluded.updated',
                           (identity, target_url, 'queued', submission, time.time()))
            accepted.append({'video_id': item['id'], 'submission_id': submission,
                             **({'creator_ref': item['creator_ref']} if creator_mode else {})})
        total = db.execute("SELECT count(*) FROM seen WHERE state='queued'").fetchone()[0]
        return {'observed': len(items), 'queued_new': len(accepted), 'queued_total': total, 'accepted': accepted}
    finally:
        inbox.db.close()
        db.close()


def browser_request(config, action):
    payload = {'action': action, 'name': config['folder_name'], 'session': config['session_file'],
               'expected_account': config['account_hash'], 'expected_folder': config.get('folder_id'),
               'include_author': config.get('queue_kind', 'work') == 'creator'}
    environment = {**os.environ, 'ATLAS_PLAYWRIGHT_MODULE': config['playwright_module'],
                   'ATLAS_COLLECTION_BROWSER': config['browser_executable'], 'ATLAS_COLLECTION_SAVE_SESSION': '1'}
    try:
        result = subprocess.run([config['node'], config['collector']], input=json.dumps(payload),
                                capture_output=True, text=True, encoding='utf-8', timeout=85, env=environment)
    except subprocess.TimeoutExpired:
        raise CollectionError('COLLECTION_BROWSER_FAILED', {'error_type': 'ProcessTimeout', 'timeout_ms': 85_000}) from None
    diagnostic = {'process_returncode': result.returncode, 'stderr_length': len(result.stderr)}
    if len(result.stdout) > 2_000_000:
        raise CollectionError('COLLECTION_RESPONSE_INVALID')
    try:
        value = json.loads(result.stdout)
    except ValueError:
        raise CollectionError('COLLECTION_BROWSER_FAILED', diagnostic) from None
    if not isinstance(value, dict):
        raise CollectionError('COLLECTION_RESPONSE_INVALID', diagnostic)
    if value.get('ok') is not True:
        code = value.get('code', 'COLLECTION_BROWSER_FAILED')
        diagnostic.update(safe_diagnostic(value.get('diagnostic')))
        raise CollectionError(code if isinstance(code, str) and re.fullmatch(r'[A-Z_]{3,80}', code) else 'COLLECTION_BROWSER_FAILED', diagnostic)
    return value.get('result')


def scan(config):
    snapshot = browser_request(config, 'scan')
    if isinstance(snapshot, dict) and snapshot.get('state') == 'folder_read_not_verified':
        account = snapshot.get('account', {})
        if account.get('verified') is True and account.get('identity_hash') != config['account_hash']:
            raise CollectionError('COLLECTION_ACCOUNT_CHANGED')
        # The normal browser reached its time budget without a complete folder.
        # Keep the full snapshot guard; this observation is never enqueued.
        raise CollectionError('COLLECTION_READ_INCOMPLETE', {
            'read_state': 'folder_read_not_verified', 'account_verified': account.get('verified') is True,
            'folder_click_attempts': snapshot.get('folder_click_attempts', 0)})
    validate_snapshot(config, snapshot)
    return snapshot


def discover_folder(config, path):
    snapshot = browser_request(config, 'probe')
    if (not isinstance(snapshot, dict) or snapshot.get('account', {}).get('verified') is not True
            or snapshot['account'].get('identity_hash') != config['account_hash']):
        raise CollectionError('COLLECTION_ACCOUNT_CHANGED')
    if snapshot.get('state') == 'folder_missing':
        return False
    folder = snapshot.get('folder', {})
    if (snapshot.get('state') != 'folder_found' or folder.get('name') != config['folder_name']
            or not isinstance(folder.get('id'), str) or not re.fullmatch(r'\d{1,25}', folder['id'])):
        raise CollectionError('COLLECTION_SNAPSHOT_INVALID')
    config['folder_id'] = folder['id']
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.chmod(0o600)
    temporary.replace(path)  # Pin the first exact-name match only after confirming the signed-in account.
    return True


def publish(config, status):
    status['seen_at'] = datetime.now(timezone.utc).isoformat()
    status['folder_name'] = config['folder_name']
    # The original queue remains the single shared submission store.
    with sqlite3.connect(config['queue_db'], timeout=15) as db:
        db.execute('INSERT INTO metadata(name,value) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value',
                   ('creator_collection_sync' if config.get('queue_kind') == 'creator' else 'collection_sync',
                    json.dumps(status, ensure_ascii=False)))
    path = Path(config['status_file'])
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.chmod(0o600)
    temporary.replace(path)
    print(json.dumps(status, ensure_ascii=False))


def run(config, config_path=None):
    if config.get('enabled') is not True:
        publish(config, {'state': 'disabled', 'queued_new': 0})
        return
    db = store(config['state_db'])
    try:
        control = dict(db.execute('SELECT name,value FROM control'))
        revision = str(config.get('revision', 1))
        if control.get('revision') != revision:
            with db:
                db.execute('DELETE FROM control')
                db.execute('INSERT INTO control VALUES(?,?)', ('revision', revision))
            control = {'revision': revision}
        paused = control.get('paused')
        auto_retry = paused in READ_RETRY_CODES or paused == 'PLATFORM_LOGIN_REQUIRED'
        retry_due = auto_retry and time.time() >= float(control.get('next_attempt', '0'))
        if paused and not retry_due:
            publish(config, {'state': 'paused', 'error_code': paused, 'queued_new': 0,
                             'last_attempt_at': control.get('last_attempt_at'),
                             'next_retry_at': datetime.fromtimestamp(float(control['next_attempt']), timezone.utc).isoformat()
                             if auto_retry and control.get('next_attempt') else None})
            return
        if time.time() < float(control.get('next_attempt', '0')):
            return
        attempt_at = datetime.now(timezone.utc).isoformat()
        with db:
            db.execute('INSERT INTO control VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value',
                       ('last_attempt_at', attempt_at))
        try:
            if config.get('queue_kind', 'work') not in {'work', 'creator'}:
                raise CollectionError('COLLECTION_SNAPSHOT_INVALID')
            if not config.get('folder_id'):
                if config.get('queue_kind') != 'creator' or config_path is None:
                    raise CollectionError('COLLECTION_SNAPSHOT_INVALID')
                if not discover_folder(config, config_path):
                    publish(config, {'state': 'waiting_folder', 'queued_new': 0})
                    return
            result = enqueue_snapshot(config, scan(config), load_queue(config['queue_script']))
            with db:
                db.execute("DELETE FROM control WHERE name IN ('paused','failures','next_attempt')")
            publish(config, {'state': 'ready', **result, 'last_attempt_at': attempt_at})
        except Exception as error:
            code = str(error) if isinstance(error, CollectionError) else 'COLLECTION_RUNTIME_FAILED'
            failures = int(control.get('failures', '0')) + 1
            pause = code in PAUSE_CODES or (failures >= 3 and code not in READ_RETRY_CODES)
            next_attempt = time.time() + min(1800, failures * 600)
            with db:
                if not pause:
                    db.execute("DELETE FROM control WHERE name='paused'")
                for key, value in {'failures': str(failures), 'next_attempt': str(next_attempt),
                                   **({'paused': code} if pause else {})}.items():
                    db.execute('INSERT INTO control VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value', (key, value))
            publish(config, {'state': 'paused' if pause else 'waiting_retry', 'error_code': code,
                             'queued_new': None, 'failures': failures, 'last_attempt_at': attempt_at,
                             **({'diagnostic': error.diagnostic} if isinstance(error, CollectionError) and error.diagnostic else {}),
                             'next_retry_at': datetime.fromtimestamp(next_attempt, timezone.utc).isoformat()})
    finally:
        db.close()


def main():
    import fcntl
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--verify', action='store_true', help='Read and validate only; never enqueue.')
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding='utf-8-sig'))
    if not Path(config['queue_db']).is_file():
        raise SystemExit('Existing queue missing; nothing was replaced')
    if args.verify:
        if not config.get('folder_id'):
            snapshot = browser_request(config, 'probe')
            print(json.dumps({'state': snapshot.get('state'), 'folder': snapshot.get('folder'),
                              'account_verified': snapshot.get('account', {}).get('identity_hash') == config['account_hash'],
                              'queue_submitted': False}))
            return
        snapshot = scan(config)
        print(json.dumps({'state': 'verified', 'folder_id': snapshot['folder']['id'],
                          'video_ids': [item['id'] for item in snapshot['items']], 'queue_submitted': False}))
        return
    with open(str(args.config) + '.lock', 'w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        run(config, args.config)


if __name__ == '__main__':
    main()
