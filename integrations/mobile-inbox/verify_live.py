"""Exercise the deployed intake using only a duplicate of an already finished queue item."""
import json
from pathlib import Path
import subprocess
import httpx


def remote(code):
    result = subprocess.run(['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                             '-o', 'ConnectTimeout=10', 'mbti-response', 'python3', '-'],
                            input=code, capture_output=True, text=True, encoding='utf-8', timeout=25)
    if result.returncode:
        raise RuntimeError('Remote verification command failed')
    return json.loads(result.stdout)


def main():
    source = remote('''
import sqlite3,json,sys
sys.path.insert(0,'/opt/creator-atlas-mobile')
from server import Devices
c=sqlite3.connect('file:/root/.openclaw/workspace/.creator-atlas/inbox.db?mode=ro',uri=True)
r=c.execute('SELECT id,source_url FROM inbox WHERE finished=1 ORDER BY created_at DESC LIMIT 1').fetchone()
assert r, 'No finished item available for duplicate-only verification'
print(json.dumps({'id':r[0],'url':r[1],'count':c.execute('SELECT count(*) FROM inbox').fetchone()[0],
 'pair':Devices('/var/lib/creator-atlas-mobile/devices.db').new_pairing()}))
''')
    evidence = {}
    with httpx.Client(base_url='https://203.0.113.10', timeout=20, trust_env=False) as client:
        assert client.get('/learn/api/health').json() == {'status': 'alive'}
        evidence['https_certificate_verified'] = True
        page = client.get('/learn/')
        assert page.status_code == 200 and "script-src 'self'" in page.headers['content-security-policy']
        for name in ['app.js', 'style.css']:
            assert client.get('/learn/' + name).content == Path(__file__).with_name(name).read_bytes()
        assert client.get('/learn/api/status').status_code == 401
        assert client.post('/learn/api/submissions', json={'share_text': source['url']}).status_code == 401
        pair = client.post('/learn/api/pair', json={'code': source['pair']['code']})
        assert pair.status_code == 200
        token = pair.json()['token']
        assert client.post('/learn/api/pair', json={'code': source['pair']['code']}).status_code == 400
        headers = {'Authorization': 'Bearer ' + token}
        assert client.post('/learn/api/submissions', json={'share_text': source['url']},
                           headers={**headers, 'Origin': 'https://attacker.test'}).status_code == 403
        assert client.post('/learn/api/submissions', json={'share_text': 'not a link'}, headers=headers).status_code == 400
        result = client.post('/learn/api/submissions', json={'share_text': source['url']}, headers=headers)
        assert result.status_code == 200 and result.json()['accepted']
        assert result.json()['item']['id'] == source['id']
        evidence['duplicate_acknowledged_without_new_item'] = True
        remote('''
import subprocess,json
subprocess.run(['systemctl','restart','creator-atlas-mobile.service'],check=True)
print(json.dumps({'restarted':True}))
''')
        import time
        for _ in range(10):
            try:
                status = client.get('/learn/api/status', headers=headers)
                if status.status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(.5)
        assert status.status_code == 200
        assert any(item['id'] == source['id'] for item in status.json()['items'])
        evidence['authorization_and_queue_survive_restart'] = True
        after = remote('''
import sqlite3,json,sys,subprocess
sys.path.insert(0,'/opt/creator-atlas-mobile')
from server import Devices,digest
with Devices('/var/lib/creator-atlas-mobile/devices.db').connect() as auth:
 auth.execute('UPDATE devices SET revoked=1 WHERE token_hash=?',(digest(TOKEN_TO_REVOKE),))
c=sqlite3.connect('file:/root/.openclaw/workspace/.creator-atlas/inbox.db?mode=ro',uri=True)
print(json.dumps({'count':c.execute('SELECT count(*) FROM inbox').fetchone()[0],
 'enabled':subprocess.run(['systemctl','is-enabled','creator-atlas-mobile.service'],capture_output=True,text=True).stdout.strip()}))
'''.replace('TOKEN_TO_REVOKE', repr(token)))
        assert client.get('/learn/api/status', headers=headers).status_code == 401
        assert after['count'] == source['count']
        assert after['enabled'] == 'enabled'
        evidence.update({'test_device_revoked': True, 'queue_count_before': source['count'],
                         'queue_count_after': after['count'], 'auto_start_enabled': True,
                         'new_paid_learning_tasks_created': 0, 'iphone_test_performed': False})
        evidence['existing_https_root_status'] = client.get('/').status_code
    output = Path(__file__).resolve().parents[2] / 'outputs/mobile-inbox-20261027'
    output.mkdir(parents=True, exist_ok=True)
    (output / 'verification.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
