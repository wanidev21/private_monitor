import csv
import ctypes
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

from monitor import gpu_generic as gpu
from monitor import display
from monitor.config import DEFAULTS
from monitor.logger import MetricsLogger
from tests.test_display import sample_data


def adapter(name="AMD", memory=8, vendor=0x1002, low=1):
    return gpu.Adapter(f"{vendor:04x}:1234:{name}", name, vendor, gpu.Luid(low, 0),
                       low, memory * gpu.GB, 2, (0,))


class FakeBackend:
    def __init__(self, adapters=()):
        self.adapters = list(adapters)
        self.errors = []
        self.closed = False
        self.fail = False

    def read(self, item):
        if self.fail:
            raise OSError("device removed")
        return {"name": item.name, "percent": 12.5, "temp": None,
                "vram_used_gb": 1.0, "vram_total_gb": item.dedicated_bytes / gpu.GB}

    def close(self):
        self.closed = True


class GenericMathTest(unittest.TestCase):
    def test_enumeration_filters_software_and_empty_nodes_and_closes_handles(self):
        backend = gpu.Backend.__new__(gpu.Backend)
        backend.adapters, backend.errors = [], []
        closed = []
        backend._close_handle = closed.append

        def enum(pointer):
            query = ctypes.cast(pointer, ctypes.POINTER(gpu.EnumAdapters)).contents
            query.count = 3
            if query.adapters:
                for i in range(3):
                    query.adapters[i] = gpu.AdapterInfo(i + 1, gpu.Luid(i + 1, 0), 1, 0)
            return 0

        def open_adapter(pointer):
            query = ctypes.cast(pointer, ctypes.POINTER(gpu.OpenAdapter)).contents
            query.handle = 100 + query.luid.low
            return 0

        backend.api = mock.Mock(D3DKMTEnumAdapters2=enum, D3DKMTOpenAdapterFromLuid=open_adapter)

        def info(handle, kind, data):
            if kind == 31:
                data[1], data[2] = (0x1414 if handle == 101 else 0x1002), 123
            elif kind == 8:
                data.value = "AMD"
            elif kind == 3:
                data[0] = 8 * gpu.GB
            return data

        def stats(luid, kind, index=0):
            result = bytearray(776)
            if kind == 0:
                struct.pack_into("<II", result, 0, 2, 0 if luid.low == 2 else 1)
            else:
                struct.pack_into("<I", result, 40, index)  # shared segment excluded
            return result

        backend._info, backend._stats = info, stats
        with mock.patch.object(gpu, "_dxgi_descriptions", return_value={}):
            backend._enumerate()
        self.assertEqual(len(backend.adapters), 1)
        self.assertEqual(backend.adapters[0].segments, (0,))
        self.assertCountEqual(closed, [1, 2, 3, 101, 102])
        backend.close()
        self.assertIn(103, closed)

    def test_busiest_node_not_sum(self):
        self.assertEqual(gpu.utilization((0, 0), (5_000_000, 8_000_000), 1), 80)

    def test_elapsed_time_and_rounding(self):
        self.assertEqual(gpu.utilization((10,), (2_469_010,), 2), 12.3)

    def test_initial_reset_topology_and_zero_elapsed(self):
        for prev, cur, elapsed in [(None, (10,), 1), ((20,), (10,), 1),
                                   ((1,), (2,), 0), ((1,), (2, 3), 1), ((), (), 1)]:
            self.assertEqual(gpu.utilization(prev, cur, elapsed), 0)
        self.assertEqual(gpu.utilization((0,), (30_000_000,), 1), 100)

    def test_temperature_units_and_unavailable(self):
        self.assertEqual(gpu.temperature(654), 65.4)
        for raw in (0, 0xffffffff, 3000):
            self.assertIsNone(gpu.temperature(raw))

    def test_sdk_abi(self):
        self.assertEqual(ctypes.sizeof(gpu.Statistics), 0x328)
        self.assertEqual(gpu.Statistics.result.offset, 24)
        self.assertEqual(gpu.Statistics.index.offset, 0x320)
        self.assertEqual(gpu.PerfData.temperature.offset, 56)
        self.assertEqual(ctypes.sizeof(gpu.PerfData), 64)
        self.assertEqual(ctypes.sizeof(gpu.DxgiDesc), 312)
        self.assertEqual(ctypes.sizeof(gpu.NodeMetadata), 80)

    def test_only_selected_3d_node_is_sampled(self):
        backend = gpu.Backend.__new__(gpu.Backend)
        backend._stats = mock.Mock(return_value=bytes(776))
        backend._info = mock.Mock(return_value=gpu.PerfData())
        a = adapter()
        a.node_ordinals = (1,)
        backend.read(a)
        self.assertEqual(backend._stats.call_args_list,
                         [mock.call(a.luid, 5, 1), mock.call(a.luid, 3, 0)])

    def test_backend_read_with_fake_kernel(self):
        backend = gpu.Backend.__new__(gpu.Backend)
        a = adapter()
        running = [1_000_000, 2_000_000]

        def stats(luid, kind, index=0):
            result = bytearray(776)
            struct.pack_into("<Q", result, 0 if kind == 5 else 16,
                             running[index] if kind == 5 else gpu.GB)
            return result

        backend._stats = stats
        backend._info = mock.Mock(return_value=gpu.PerfData(temperature=645))
        with mock.patch.object(gpu.time, "perf_counter", side_effect=[10, 12]):
            first = backend.read(a)
            running[:] = [11_000_000, 18_000_000]
            second = backend.read(a)
        self.assertEqual(first["percent"], 0)
        self.assertEqual(second["percent"], 80)
        self.assertEqual(second["vram_used_gb"], 1)
        self.assertEqual(second["temp"], 64.5)

    def test_optional_temperature_failure_is_cached(self):
        backend = gpu.Backend.__new__(gpu.Backend)
        backend._stats = mock.Mock(return_value=bytes(776))
        backend._info = mock.Mock(side_effect=OSError("not supported"))
        a = adapter()
        self.assertIsNone(backend.read(a)["temp"])
        self.assertIsNone(backend.read(a)["temp"])
        backend._info.assert_called_once()

    def test_descriptor_does_not_persist_luid(self):
        a = adapter()
        before = a.descriptor()
        a.luid = gpu.Luid(900, 2)
        self.assertEqual(a.descriptor(), before)
        self.assertEqual(before["vendor"], "AMD")


