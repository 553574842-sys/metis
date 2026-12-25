import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('collection_worker', HERE / 'collection-worker.py')
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
QUEUE = worker.load_queue(HERE.parent / 'openclaw/creator-atlas-learning/scripts/queue.py')


class WorkerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='atlas-collection-test-')
        self.root = Path(self.temp.name)
        self.config = {'state_db': str(self.root / 'state.db'), 'queue_db': str(self.root / 'queue.db'),
                       'account_hash': 'a' * 64, 'folder_id': '1234567890123456789', 'folder_name': '待学习'}
        QUEUE(self.config['queue_db']).db.close()
        self.snapshot = {'state': 'folder_read', 'has_more': False, 'coverage': 'observed_folder_end',
                         'account': {'verified': True, 'identity_hash': 'a' * 64},
                         'folder': {'id': self.config['folder_id'], 'name': '待学习'},
                         'items': [{'id': '7000000000000000004', 'source_url': 'https://www.douyin.com/video/7000000000000000004'}]}

    def tearDown(self):
        self.assertEqual(self.root.resolve().parent, Path(tempfile.gettempdir()).resolve())
        self.assertTrue(self.root.name.startswith('atlas-collection-test-'))
        self.temp.cleanup()

    def test_queue_is_durable_and_repeated_snapshots_do_not_duplicate(self):
        first = worker.enqueue_snapshot(self.config, self.snapshot, QUEUE)
        second = worker.enqueue_snapshot(self.config, self.snapshot, QUEUE)
        self.assertEqual(first['queued_new'], 1)
        self.assertEqual(second['queued_new'], 0)
        queue = QUEUE(self.config['queue_db'])
        self.assertEqual(queue.db.execute('SELECT count(*) FROM inbox').fetchone()[0], 1)
        queue.db.close()

    def test_wrong_identity_partial_scan_and_bad_url_are_refused_before_enqueue(self):
        for change in [dict(account={'verified': True, 'identity_hash': 'b' * 64}),
                       dict(folder={'id': 'other', 'name': '待学习'}), dict(has_more=True),
                       dict(items=[{'id': '7000000000000000004', 'source_url': 'https://example.com/'}])]:
            with self.assertRaises(worker.CollectionError):
                worker.enqueue_snapshot(self.config, {**self.snapshot, **change}, QUEUE)
        queue = QUEUE(self.config['queue_db'])
        self.assertEqual(queue.db.execute('SELECT count(*) FROM inbox').fetchone()[0], 0)
        queue.db.close()

    def test_failed_acknowledgement_can_be_retried_and_ignored_items_stay_out(self):
        class FailedQueue(QUEUE):
            def submit(self, text):
                raise OSError('simulated unavailable queue')
        with self.assertRaises(OSError):
            worker.enqueue_snapshot(self.config, self.snapshot, FailedQueue)
        self.assertEqual(worker.enqueue_snapshot(self.config, self.snapshot, QUEUE)['queued_new'], 1)
        second = {'id': '7000000000000000005', 'source_url': 'https://www.douyin.com/video/7000000000000000005'}
        self.config['ignored_ids'] = [second['id']]
        result = worker.enqueue_snapshot(self.config, {**self.snapshot, 'items': [second]}, QUEUE)
        self.assertEqual(result['queued_new'], 0)

    def test_whole_account_folder_deduplicates_authors_and_rejects_missing_identity(self):
        self.config['queue_kind'] = 'creator'
        first = {**self.snapshot['items'][0], 'creator_ref': 'MS4wLjABAAAA_test_author', 'creator_name': '测试博主'}
        second = {**first, 'id': '7000000000000000005', 'source_url': 'https://www.douyin.com/video/7000000000000000005'}
        invalid = {'id': '7000000000000000006', 'source_url': 'https://www.douyin.com/video/7000000000000000006'}
        with self.assertRaises(worker.CollectionError):
            worker.enqueue_snapshot(self.config, {**self.snapshot, 'items': [first, invalid]}, QUEUE)
        queue = QUEUE(self.config['queue_db'])
        self.assertEqual(queue.db.execute('SELECT count(*) FROM inbox').fetchone()[0], 0)
        result = worker.enqueue_snapshot(self.config, {**self.snapshot, 'items': [first, second]}, QUEUE)
        self.assertEqual(result['queued_new'], 1)
        self.assertEqual(queue.db.execute('SELECT request_kind FROM inbox').fetchone()[0], 'creator')
        self.assertEqual(worker.enqueue_snapshot(self.config, {**self.snapshot, 'items': [second]}, QUEUE)['queued_new'], 0)
        queue.db.close()

    def test_new_folder_is_pinned_only_after_confirming_account_and_exact_name(self):
        config = {**self.config, 'queue_kind': 'creator', 'folder_id': None, 'folder_name': '整号学习'}
        path = self.root / 'config.json'
        path.write_text(json.dumps(config), encoding='utf-8')
        found = {'state': 'folder_found', 'account': self.snapshot['account'],
                 'folder': {'id': '2234567890123456789', 'name': '整号学习'}}
        for changed in [{'account': {'verified': True, 'identity_hash': 'b' * 64}},
                        {'folder': {'id': '2234567890123456789', 'name': '其他收藏'}}]:
            with patch.object(worker, 'browser_request', return_value={**found, **changed}):
                with self.assertRaises(worker.CollectionError):
                    worker.discover_folder(config, path)
            self.assertIsNone(json.loads(path.read_text())['folder_id'])
        with patch.object(worker, 'browser_request', return_value={**found, 'state': 'folder_missing'}):
            self.assertFalse(worker.discover_folder(config, path))
        with patch.object(worker, 'browser_request', return_value=found):
            self.assertTrue(worker.discover_folder(config, path))
        self.assertEqual(json.loads(path.read_text())['folder_id'], found['folder']['id'])

    def pause(self, code, next_attempt=0):
        self.config.update(enabled=True, revision=3, queue_script='unused')
        db = worker.store(self.config['state_db'])
        with db:
            db.executemany('INSERT INTO control VALUES(?,?)',
                           [('revision', '3'), ('paused', code), ('failures', '1'), ('next_attempt', str(next_attempt))])
        db.close()

    def test_old_login_pause_is_rechecked_and_only_cleared_after_valid_queue_ack(self):
        self.pause('PLATFORM_LOGIN_REQUIRED')
        with patch.object(worker, 'scan', return_value=self.snapshot) as scan, \
             patch.object(worker, 'load_queue', return_value=QUEUE), patch.object(worker, 'publish') as publish:
            worker.run(self.config)
        scan.assert_called_once()
        self.assertEqual(publish.call_args.args[1]['state'], 'ready')
        self.assertEqual(publish.call_args.args[1]['queued_new'], 1)
        self.assertTrue(publish.call_args.args[1]['last_attempt_at'])
        db = worker.store(self.config['state_db'])
        self.assertNotIn('paused', dict(db.execute('SELECT * FROM control')))
        db.close()

    def test_login_pause_respects_retry_cooldown_without_refreshing_attempt_time(self):
        self.pause('PLATFORM_LOGIN_REQUIRED', next_attempt=2000)
        with patch.object(worker.time, 'time', return_value=1000), patch.object(worker, 'scan') as scan, \
             patch.object(worker, 'publish') as publish:
            worker.run(self.config)
        scan.assert_not_called()
        status = publish.call_args.args[1]
        self.assertEqual(status['state'], 'paused')
        self.assertIsNone(status['last_attempt_at'])
        self.assertTrue(status['next_retry_at'])

    def test_security_and_identity_pauses_are_not_automatically_resumed(self):
        self.pause('PLATFORM_VERIFICATION_REQUIRED')
        for code in ['PLATFORM_VERIFICATION_REQUIRED', 'COLLECTION_ACCOUNT_CHANGED', 'PLATFORM_ACCESS_RESTRICTED']:
            db = worker.store(self.config['state_db'])
            with db:
                db.execute("UPDATE control SET value=? WHERE name='paused'", (code,))
            db.close()
            with patch.object(worker, 'scan') as scan, patch.object(worker, 'publish') as publish:
                worker.run(self.config)
            scan.assert_not_called()
            self.assertEqual(publish.call_args.args[1]['error_code'], code)

    def test_failed_revalidation_preserves_pause_and_does_not_enqueue(self):
        self.pause('PLATFORM_LOGIN_REQUIRED')
        changed = {**self.snapshot, 'account': {'verified': True, 'identity_hash': 'b' * 64}}
        with patch.object(worker, 'scan', return_value=changed), patch.object(worker, 'load_queue', return_value=QUEUE), \
             patch.object(worker, 'publish') as publish:
            worker.run(self.config)
        self.assertEqual(publish.call_args.args[1]['state'], 'paused')
        self.assertEqual(publish.call_args.args[1]['error_code'], 'COLLECTION_SNAPSHOT_INVALID')
        queue = QUEUE(self.config['queue_db'])
        self.assertEqual(queue.db.execute('SELECT count(*) FROM inbox').fetchone()[0], 0)
        queue.db.close()

    def test_still_logged_out_stays_paused_with_backoff(self):
        self.pause('PLATFORM_LOGIN_REQUIRED')
        with patch.object(worker.time, 'time', return_value=1000), \
             patch.object(worker, 'scan', side_effect=worker.CollectionError('PLATFORM_LOGIN_REQUIRED')), \
             patch.object(worker, 'load_queue') as load_queue, patch.object(worker, 'publish') as publish:
            worker.run(self.config)
        load_queue.assert_not_called()
        self.assertEqual(publish.call_args.args[1]['state'], 'paused')
        db = worker.store(self.config['state_db'])
        control = dict(db.execute('SELECT * FROM control'))
        self.assertEqual(control['paused'], 'PLATFORM_LOGIN_REQUIRED')
        self.assertGreater(float(control['next_attempt']), 1000)
        db.close()

    def test_transient_browser_error_is_not_reported_as_an_old_login_pause(self):
        self.pause('PLATFORM_LOGIN_REQUIRED')
        with patch.object(worker.time, 'time', return_value=1000), \
             patch.object(worker, 'scan', side_effect=worker.CollectionError('COLLECTION_BROWSER_FAILED')), \
             patch.object(worker, 'publish') as publish:
            worker.run(self.config)
        self.assertEqual(publish.call_args.args[1]['state'], 'waiting_retry')
        self.assertEqual(publish.call_args.args[1]['error_code'], 'COLLECTION_BROWSER_FAILED')
        db = worker.store(self.config['state_db'])
        control = dict(db.execute('SELECT * FROM control'))
        self.assertNotIn('paused', control)
        self.assertGreater(float(control['next_attempt']), 1000)
        db.close()

    def test_repeated_browser_failure_keeps_bounded_automatic_retry(self):
        self.pause('COLLECTION_BROWSER_FAILED')
        db = worker.store(self.config['state_db'])
        with db:
            db.execute("UPDATE control SET value='3' WHERE name='failures'")
        db.close()
        with patch.object(worker.time, 'time', return_value=1000), \
             patch.object(worker, 'scan', side_effect=worker.CollectionError('COLLECTION_BROWSER_FAILED', {'operation': 'page.goto'})), \
             patch.object(worker, 'publish') as publish:
            worker.run(self.config)
        status = publish.call_args.args[1]
        self.assertEqual(status['state'], 'waiting_retry')
        self.assertEqual(status['failures'], 4)
        self.assertEqual(status['diagnostic'], {'operation': 'page.goto'})
        db = worker.store(self.config['state_db'])
        control = dict(db.execute('SELECT * FROM control'))
        self.assertNotIn('paused', control)
        self.assertEqual(float(control['next_attempt']), 2800)
        db.close()

    def test_browser_failure_metadata_is_retained_without_untrusted_fields(self):
        config = {**self.config, **dict.fromkeys(['session_file', 'playwright_module', 'browser_executable', 'node', 'collector'], 'unused')}
        payload = {'ok': False, 'code': 'COLLECTION_BROWSER_FAILED', 'diagnostic': {
            'error_type': 'TimeoutError', 'operation': 'page.goto', 'timeout_ms': 30000,
            'message': 'private-secret', 'cookies': 'private-secret', 'elapsed_ms': 'private-secret'}}
        result = worker.subprocess.CompletedProcess([], 1, json.dumps(payload), 'private-secret')
        with patch.object(worker.subprocess, 'run', return_value=result):
            with self.assertRaises(worker.CollectionError) as caught:
                worker.browser_request(config, 'scan')
        self.assertEqual(caught.exception.diagnostic, {'process_returncode': 1, 'stderr_length': 14,
            'error_type': 'TimeoutError', 'operation': 'page.goto', 'timeout_ms': 30000})
        self.assertNotIn('private-secret', json.dumps(caught.exception.diagnostic))
        with patch.object(worker.subprocess, 'run', side_effect=worker.subprocess.TimeoutExpired('node', 85)):
            with self.assertRaises(worker.CollectionError) as timeout:
                worker.browser_request(config, 'scan')
        self.assertEqual(timeout.exception.diagnostic, {'error_type': 'ProcessTimeout', 'timeout_ms': 85000})

    def test_incomplete_browser_read_retries_without_enqueuing_or_weakening_identity_checks(self):
        snapshot = {'state': 'folder_read_not_verified', 'account': self.snapshot['account'], 'folder_click_attempts': 2}
        with patch.object(worker, 'browser_request', return_value=snapshot):
            with self.assertRaises(worker.CollectionError) as caught:
                worker.scan(self.config)
        self.assertEqual(str(caught.exception), 'COLLECTION_READ_INCOMPLETE')
        self.assertTrue(caught.exception.diagnostic['account_verified'])
        changed = {**snapshot, 'account': {'verified': True, 'identity_hash': 'b' * 64}}
        with patch.object(worker, 'browser_request', return_value=changed):
            with self.assertRaisesRegex(worker.CollectionError, '^COLLECTION_ACCOUNT_CHANGED$'):
                worker.scan(self.config)
        with patch.object(worker, 'browser_request', return_value={**self.snapshot, 'has_more': True}):
            with self.assertRaisesRegex(worker.CollectionError, '^COLLECTION_SNAPSHOT_INVALID$'):
                worker.scan(self.config)
        self.pause('COLLECTION_READ_INCOMPLETE')
        with patch.object(worker.time, 'time', return_value=1000), \
             patch.object(worker, 'scan', side_effect=caught.exception), patch.object(worker, 'publish') as publish:
            worker.run(self.config)
        self.assertEqual(publish.call_args.args[1]['state'], 'waiting_retry')
        self.assertEqual(publish.call_args.args[1]['error_code'], 'COLLECTION_READ_INCOMPLETE')
        queue = QUEUE(self.config['queue_db'])
        self.assertEqual(queue.db.execute('SELECT count(*) FROM inbox').fetchone()[0], 0)
        queue.db.close()


if __name__ == '__main__':
    unittest.main()
