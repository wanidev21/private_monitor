"""접근 불가 프로세스를 즉시 건너뛰는 Windows 조회 (전체 시스템 반복 조회 없음)."""
import ctypes
from ctypes import wintypes


class Memory(ctypes.Structure):
    _fields_=[('cb',wintypes.DWORD),('faults',wintypes.DWORD),
              ('peak_rss',ctypes.c_size_t),('rss',ctypes.c_size_t),
              ('peak_paged',ctypes.c_size_t),('paged',ctypes.c_size_t),
              ('peak_nonpaged',ctypes.c_size_t),('nonpaged',ctypes.c_size_t),
              ('pagefile',ctypes.c_size_t),('peak_pagefile',ctypes.c_size_t),('private',ctypes.c_size_t)]


class NativeReader:
    def __init__(self):
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        self.open=k.OpenProcess
        self.open.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
        self.open.restype=wintypes.HANDLE
        self.close=k.CloseHandle
        self.close.argtypes=[wintypes.HANDLE]
        self.close.restype=wintypes.BOOL
        self.times=k.GetProcessTimes
        self.times.argtypes=[wintypes.HANDLE]+[ctypes.POINTER(wintypes.FILETIME)]*4
        self.times.restype=wintypes.BOOL
        self.image=k.QueryFullProcessImageNameW
        self.image.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)]
        self.image.restype=wintypes.BOOL
        self.memory=ctypes.WinDLL('psapi',use_last_error=True).GetProcessMemoryInfo
        self.memory.argtypes=[wintypes.HANDLE,ctypes.POINTER(Memory),wintypes.DWORD]
        self.memory.restype=wintypes.BOOL

    def read(self,pid):
        handle=self.open(0x1000 | 0x10,False,pid)
        if not handle:
            return None
        try:
            created,exited,kernel,user=(wintypes.FILETIME() for _ in range(4))
            if not self.times(handle,ctypes.byref(created),ctypes.byref(exited),ctypes.byref(kernel),ctypes.byref(user)):
                return None
            def ticks(value):
                return (value.dwHighDateTime << 32) | value.dwLowDateTime
            buffer=ctypes.create_unicode_buffer(32768)
            size=wintypes.DWORD(len(buffer))
            mem=Memory(); mem.cb=ctypes.sizeof(mem)
            if not self.image(handle,0,buffer,ctypes.byref(size)) or not self.memory(handle,ctypes.byref(mem),mem.cb):
                return None
            return buffer.value, ticks(created)/10000000-11644473600, (ticks(kernel)+ticks(user))/10000000, mem.rss
        finally:
            self.close(handle)
