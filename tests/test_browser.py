import unittest
from unittest.mock import patch
from monitor.browser import BrowserBridge


class BrowserTest(unittest.TestCase):
    def setUp(self):
        self.bridge=BrowserBridge()
        self.bridge.receive({'tabs':[{'id':1,'url':'https://example.com','title':'A'}]})

    def test_navigation_rejects_old_target(self):
        with self.assertRaises(ValueError):
            self.bridge.enqueue({'id':1,'url':'https://other.com','action':'close'})

    def test_command_only_once(self):
        self.bridge.enqueue({'id':1,'url':'https://example.com','action':'close'})
        self.assertEqual(len(self.bridge.take()),1)
        self.assertEqual(self.bridge.take(),[])

    def test_active_discard_blocked(self):
        self.bridge.tabs[0]['active']=True
        with self.assertRaises(ValueError):
            self.bridge.enqueue({'id':1,'url':'https://example.com','action':'discard'})

    def test_stale_bridge_rejected(self):
        self.bridge.updated=0
        with self.assertRaises(ValueError):
            self.bridge.enqueue({'id':1,'url':'https://example.com','action':'close'})

    def test_expired_commands_dropped(self):
        self.bridge.enqueue({'id':1,'url':'https://example.com','action':'close'})
        with patch('monitor.browser.time.time',return_value=10**12):
            self.assertEqual(self.bridge.take(),[])