class MissingTemperatureTest(unittest.TestCase):
    def test_all_display_paths(self):
        data = sample_data()
        data["gpu"]["temp"] = None
        face, _ = display.icon_face("gpu_temp", data, DEFAULTS["ui_theme"])
        self.assertEqual(face.text, "--")
        self.assertEqual(display.text_design_parts("gpu_temp", data)[1], "--")
        self.assertIn("23%", display.popup_texts("gpu", data)[0])
        self.assertIn("--°C", display.popup_texts("gpu", data)[0])
        self.assertIn("정보 없음", display.icon_tooltip("gpu_temp", data))
        self.assertIn("23%", display.icon_tooltip("gpu", data))
        text = display.build_circle_tooltip(data, ["gpu", "gpu_temp"])
        self.assertNotIn("None", text)
        self.assertIn("--°C", text)

    def test_csv_keeps_usage_and_blanks_temperature(self):
        data = sample_data()
        data["gpu"]["temp"] = None
        with tempfile.TemporaryDirectory() as folder:
            logger = MetricsLogger(None, log_dir=folder)
            logger.add_sample(data)
            logger.flush()
            path = os.path.join(folder, next(f for f in os.listdir(folder) if f.endswith(".csv")))
            with open(path, encoding="utf-8", newline="") as stream:
                row = next(csv.DictReader(stream))
            self.assertEqual(row["gpu_temp"], "")
            self.assertEqual(row["gpu_pct"], "23.0")


class EnumerationSmokeTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "WDDM requires Windows")
    def test_real_enumeration_types_only(self):
        adapters = gpu.enumerate_gpus()
        if not adapters:
            self.skipTest("No WDDM GPU available")
        for a in adapters:
            for key in ("id", "name", "vendor", "luid", "source"):
                self.assertIsInstance(a[key], str)
            self.assertIsInstance(a["vendor_id"], int)
            self.assertIsInstance(a["dedicated_vram_gb"], (int, float))

