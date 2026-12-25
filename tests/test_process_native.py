import os
import unittest
import psutil


@unittest.skipUnless(os.name=='nt','Windows 전용')
class NativeTest(unittest.TestCase):
    def test_own_process_identity_and_memory(self):
        from monitor.process_native import NativeReader
        path,created,ticks,rss=NativeReader().read(os.getpid())
        self.assertEqual(os.path.normcase(path),os.path.normcase(psutil.Process().exe()))
        self.assertAlmostEqual(created,psutil.Process().create_time(),places=4)
        self.assertGreaterEqual(ticks,0)
        self.assertGreater(rss,0)

    def test_missing_process_returns_none(self):
        from monitor.process_native import NativeReader
        self.assertIsNone(NativeReader().read(0xFFFFFFFC))
