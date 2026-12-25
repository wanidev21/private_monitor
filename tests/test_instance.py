import threading
import unittest
import uuid

from monitor import instance


class InstanceTest(unittest.TestCase):
    def setUp(self):
        tag = uuid.uuid4().hex
        self.mutex = f"Local\\PCMonitorTest_Mutex_{tag}"
        self.event = f"Local\\PCMonitorTest_Restart_{tag}"
        self.handles = []

    def tearDown(self):
        for h in self.handles:
            instance.close_handle(h)

    def test_first_acquire_succeeds(self):
        h = instance.acquire(self.mutex, self.event, timeout=0.5)
        self.assertTrue(h)
        self.handles.append(h)

    def test_no_listener_gives_up_after_timeout(self):
        self.handles.append(instance.acquire(self.mutex, self.event, timeout=0.5))
        self.assertFalse(instance.request_restart(self.event))
        self.assertIsNone(instance.acquire(self.mutex, self.event, timeout=0.5))

    def test_second_instance_takes_over(self):
        first = instance.acquire(self.mutex, self.event, timeout=0.5)
        requested = threading.Event()

        def on_request():
            requested.set()
            instance.close_handle(first)  # 기존 인스턴스 종료 = 뮤텍스 해제

        ev = instance.listen_for_restart(on_request, self.event, force_exit_sec=None)
        self.handles.append(ev)
        second = instance.acquire(self.mutex, self.event, timeout=5)
        self.assertTrue(requested.is_set())
        self.assertTrue(second)
        self.handles.append(second)


if __name__ == "__main__":
    unittest.main()
