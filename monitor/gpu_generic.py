"""Low-cost, vendor-neutral WDDM telemetry (no process/PDH enumeration).

Windows SDK 10.0.26100 d3dkmthk.h ABI, 64-bit Windows. Handles and topology
are cached; each sample queries only this adapter's nodes and local segments.
Utilization is the busiest engine (max over all nodes), like Task Manager's GPU
column. Measured on an RTX 2060 (14 nodes): matches Task Manager within ~1 point,
while the 3D node alone missed decode/copy load (e.g. 8% vs 46%). Cost ~5 ms per
sample there; NVIDIA uses NVML by default, so this path runs only for other GPUs.
"""
import ctypes as C
from dataclasses import dataclass
import struct
import time
import uuid

U32, U64 = C.c_uint32, C.c_uint64
GB = 1024 ** 3


class Luid(C.Structure):
    _fields_ = [("low", U32), ("high", C.c_int32)]

    def __str__(self):
        return f"{self.high & 0xffffffff:08x}:{self.low:08x}"


class AdapterInfo(C.Structure):
    _fields_ = [("handle", U32), ("luid", Luid), ("sources", U32), ("precise", U32)]


class EnumAdapters(C.Structure):
    _fields_ = [("count", U32), ("adapters", C.POINTER(AdapterInfo))]


class OpenAdapter(C.Structure):
    _fields_ = [("luid", Luid), ("handle", U32)]


class QueryInfo(C.Structure):
    _fields_ = [("handle", U32), ("kind", U32), ("data", C.c_void_p), ("size", U32)]


class PerfData(C.Structure):
    _fields_ = [("physical", U32), ("memory_frequency", U64),
                ("max_memory_frequency", U64), ("oc_memory_frequency", U64),
                ("memory_bandwidth", U64), ("pcie_bandwidth", U64),
                ("fan", U32), ("power", U32), ("temperature", U32),
                ("power_override", C.c_ubyte)]


class NodeMetadata(C.Structure):
    _fields_ = [("ordinal", U32), ("engine_type", U32),
                ("name", C.c_wchar * 32), ("flags", U32),
                ("gpu_mmu", C.c_ubyte), ("io_mmu", C.c_ubyte)]


class Statistics(C.Structure):
    # SDK result union is 0x308 bytes, 8-byte aligned; only documented prefixes
    # are read below. Query selector follows the COMPLETE union, never a prefix.
    _fields_ = [("kind", U32), ("luid", Luid), ("process", C.c_void_p),
                ("result", U64 * 97), ("index", U32)]


class DxgiDesc(C.Structure):
    _fields_ = [("name", C.c_wchar * 128), ("vendor", U32), ("device", U32),
                ("subsystem", U32), ("revision", U32), ("dedicated", C.c_size_t),
                ("system", C.c_size_t), ("shared", C.c_size_t),
                ("luid", Luid), ("flags", U32)]


def _com_method(pointer, index, result, *args):
    address = C.cast(pointer, C.POINTER(C.POINTER(C.c_void_p)))[0][index]
    fn = C.WINFUNCTYPE(result, C.c_void_p, *args)(address)
    fn.argtypes = [C.c_void_p, *args]
    fn.restype = result
    return fn


def _dxgi_descriptions():
    """DXGI dedicated capacity and friendly name, matched by boot-local LUID."""
    dll = C.WinDLL("dxgi", use_last_error=True)
    create = dll.CreateDXGIFactory1
    create.argtypes = [C.c_void_p, C.POINTER(C.c_void_p)]
    create.restype = C.c_int32
    iid = (C.c_ubyte * 16).from_buffer_copy(uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le)
    factory = C.c_void_p()
    Backend._check(create(iid, C.byref(factory)))
    result = {}
    try:
        enum = _com_method(factory, 12, C.c_int32, U32, C.POINTER(C.c_void_p))
        index = 0
        while True:
            adapter = C.c_void_p()
            status = enum(factory, index, C.byref(adapter))
            if status & 0xffffffff == 0x887a0002:  # DXGI_ERROR_NOT_FOUND
                break
            Backend._check(status)
            try:
                desc = DxgiDesc()
                Backend._check(_com_method(adapter, 10, C.c_int32, C.POINTER(DxgiDesc))(
                    adapter, C.byref(desc)))
                result[str(desc.luid)] = desc
            finally:
                _com_method(adapter, 2, U32)(adapter)
            index += 1
    finally:
        _com_method(factory, 2, U32)(factory)
    return result


def utilization(previous, current, elapsed):
    """Cumulative WDDM running times (100 ns) -> busiest-node %, reset safe."""
    if previous is None or elapsed <= 0 or len(previous) != len(current):
        return 0.0
    return round(min(100.0, max((max(0, b - a) / (elapsed * 100_000)
                               for a, b in zip(previous, current)), default=0)), 1)


def temperature(raw):
    # 0 means unavailable on several drivers; never invent a valid temperature.
    return round(raw / 10, 1) if 0 < raw <= 2000 else None


@dataclass
class Adapter:
    id: str
    name: str
    vendor_id: int
    luid: Luid
    handle: int
    dedicated_bytes: int
    nodes: int
    segments: tuple
    node_ordinals: tuple = ()
    previous: tuple | None = None
    sampled_at: float | None = None
    temp_supported: bool = True

    def descriptor(self):
        return {"id": self.id, "name": self.name,
                "vendor": {0x10de: "NVIDIA", 0x1002: "AMD", 0x8086: "Intel"}.get(
                    self.vendor_id, f"0x{self.vendor_id:04x}"),
                "source": "generic", "dedicated_vram_gb": round(self.dedicated_bytes / GB, 1)}


