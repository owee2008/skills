"""隔离测试客户端边界；不连接真实台账、不使用实际凭据。运行 python3 -m unittest discover -s scripts。"""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
import elog


class Handler(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.seen.append((self.path, dict(self.headers)))
        if self.path.endswith('/bad-request'):
            self.send_response(400)
            self.end_headers()
            self.wfile.write(json.dumps({'error': '缺少负责人 fake-token', 'code': 'NEED_OWNER', 'plan': {'status': 'blocked'}}).encode())
            return
        if self.path.endswith('/redirect'):
            self.send_response(302)
            self.send_header('Location', '/received-secret')
            self.end_headers()
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps([{'taskId': 'T001', 'owner': '周维', 'status': '未开始'}]).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.seen.append((self.path, body, self.headers.get('X-Agent-Token')))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({'ok': True, 'item': body}).encode())


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}/tyi/elog-ledger'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        Handler.seen.clear()
        self.env = patch.dict('os.environ', {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = elog.Client({'base_url': self.url, 'agent_token': 'fake-token'})

    def test_gateway_prefix_and_header(self):
        rows = self.client.request('GET', '/api/tasks')
        self.assertEqual(rows[0]['taskId'], 'T001')
        self.assertEqual(Handler.seen[0][0], '/tyi/elog-ledger/api/tasks')
        self.assertEqual(Handler.seen[0][1]['X-Agent-Token'], 'fake-token')

    def test_write_requires_execution_flag(self):
        with self.assertRaises(elog.ClientError):
            self.client.request('POST', '/api/tasks', {'desc': '测试'})
        self.assertEqual(Handler.seen, [])

    def test_cli_apply_requires_plan_confirmed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'body.json'
            path.write_text('{"tasks": []}', encoding='utf-8')
            base = ['elog.py', 'request', 'POST', '/api/req/REQ-1/tasks/batch', '--json-file', str(path), '--apply']
            with patch.object(elog, 'load_config', return_value={'agent_token': 'fake-token'}):
                with patch('sys.argv', base), patch.object(elog.Client, 'request') as request:
                    with self.assertRaises(elog.ClientError):
                        elog.main()
                    request.assert_not_called()
                with patch('sys.argv', base + ['--plan-confirmed']), \
                        patch.object(elog.Client, 'request', return_value={'ok': True}) as request, \
                        patch('builtins.print'):
                    elog.main()
                    request.assert_called_once_with('POST', '/api/req/REQ-1/tasks/batch', {'tasks': []}, True, False)

    def test_module_must_come_from_dictionary(self):
        with patch.object(self.client, 'request', return_value={'items': [{'name': '智能体'}, {'name': 'APP'}]}):
            elog.validate_modules(self.client, {'tasks': [{'module': '智能体'}]})
            with self.assertRaises(elog.ClientError):
                elog.validate_modules(self.client, {'tasks': [{'module': 'AI / 智能体'}]})

    def test_write_preserves_unicode_and_json(self):
        result = self.client.request('POST', '/api/tasks', {'desc': '核对参数', 'planHours': 2}, apply=True)
        self.assertEqual(result['item']['desc'], '核对参数')
        self.assertEqual(Handler.seen[0][1]['planHours'], 2)

    def test_preview_post_does_not_need_apply(self):
        self.assertTrue(self.client.request('POST', '/api/zentao/preflight', {'id': 'T001'})['ok'])

    def test_mylog_preview_and_write_boundary(self):
        body = {'mylogIds': {'T001': '123'}}
        self.client.request('POST', '/api/mylog-map/import/preview', body)
        for path in ('/api/mylog-map/import', '/api/tasks/T001/mylog-sync'):
            with self.assertRaises(elog.ClientError):
                self.client.request('POST', path, body)
        self.assertEqual(len(Handler.seen), 1)

    def test_dictionary_lookup(self):
        for table, route, data, key in (
            ('staff', '/api/mylog/staff-list', {'staff': [{'perId': '123'}]}, '123'),
            ('modules', '/api/modules', {'items': [{'id': 'M001'}]}, 'M001'),
        ):
            with patch('sys.argv', ['elog.py', 'list', table, '--id', key]), \
                    patch.object(elog, 'load_config', return_value={}), \
                    patch.object(elog.Client, 'request', return_value=data) as request, \
                    patch('builtins.print') as output:
                elog.main()
                request.assert_called_once_with('GET', route)
                self.assertEqual(json.loads(output.call_args.args[0])['count'], 1)

    def test_dry_run_never_sends_or_leaks_password(self):
        result = self.client.request('POST', '/api/auth/password', {'password': 'secret'}, dry_run=True)
        self.assertEqual(Handler.seen, [])
        self.assertEqual(result['body']['password'], '[已隐藏]')

    def test_path_rejects_external_urls_and_traversal(self):
        for route in ['https://example.com/api/x', '//example.com/api/x', '/api/../data/x', '/api/%2e%2e/x', '/api/x#fragment', '/data/tasks.json']:
            with self.subTest(route=route), self.assertRaises(elog.ClientError):
                self.client.request('GET', route)

    def test_redirect_is_not_followed(self):
        with self.assertRaises(elog.ClientError):
            self.client.request('GET', '/api/redirect')
        self.assertEqual(len(Handler.seen), 1)

    def test_base_url_rejects_remote_plaintext_and_embedded_secrets(self):
        for url in ['http://remote.example', 'https://u:p@example.com', 'https://example.com/?token=x']:
            with self.subTest(url=url), self.assertRaises(elog.ClientError):
                elog.base_url(url)

    def test_local_filter_and_count(self):
        rows = [{'taskId': 'T001', 'owner': '周维', 'desc': '核对参数'}, {'taskId': 'T002', 'owner': '其他人'}]
        self.assertEqual(elog.filter_rows(rows, ['owner=周维'], '参数', None), rows[:1])
        self.assertEqual(elog.filter_rows(rows, [], '', 'T002'), rows[1:])
        with self.assertRaises(elog.ClientError):
            elog.filter_rows(rows, ['错误过滤'], '', None)

    def test_credentials_saved_private_and_redacted(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(elog, 'CONFIG', Path(directory) / 'client.json'):
            elog.save_config({'session': 'fake-session'})
            self.assertEqual(elog.CONFIG.stat().st_mode & 0o777, 0o600)
            self.assertEqual(elog.load_config()['session'], 'fake-session')
        self.assertEqual(elog.clean({'x': 'fake-token'}, ['fake-token'])['x'], '[已隐藏]')

    def test_missing_identity_never_sends_write(self):
        client = elog.Client({'base_url': self.url})
        with self.assertRaises(elog.ClientError):
            client.request('POST', '/api/tasks', {}, apply=True)
        self.assertEqual(Handler.seen, [])

    def test_environment_identity_overrides_saved_session(self):
        with patch.dict('os.environ', {'ELOG_LEDGER_AGENT_TOKEN': 'env-token'}):
            client = elog.Client({'base_url': self.url, 'session': 'old-personal-session'})
            client.request('GET', '/api/tasks')
            self.assertNotIn('X-Elog-Session', Handler.seen[0][1])
            self.assertEqual(Handler.seen[0][1]['X-Agent-Token'], 'env-token')

    def test_ambiguous_environment_identity_is_rejected(self):
        with patch.dict('os.environ', {'ELOG_LEDGER_AGENT_TOKEN': 'a', 'ELOG_LEDGER_SESSION': 's'}):
            with self.assertRaises(elog.ClientError):
                elog.Client({'base_url': self.url})

    def test_json_error_retains_reason_and_redacts_secret(self):
        with self.assertRaises(elog.ClientError) as error:
            self.client.request('GET', '/api/bad-request')
        self.assertIn('NEED_OWNER', str(error.exception))
        self.assertIn('缺少负责人', str(error.exception))
        self.assertNotIn('fake-token', str(error.exception))

    def test_readonly_map_is_allowed(self):
        self.client.request('GET', '/data/zentao-map.json')
        with self.assertRaises(elog.ClientError):
            self.client.request('PUT', '/data/zentao-map.json', {}, apply=True)


if __name__ == '__main__':
    unittest.main()
