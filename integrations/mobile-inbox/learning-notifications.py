"""Preview or deliver changes in the existing cloud learning receipts."""
import argparse
from contextlib import closing
from hashlib import sha256
from http.client import HTTPSConnection
import json
from pathlib import Path
import re
import runpy
from uuid import uuid4


ROOT = Path('/var/lib/creator-atlas-mobile')
WORKSPACE = Path('/root/.openclaw/workspace')
PHONE_URL = 'https://203.0.113.10/learn/'


def clean(value, length=100):
    return re.sub(r'[<>\x00-\x1f]', ' ', str(value or '')).strip()[:length]


def snapshot(queue_path, queue_script):
    module = runpy.run_path(str(queue_script))
    inbox = module['Inbox'](queue_path)
    with closing(inbox.db) as db:
        status = inbox.status()
        rows = db.execute('SELECT *, ' + module['WORK_STATUS'] + ' AS visible_status FROM inbox '
                          "WHERE request_kind='work' ORDER BY created_at DESC, id DESC")
        works = [inbox.record(row) for row in rows]
    return status, works


def changes(previous, status, works):
    current = {}
    lines = []
    for folder in status['collections']:
        key = 'folder:' + folder['name']
        phase = folder['state']
        current[key] = [phase, folder['error_code']]
        if previous.get(key) == current[key]:
            continue
        if phase in {'paused', 'waiting_retry', 'stale'} or phase == 'ready' and key in previous:
            lines.append(folder['name'] + ' · ' + folder['label'] + ('。' + folder['error'] if folder['error'] else ''))
    for item in works:
        key, phase, progress = item['id'], item['status'], item['progress']
        reason = clean(progress.get('error') or progress.get('error_code'), 140)
        current[key] = [phase, reason if phase == 'attention' else '']
        if previous.get(key) == current[key]:
            continue
        title = clean(progress.get('title')) or '作品 ' + key[:8]
        if phase == 'learned':
            lines.append('已学完 · ' + title + ' · ' + str(progress.get('knowledge_count', 0)) + ' 条知识')
        elif phase == 'attention':
            stage = clean(progress.get('stage')) or '需要处理'
            lines.append('有异常 · ' + title + ' · ' + stage + (' · ' + reason if reason else ''))
        elif phase == 'pending' and key not in previous:
            lines.append('已收到 · ' + title)
    return current, lines


def message(lines):
    extra = [f'其余 {len(lines) - 8} 条变化可在手机收件箱查看。'] if len(lines) > 8 else []
    return '\n'.join(['抖音收藏学习进度', *lines[:8], *extra, PHONE_URL])


def write_state(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    temporary.chmod(0o600)
    temporary.replace(path)


def post(path, data, token=None):
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    with closing(HTTPSConnection('open.feishu.cn', timeout=12)) as connection:
        connection.request('POST', '/open-apis/' + path, json.dumps(data, ensure_ascii=False).encode(), headers)
        response = connection.getresponse()
        result = json.loads(response.read(131072))
        if response.status != 200 or result.get('code') != 0:
            raise RuntimeError('Feishu rejected notification delivery')
        return result


def send(recipient, bot_config, pending):
    bot = json.loads(bot_config.read_text(encoding='utf-8'))['channels']['feishu']
    if bot.get('enabled') is not True or bot.get('domain', 'feishu') != 'feishu':
        raise ValueError('Expected the existing Feishu bot')
    token = post('auth/v3/tenant_access_token/internal', {'app_id': bot['appId'], 'app_secret': bot['appSecret']})['tenant_access_token']
    result = post('im/v1/messages?receive_id_type=open_id', {
        'receive_id': recipient, 'msg_type': 'text', 'uuid': pending['id'],
        'content': json.dumps({'text': pending['text']}, ensure_ascii=False),
    }, token)
    if not result.get('data', {}).get('message_id'):
        raise RuntimeError('Feishu returned no delivery receipt')


def deliver(args):
    import fcntl
    recipient = args.recipient_file.read_text(encoding='utf-8').strip()
    if not re.fullmatch(r'ou_[A-Za-z0-9]{12,80}', recipient):
        raise ValueError('A verified private Feishu recipient is required')
    recipient_hash = sha256(recipient.encode()).hexdigest()
    with args.state.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = json.loads(args.state.read_text(encoding='utf-8')) if args.state.is_file() else {}
        status, works = snapshot(args.queue_db, args.queue_script)
        if previous.get('recipient') != recipient_hash:
            current, _ = changes({}, status, works)
            write_state(args.state, {'current': current, 'recipient': recipient_hash})
            print('Notification baseline saved')
            return
        pending = previous.get('pending')
        if not pending:
            current, lines = changes(previous['current'], status, works)
            if not lines:
                if current != previous['current']:
                    write_state(args.state, {'current': current, 'recipient': recipient_hash})
                return
            pending = {'id': uuid4().hex, 'text': message(lines), 'current': current}
            write_state(args.state, {**previous, 'pending': pending})
        send(recipient, args.bot_config, pending)
        write_state(args.state, {'current': pending['current'], 'recipient': recipient_hash})
        print('Feishu delivery confirmed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--queue-db', type=Path, default=WORKSPACE / '.creator-atlas/inbox.db')
    parser.add_argument('--queue-script', type=Path, default=WORKSPACE / 'skills/creator-atlas-learning/scripts/queue.py')
    parser.add_argument('--recipient-file', type=Path, default=ROOT / 'feishu-notification-recipient')
    parser.add_argument('--bot-config', type=Path, default=WORKSPACE.parent / 'openclaw.json')
    parser.add_argument('--state', type=Path, default=ROOT / 'learning-notifications.json')
    parser.add_argument('--send', action='store_true', help='Send only to the configured private Feishu recipient')
    args = parser.parse_args()
    if args.send:
        deliver(args)
    else:
        status, works = snapshot(args.queue_db, args.queue_script)
        _, lines = changes({}, status, works)
        print(message(lines))


if __name__ == '__main__':
    try:
        main()
    except (KeyError, OSError, ValueError, RuntimeError) as exc:
        # Only the error type reaches service logs; requests carry credentials.
        raise SystemExit('Learning notifications: ' + type(exc).__name__) from None
