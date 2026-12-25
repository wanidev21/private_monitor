import unittest
from unittest.mock import patch, MagicMock

from monitor.processes import ProcessInventory


class ProcessTest(unittest.TestCase):
    def process(self, pid, created, ticks):
        p = MagicMock(pid=pid)
        p.create_time.return_value = created
        p.cpu_times.return_value = MagicMock(user=ticks, system=0)
        p.name.return_value = 'app.exe'
        p.exe.return_value = 'C:/app.exe'
        p.username.return_value = 'user'
        p.memory_info.return_value = MagicMock(rss=1048576)
        p.ppid.return_value = 1
        return p

    @patch('monitor.processes.psutil.cpu_count', return_value=2)
    @patch('monitor.processes.time.monotonic', side_effect=[10, 12, 14])
    def test_cpu_delta_and_pid_reuse(self, clock, cores):
        inventory = ProcessInventory(native=False)
        with patch('monitor.processes.psutil.process_iter', return_value=[self.process(10, 1, 2)]):
            self.assertIsNone(inventory.snapshot()['groups'][0]['cpu'])
        with patch('monitor.processes.psutil.process_iter', return_value=[self.process(10, 1, 3)]):
            self.assertEqual(inventory.snapshot()['groups'][0]['cpu'], 25)
        with patch('monitor.processes.psutil.process_iter', return_value=[self.process(10, 2, 10)]):
            self.assertIsNone(inventory.snapshot()['groups'][0]['cpu'])

    def test_groups_share_executable(self):
        with patch('monitor.processes.psutil.process_iter', return_value=[self.process(10, 1, 0), self.process(11, 1, 0)]):
            group = ProcessInventory(native=False).snapshot()['groups'][0]
            self.assertEqual(len(group['processes']), 2)
            self.assertEqual(group['ram_mb'], 2)

    def test_terminate_checks_creation_time(self):
        p=self.process(123, 2, 0)
        with patch('monitor.processes.psutil.Process',return_value=p):
            with self.assertRaises(ValueError):
                ProcessInventory(native=False).terminate(123,1)
            p.terminate.assert_not_called()

    def test_browser_and_system_processes_are_protected(self):
        p=self.process(123, 1, 0)
        p.name.return_value='chrome.exe'
        p.parents.return_value=[]
        with patch('monitor.processes.psutil.Process',return_value=p):
            with self.assertRaises(ValueError):
                ProcessInventory(native=False).terminate(123,1)
            p.terminate.assert_not_called()

    def test_other_drive_app_can_be_explicitly_terminated(self):
        p=self.process(123,1,0)
        p.exe.return_value=r'J:\Apps\example.exe'
        p.parents.return_value=[]
        with patch('monitor.processes.psutil.Process',return_value=p):
            result=ProcessInventory(native=False).terminate(123,1)
            p.terminate.assert_called_once()
            self.assertIn('message',result)

    def test_advice_protected_levels_are_enforced_on_live_process(self):
        paths = [r'C:\Program Files\Mozilla Firefox\firefox.exe',
                 r'C:\Program Files\NVIDIA Corporation\nvcontainer.exe',
                 r'C:\Program Files\Fortinet\FortiClient\FortiTray.exe',
                 r'C:\Windows\System32\example.exe']
        for path in paths:
            p = self.process(123, 1, 0)
            p.exe.return_value = path
            p.name.return_value = path.rsplit('\\', 1)[-1]
            p.parents.return_value = []
            with patch('monitor.processes.psutil.Process', return_value=p):
                with self.assertRaises(ValueError, msg=path):
                    ProcessInventory(native=False).terminate(123, 1)
            p.terminate.assert_not_called()

    def test_snapshot_exposes_shared_termination_policy(self):
        p = self.process(123, 1, 0)
        p.exe.return_value = r'C:\Program Files\NVIDIA Corporation\nvcontainer.exe'
        with patch('monitor.processes.psutil.process_iter', return_value=[p]):
            group = ProcessInventory(native=False).snapshot()['groups'][0]
        self.assertEqual(group['advice']['level'], 'keep')
        self.assertFalse(group['advice']['can_terminate'])
