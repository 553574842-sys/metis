"""Run: python -m unittest discover -s integrations/mobile-inbox -p test_server.py"""
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('mobile_intake', HERE / 'server.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
QUEUE = module.load_queue(HERE.parent / 'openclaw/creator-atlas-learning/scripts/queue.py')


class IntakeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='atlas-mobile-test-')
        self.root = Path(self.temp.name)
        self.queue_path = self.root / 'inbox.db'
        QUEUE(self.queue_path).db.close()
        self.devices = module.Devices(self.root / 'devices.db')
        self.start()

    def start(self):
        self.server = module.Intake(('127.0.0.1', 0), self.devices, QUEUE, self.queue_path, 'https://example.test')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = 'http://127.0.0.1:' + str(self.server.server_port) + '/learn/api/'

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def tearDown(self):
        self.stop()
        self.assertEqual(self.root.resolve().parent, Path(tempfile.gettempdir()).resolve())
        self.assertTrue(self.root.name.startswith('atlas-mobile-test-'))
        self.temp.cleanup()

    def request(self, path, body=None, token=None, origin=None, raw=None):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        if origin:
            headers['Origin'] = origin
        payload = json.dumps(body).encode() if body is not None else raw
        request = Request(self.base + path, data=payload, headers=headers)
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=3)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def pair(self):
        code = self.devices.new_pairing()['code']
        status, result = self.request('pair', {'code': code})
        self.assertEqual(status, 200)
        self.assertEqual(self.request('pair', {'code': code})[0], 400)
        return result['token']

    def test_durable_idempotent_intake_and_revocation(self):
        source = {'share_text': '测试分享 https://www.douyin.com/video/7000000000000000004'}
        unauthorized = self.request('submissions', source)
        self.assertEqual(unauthorized[0], 401)
        self.assertIn('未提交成功', unauthorized[1]['message'])
        token = self.pair()
        self.assertEqual(self.request('submissions', source, token, 'https://attacker.test')[0], 403)
        self.assertEqual(self.request('submissions', {'share_text': 'hello'}, token)[0], 400)
        self.assertEqual(self.request('submissions', token=token, raw=b'{')[0], 400)
        status, first = self.request('submissions', source, token)
        self.assertEqual(status, 200)
        self.assertTrue(first['accepted'])
        self.assertFalse(first['desktop_online'])
        self.assertIn('等待电脑后台上线', first['message'])
        self.assertEqual(self.request('submissions', source, token)[1]['item']['id'], first['item']['id'])
        self.stop()
        self.devices = module.Devices(self.root / 'devices.db')
        self.start()
        status, result = self.request('status', token=token)
        self.assertEqual(status, 200)
        self.assertEqual(len(result['items']), 1)
        self.assertEqual(result['items'][0]['id'], first['item']['id'])
        queue = QUEUE(self.queue_path)
        with queue.db:
            queue.db.execute('UPDATE inbox SET snapshot=?,finished=1', (json.dumps({'state': 'submission_failed'}),))
        queue.db.close()
        self.assertIn('失败记录', self.request('submissions', source, token)[1]['message'])
        self.devices.revoke_all()
        self.assertEqual(self.request('status', token=token)[0], 401)

    def test_input_limits_and_pairing_expiry(self):
        code = self.devices.new_pairing()['code']
        with self.devices.connect() as db:
            db.execute('UPDATE pairing SET expires=0')
        self.assertEqual(self.request('pair', {'code': code})[0], 400)
        token = self.pair()
        self.assertEqual(self.request('submissions', token=token, raw=b'x' * 32769)[0], 413)
        self.assertEqual(self.request('submissions', ['not an object'], token)[0], 400)
        self.assertEqual(self.request('submissions', {'share_text':
            'https://v.douyin.com/aaaaaa/ https://v.douyin.com/bbbbbb/'}, token)[0], 400)
        with self.devices.connect() as db:
            db.execute('UPDATE devices SET expires=0')
        self.assertEqual(self.request('status', token=token)[0], 401)

    def test_pairing_rate_limit(self):
        for _ in range(6):
            self.assertEqual(self.request('pair', {'code': '00000000'})[0], 400)
        self.assertEqual(self.request('pair', {'code': '00000000'})[0], 429)

    def test_collection_and_work_failures_are_visible_on_the_phone(self):
        token = self.pair()
        queue = QUEUE(self.queue_path)
        with queue.db:
            queue.db.execute('INSERT INTO metadata VALUES (?,?)', ('collection_sync', json.dumps({
                'state': 'paused', 'error_code': 'COLLECTION_SCHEMA_CHANGED',
                'last_attempt_at': '2026-11-06T13:47:01+00:00', 'accepted': [{'video_id': 'private'}],
            })))
            for index in range(12):
                item = queue.submit(f'https://www.douyin.com/video/{10000000000 + index}')['item']
                progress = {'state': 'failed_retryable', 'error': '平台暂时无法读取。'} if index == 0 else {'knowledge_done': True}
                queue.db.execute('UPDATE inbox SET snapshot=? WHERE id=?', (json.dumps(progress), item['id']))
        queue.db.close()
        self.assertEqual(self.request('status?view=attention')[0], 401)
        self.assertEqual(self.request('status?view=invalid', token=token)[0], 400)
        code, result = self.request('status?view=attention', token=token)
        self.assertEqual(code, 200)
        self.assertEqual(result['counts'], {'attention': 1, 'learned': 11})
        self.assertEqual(result['items'][0]['progress']['error'], '平台暂时无法读取。')
        self.assertEqual(result['collections'][0]['state'], 'paused')
        self.assertEqual(result['collections'][0]['last_check_at'], '2026-11-06T13:47:01+00:00')
        self.assertNotIn('accepted', result['collections'][0])
        self.assertEqual(len(self.request('status?view=learned&offset=10', token=token)[1]['items']), 1)


if __name__ == '__main__':
    unittest.main()