class Backend:
    """Owned by the collector thread. close() also works after partial startup."""

    def __init__(self):
        if C.sizeof(C.c_void_p) != 8:
            raise OSError("D3DKMT telemetry requires 64-bit Python")
        self.api = C.WinDLL("gdi32", use_last_error=True)
        for name, arg in [("D3DKMTEnumAdapters2", EnumAdapters),
                          ("D3DKMTOpenAdapterFromLuid", OpenAdapter),
                          ("D3DKMTCloseAdapter", U32),
                          ("D3DKMTQueryAdapterInfo", QueryInfo),
                          ("D3DKMTQueryStatistics", Statistics)]:
            fn = getattr(self.api, name)
            fn.argtypes = [C.POINTER(arg)]
            fn.restype = C.c_int32
        self.adapters = []
        self.errors = []
        try:
            self._enumerate()
        except Exception:
            self.close()
            raise

    @staticmethod
    def _check(status):
        if status < 0:
            raise OSError(f"D3DKMT status 0x{status & 0xffffffff:08x}")

    def _info(self, handle, kind, data):
        query = QueryInfo(handle, kind, C.addressof(data), C.sizeof(data))
        self._check(self.api.D3DKMTQueryAdapterInfo(C.byref(query)))
        return data

    def _stats(self, luid, kind, index=0):
        query = Statistics(kind=kind, luid=luid, index=index)
        self._check(self.api.D3DKMTQueryStatistics(C.byref(query)))
        return bytes(query.result)

    def _close_handle(self, handle):
        value = U32(handle)
        self.api.D3DKMTCloseAdapter(C.byref(value))

    def _enumerate(self):
        descriptions = _dxgi_descriptions()
        query = EnumAdapters()
        self._check(self.api.D3DKMTEnumAdapters2(C.byref(query)))
        if not query.count:
            return
        entries = (AdapterInfo * query.count)()
        query.adapters = entries
        try:
            self._check(self.api.D3DKMTEnumAdapters2(C.byref(query)))
            for entry in entries[:query.count]:
                opened = OpenAdapter(luid=entry.luid)
                try:
                    # Keep a separately owned handle; EnumAdapters2 also opens
                    # handles, all of which are released in the outer finally.
                    self._check(self.api.D3DKMTOpenAdapterFromLuid(C.byref(opened)))
                    ids = self._info(opened.handle, 31, (U32 * 7)())
                    vendor, device = ids[1], ids[2]
                    if vendor == 0x1414:
                        continue
                    registry = self._info(opened.handle, 8, C.create_unicode_buffer(260 * 4))
                    name = registry.value
                    if "Microsoft Basic" in name:
                        continue
                    sizes = self._info(opened.handle, 3, (U64 * 3)())
                    desc = descriptions.get(str(entry.luid))
                    if desc is not None and desc.flags & 2:  # DXGI_ADAPTER_FLAG_SOFTWARE
                        continue
                    dedicated = desc.dedicated if desc is not None else sizes[0]
                    if desc is not None:
                        name = desc.name
                    stats = self._stats(entry.luid, 0)
                    segment_count, node_count = struct.unpack_from("<II", stats)
                    if not node_count or not (sizes[0] or sizes[2]):
                        continue
                    local = []
                    for i in range(segment_count):
                        segment = self._stats(entry.luid, 3, i)
                        # Aperture at byte 40: first 3 uint64 + MEMORY (16).
                        if not struct.unpack_from("<I", segment, 40)[0]:
                            local.append(i)
                    self.adapters.append(Adapter(f"{vendor:04x}:{device:04x}:{name}", name,
                                                 vendor, entry.luid, opened.handle,
                                                 dedicated, node_count, tuple(local)))
                    opened.handle = 0  # ownership transferred
                except OSError as error:
                    self.errors.append(f"{entry.luid}: {error}")
                finally:
                    if opened.handle:
                        self._close_handle(opened.handle)
        finally:
            for entry in entries:
                if entry.handle:
                    self._close_handle(entry.handle)

    def read(self, adapter):
        now = time.perf_counter()
        running = tuple(struct.unpack_from("<q", self._stats(adapter.luid, 5, i))[0]
                        for i in (adapter.node_ordinals or range(adapter.nodes)))
        percent = utilization(adapter.previous, running,
                              now - adapter.sampled_at if adapter.sampled_at is not None else 0)
        used = sum(struct.unpack_from("<Q", self._stats(adapter.luid, 3, i), 16)[0]
                   for i in adapter.segments)
        temp = None
        if adapter.temp_supported:
            try:
                temp = temperature(self._info(adapter.handle, 62, PerfData()).temperature)
            except OSError:
                # Optional WDDM 2.4 feature; retry only after backend reconnect.
                adapter.temp_supported = False
        adapter.previous, adapter.sampled_at = running, now
        return {"name": adapter.name, "percent": percent, "temp": temp,
                "vram_used_gb": round(used / GB, 1),
                "vram_total_gb": round(adapter.dedicated_bytes / GB, 1)}

    def close(self):
        for adapter in self.adapters:
            self._close_handle(adapter.handle)
        self.adapters = []


def enumerate_gpus():
    """Read-only smoke/diagnostic API; caller owns no kernel handles."""
    backend = Backend()
    try:
        return [dict(a.descriptor(), luid=str(a.luid), vendor_id=a.vendor_id)
                for a in backend.adapters]
    finally:
        backend.close()
