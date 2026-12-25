import unittest
from unittest.mock import MagicMock, patch

import psutil
from monitor.app_actions import AppActions


class AppActionTest(unittest.TestCase):
    def setUp(self):
        self.processes={}
        self.current=MagicMock()
        self.current.username.return_value='user'
        self.current.parents.return_value=[]
        for pid in (101,102):
            p=MagicMock(pid=pid)
            p.create_time.return_value=1.0
            p.exe.return_value=r'C:\Apps\ChatGPT\ChatGPT.exe'
            p.username.return_value='user'
            p.is_running.return_value=True
            self.processes[pid]=p
        def process(pid=None):
            if pid is None:
                return self.current
            if pid not in self.processes:
                raise psutil.NoSuchProcess(pid)
            return self.processes[pid]
        self.patcher=patch('monitor.app_actions.psutil.Process',side_effect=process)
        self.patcher.start(); self.addCleanup(self.patcher.stop)
        self.closer=MagicMock(return_value=1)
        self.actions=AppActions(self.closer,wait_seconds=0)
        self.group={'name':'ChatGPT.exe','path':r'C:\Apps\ChatGPT\ChatGPT.exe',
                    'processes':[{'pid':101,'created':1.0},{'pid':102,'created':1.0}],
                    'advice':{'level':'optional','title':'ChatGPT'}}

    def register(self):
        return self.actions.register(self.group)['id']

    def test_normal_close_requests_all_members_without_terminating(self):
        result=self.actions.close(self.register())
        self.closer.assert_called_once_with({101:1.0,102:1.0})
        self.assertEqual(result['remaining'],2)
        self.assertTrue(result['force_available'])
        for p in self.processes.values():
            p.terminate.assert_not_called()

    def test_force_requires_prior_close_and_targets_original_members(self):
        with self.assertRaises(ValueError):
            self.actions.force('unknown')
        result=self.actions.close(self.register())
        for p in self.processes.values():
            p.terminate.side_effect=lambda p=p: setattr(p.is_running,'return_value',False)
        with patch('monitor.app_actions.psutil.wait_procs'):
            result=self.actions.force(result['operation_id'])
        self.assertEqual(result['remaining'],0)
        for p in self.processes.values():
            p.terminate.assert_called_once()

    def test_reused_pid_aborts_before_any_window_or_process_action(self):
        key=self.register()
        self.processes[102].create_time.return_value=2.0
        with self.assertRaises(ValueError):
            self.actions.close(key)
        self.closer.assert_not_called()
        self.processes[101].terminate.assert_not_called()

    def test_path_change_and_other_owner_are_rejected(self):
        key=self.register()
        self.processes[101].exe.return_value=r'C:\Other\app.exe'
        with self.assertRaises(ValueError):
            self.actions.close(key)
        self.processes[101].exe.return_value=self.group['path']
        self.processes[102].username.return_value='other'
        with self.assertRaises(ValueError):
            self.actions.close(key)
        self.closer.assert_not_called()

    def test_shared_runtime_and_protected_group_have_no_app_action(self):
        self.group['advice']={'level':'review','title':'앱 실행기'}
        self.group['name']='python.exe'
        target=self.actions.register(self.group)
        self.assertFalse(target['can_close'])
        with self.assertRaises(ValueError):
            self.actions.close(target['id'])

    def test_force_scope_does_not_expand_to_new_process(self):
        key=self.register()
        result=self.actions.close(key)
        self.group['processes'].append({'pid':103,'created':1.0})
        extra=MagicMock(pid=103)
        self.processes[103]=extra
        self.actions.register(self.group)
        with patch('monitor.app_actions.psutil.wait_procs'):
            self.actions.force(result['operation_id'])
        extra.terminate.assert_not_called()

    def test_complete_normal_exit_does_not_offer_force(self):
        def close(identities):
            for p in self.processes.values():
                p.is_running.return_value=False
            return 1
        self.closer.side_effect=close
        result=self.actions.close(self.register())
        self.assertEqual(result['remaining'],0)
        self.assertFalse(result['force_available'])

    def test_operation_cannot_be_replayed(self):
        result=self.actions.close(self.register())
        with patch('monitor.app_actions.psutil.wait_procs'):
            self.actions.force(result['operation_id'])
        with self.assertRaises(ValueError):
            self.actions.force(result['operation_id'])

    def test_codex_review_exception_is_removed(self):
        self.group.update(name='codex.exe', path=r'C:\Apps\Codex\codex.exe',
                          advice={'level': 'review', 'title': 'Codex'})
        target = self.actions.register(self.group)
        self.assertFalse(target['can_close'])
        with self.assertRaises(ValueError):
            self.actions.close(target['id'])
        self.closer.assert_not_called()

    def test_protected_classification_cannot_be_overridden_by_optional_card(self):
        for name, path in [('firefox.exe', r'C:\Program Files\Mozilla Firefox\firefox.exe'),
                           ('nvcontainer.exe', r'C:\Program Files\NVIDIA Corporation\nvcontainer.exe')]:
            self.group.update(name=name, path=path, advice={'level': 'optional'})
            target = self.actions.register(self.group)
            self.assertFalse(target['can_close'])
            with self.assertRaises(ValueError):
                self.actions.close(target['id'])
        self.closer.assert_not_called()

    def test_close_and_force_recheck_live_protection_policy(self):
        key = self.register()
        with patch('monitor.app_actions.termination_allowed', return_value=False):
            with self.assertRaises(ValueError):
                self.actions.close(key)
        self.closer.assert_not_called()
        operation = self.actions.close(key)['operation_id']
        with patch('monitor.app_actions.termination_allowed', return_value=False):
            with self.assertRaises(ValueError):
                self.actions.force(operation)
        for p in self.processes.values():
            p.terminate.assert_not_called()
