import asyncio
import json
import re
import unittest
from unittest.mock import patch
from tests.test_webserver import WebserverTest


class ResourceApiTest(WebserverTest):
    def setUp(self):
        super().setUp()
        self.config.update({'resource_tools_enabled': True})

    def key(self):
        html = self.client.get('/').text
        token = json.loads(re.search(r'const SESSION_KEY = (.*?);', html).group(1))
        return {'X-PC-Monitor-Key': token}

    def test_actions_need_key(self):
        for path in ['/api/browser/snapshot','/api/browser/action','/api/cleanup/scan',
                     '/api/cleanup/delete','/api/processes/terminate', '/api/processes/app/close', '/api/processes/app/force']:
            self.assertEqual(self.client.post(path,json={}).status_code,403,path)

    def test_extension_preflight_and_snapshot(self):
        origin='chrome-extension://testextension'
        response=self.client.options('/api/browser/snapshot',headers={'Origin':origin})
        self.assertEqual(response.status_code,204)
        self.assertEqual(response.headers['access-control-allow-origin'],origin)
        body={'tabs':[{'id':7,'title':'A','url':'https://example.com'}]}
        response=self.client.post('/api/browser/snapshot',json=body,headers=self.key())
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.client.get('/api/browser',headers=self.key()).json()['tabs'][0]['id'],7)
        self.assertFalse(self.client.get('/api/browser',headers=self.key()).json()['metrics_available'])

    def test_cross_site_key_is_not_readable(self):
        response=self.client.get('/api/session',headers={'Origin':'https://evil.example'})
        self.assertEqual(response.status_code,404)
        self.assertNotIn('access-control-allow-origin',response.headers)

    def test_confirm_required_before_destructive_calls(self):
        with patch('monitor.webserver.ProcessInventory.terminate') as terminate:
            self.assertEqual(self.client.post('/api/processes/terminate',json={'pid':10},headers=self.key()).status_code,422)
            terminate.assert_not_called()
        with patch('monitor.webserver.CleanupInventory.delete') as delete:
            self.assertEqual(self.client.post('/api/cleanup/delete',json={'ids':[]},headers=self.key()).status_code,422)
            delete.assert_not_called()

    def test_browser_command_lifecycle(self):
        headers=self.key()
        self.client.post('/api/browser/snapshot',json={'tabs':[{'id':7,'url':'https://example.com'}]},headers=headers)
        action={'id':7,'url':'https://example.com','action':'focus'}
        self.assertEqual(self.client.post('/api/browser/action',json=action,headers=headers).status_code,200)
        self.assertEqual(len(self.client.get('/api/browser/commands',headers=headers).json()),1)
        self.assertEqual(self.client.get('/api/browser/commands',headers=headers).json(),[])
        self.client.post('/api/browser/result',json={'message':'완료'},headers=headers)
        self.assertEqual(self.client.get('/api/browser',headers=self.key()).json()['results'][0]['message'],'완료')

    def test_read_only_process_inventory(self):
        with patch('monitor.webserver.ProcessInventory.snapshot',return_value={'groups':[]}):
            self.assertEqual(self.client.get('/api/processes').json(),{'groups':[]})

    def test_app_close_and_force_require_confirmation(self):
        for route in ['/api/processes/app/close','/api/processes/app/force']:
            self.assertEqual(self.client.post(route,json={},headers=self.key()).status_code,422)

    def test_app_action_calls_service_and_returns_result(self):
        with patch('monitor.app_actions.AppActions.close',return_value={'message':'요청됨','remaining':2}) as close:
            response=self.client.post('/api/processes/app/close',json={'id':'target','confirm':True},headers=self.key())
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()['remaining'],2)
            close.assert_called_once_with('target')
        with patch('monitor.app_actions.AppActions.force',return_value={'message':'종료됨','remaining':0}) as force:
            response=self.client.post('/api/processes/app/force',json={'operation_id':'operation','confirm':True},headers=self.key())
            self.assertEqual(response.status_code,200)
            force.assert_called_once_with('operation')

    def test_opt_in_blocks_all_resource_routes_and_hides_panels(self):
        self.config.update({'resource_tools_enabled': False})
        headers = self.key()
        routes = ['/api/processes', '/api/processes/terminate', '/api/processes/app/close',
                  '/api/processes/app/force', '/api/cleanup/scan', '/api/cleanup/delete',
                  '/api/browser', '/api/browser/commands', '/api/browser/snapshot',
                  '/api/browser/action', '/api/browser/result', '/api/session']
        with patch('monitor.webserver.ProcessInventory.snapshot') as snapshot, \
                patch('monitor.webserver.CleanupInventory.scan') as scan:
            for route in routes:
                for method in ('GET', 'POST', 'OPTIONS'):
                    response = self.client.request(method, route, json={}, headers=headers)
                    self.assertEqual(response.status_code, 404, (method, route))
            snapshot.assert_not_called()
            scan.assert_not_called()
        html = self.client.get('/').text
        self.assertEqual(len(re.findall(r'data-resource-tools[^>]* hidden', html)), 3)
        response = self.client.post('/api/config', json={'resource_tools_enabled': True})
        self.assertEqual(response.status_code, 200)
        self.assertNotRegex(self.client.get('/').text, r'data-resource-tools[^>]* hidden')
        self.assertEqual(self.client.get('/api/browser', headers=headers).status_code, 200)
        self.client.post('/api/config', json={'resource_tools_enabled': False})
        self.assertEqual(self.client.get('/api/browser', headers=headers).status_code, 404)

    def test_key_is_injected_only_in_dashboard(self):
        response = self.client.get('/')
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertTrue(self.key()['X-PC-Monitor-Key'])
        self.assertNotIn('/api/session', response.text)
        self.assertIn('return SESSION_KEY;', response.text)
        self.assertEqual(self.client.get('/api/session').status_code, 404)
        self.assertNotIn(self.key()['X-PC-Monitor-Key'], self.client.get('/api/config').text)

    def test_browser_reads_require_key_even_with_extension_cors(self):
        origin = 'chrome-extension://anotherextension'
        for route in ('/api/browser', '/api/browser/commands'):
            response = self.client.get(route, headers={'Origin': origin})
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.headers['access-control-allow-origin'], origin)
            self.assertNotIn('tabs', response.json())
            self.assertEqual(self.client.get(route, headers={'X-PC-Monitor-Key': 'wrong'}).status_code, 403)
            response = self.client.get(route, headers={**self.key(), 'Origin': origin})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['access-control-allow-origin'], origin)

    def test_cors_is_limited_to_extension_browser_routes(self):
        for origin in ('https://evil.example', 'http://127.0.0.1:18099', 'null'):
            for method in ('get', 'options'):
                response = getattr(self.client, method)('/api/browser', headers={'Origin': origin})
                self.assertNotIn('access-control-allow-origin', response.headers)
        for route in ('/', '/api/config', '/api/processes', '/api/cleanup/scan', '/api/session'):
            response = self.client.options(route, headers={'Origin': 'chrome-extension://testextension'})
            self.assertNotIn('access-control-allow-origin', response.headers)

    def test_post_size_limit_applies_to_every_endpoint(self):
        for route in ('/api/config', '/api/alerts/test', '/api/browser/snapshot',
                      '/api/cleanup/scan', '/api/processes/app/close'):
            response = self.client.post(route, content=b' ' * (1024*1024+1),
                                        headers={**self.key(), 'Content-Type': 'application/json'})
            self.assertEqual(response.status_code, 413, route)
        response = self.client.post('/api/config', content=b' ' * (1024*1024-2) + b'{}',
                                    headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 200)

    def test_chunked_body_limit_counts_actual_asgi_messages(self):
        async def request(route, chunks, extra_headers=()):
            messages = []
            incoming = iter(chunks)
            async def receive():
                try:
                    chunk = next(incoming)
                except StopIteration:
                    return {'type': 'http.request', 'body': b'', 'more_body': False}
                return {'type': 'http.request', 'body': chunk, 'more_body': True}
            async def send(message):
                messages.append(message)
            scope = {'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1',
                     'method': 'POST', 'scheme': 'http', 'path': route, 'raw_path': route.encode(),
                     'query_string': b'', 'root_path': '', 'server': ('127.0.0.1', 18099),
                     'client': ('127.0.0.1', 12345),
                     'headers': [(b'host', b'127.0.0.1:18099'),
                                 (b'content-type', b'application/json'),
                                 (b'transfer-encoding', b'chunked'), *extra_headers]}
            await self.client.app(scope, receive, send)
            return next(m['status'] for m in messages if m['type'] == 'http.response.start')
        for route in ('/api/config', '/api/alerts/test', '/api/browser/snapshot',
                      '/api/cleanup/delete', '/api/processes/terminate'):
            for headers in ((), ((b'content-length', b'2'),)):
                self.assertEqual(asyncio.run(request(route, [b' ' * 600000, b' ' * 448577], headers)), 413)
        self.assertEqual(asyncio.run(request('/api/config', [b'{', b'}'])), 200)
