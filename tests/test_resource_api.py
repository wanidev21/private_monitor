import unittest
from unittest.mock import patch
from tests.test_webserver import WebserverTest


class ResourceApiTest(WebserverTest):
    def key(self):
        return {'X-PC-Monitor-Key':self.client.get('/api/session').json()['key']}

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
        self.assertEqual(self.client.get('/api/browser').json()['tabs'][0]['id'],7)
        self.assertFalse(self.client.get('/api/browser').json()['metrics_available'])

    def test_cross_site_key_is_not_readable(self):
        response=self.client.get('/api/session',headers={'Origin':'https://evil.example'})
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
        self.assertEqual(self.client.get('/api/browser').json()['results'][0]['message'],'완료')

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
