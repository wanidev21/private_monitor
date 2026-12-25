import unittest
from unittest.mock import patch
from monitor.process_advice import describe_process, termination_allowed


class AdviceTest(unittest.TestCase):
    def test_browser_has_tab_guidance(self):
        item=describe_process('chrome.exe',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
        self.assertEqual(item['level'],'browser')
        self.assertIn('탭',item['guidance'])

    def test_same_name_in_unexpected_directory_is_unknown(self):
        item=describe_process('chrome.exe',r'C:\Users\user\Downloads\chrome.exe')
        self.assertEqual(item['level'],'review')
        self.assertIn('일치하지',item['role'])

    def test_runtime_is_not_called_safe(self):
        for name in ['node.exe','python.exe','pythonw.exe','dotnet.exe']:
            self.assertEqual(describe_process(name,'J:/Tools/'+name)['level'],'review')

    def test_system_root_is_directory_boundary(self):
        self.assertEqual(describe_process('svchost.exe',r'C:\Windows\System32\svchost.exe')['level'],'keep')
        self.assertEqual(describe_process('svchost.exe',r'C:\Windows-copy\svchost.exe')['level'],'review')

    def test_windows_role_is_explained(self):
        item=describe_process('explorer.exe',r'C:\Windows\explorer.exe')
        self.assertIn('작업표시줄',item['role'])
        self.assertEqual(item['level'],'keep')

    def test_unused_optional_app_has_conditions(self):
        item=describe_process('KakaoTalk.exe',r'C:\Program Files (x86)\Kakao\KakaoTalk\KakaoTalk.exe')
        self.assertEqual(item['level'],'optional')
        self.assertIn('통화',item['guidance'])
        self.assertIn('알림',item['guidance'])

    def test_own_process_kept_even_if_not_known_path(self):
        item=describe_process('test.exe','J:/test.exe',pid=123,own_pid=123)
        self.assertEqual(item['title'],'PC Monitor')
        self.assertEqual(item['level'],'keep')

    def test_unknown_and_security_do_not_get_stop_advice(self):
        self.assertEqual(describe_process('unfamiliar.exe',r'J:\Apps\unfamiliar.exe')['level'],'review')
        self.assertEqual(describe_process('FortiTray.exe',r'C:\Program Files\Fortinet\FortiClient\FortiTray.exe')['level'],'keep')

    def test_webview_may_belong_to_another_app(self):
        item=describe_process('msedgewebview2.exe',r'C:\Program Files (x86)\Microsoft\EdgeWebView\Application\145\msedgewebview2.exe')
        self.assertEqual(item['level'],'review')
        self.assertIn('다른 앱',item['role'])

    def test_common_policy_denies_protected_and_unknown_levels(self):
        for level in ('keep', 'browser', 'system', 'security', 'unknown'):
            with patch('monitor.process_advice.describe_process', return_value={'level': level}):
                self.assertFalse(termination_allowed('app.exe', 'J:/app.exe'))
                self.assertFalse(termination_allowed('app.exe', 'J:/app.exe', app=True))
        with patch('monitor.process_advice.describe_process', return_value={'level': 'review'}):
            self.assertTrue(termination_allowed('app.exe', 'J:/app.exe'))
            self.assertFalse(termination_allowed('app.exe', 'J:/app.exe', app=True))
