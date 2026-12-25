"""사용자 Temp의 오래된 .tmp/.temp 파일만 선택 삭제. 폴더·캐시 전체 삭제 금지."""
import os
from pathlib import Path
import secrets
import stat
import threading
import time


def fingerprint(info):
    # Windows에서 stat/fstat의 ctime 해석이 다를 수 있어 파일 ID·크기·수정 시각을 사용.
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def is_link(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


def remove_exact(path, expected, root):
    """Windows는 열린 파일 핸들의 실제 경로/신원을 검증한 뒤 그 핸들로 삭제한다."""
    if os.name != 'nt':
        if fingerprint(path.stat(follow_symlinks=False)) != expected or is_link(path):
            raise ValueError('파일이 변경되었습니다')
        path.unlink()
        return
    import ctypes
    from ctypes import wintypes
    import msvcrt
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    handle = create(str(path), 0x10000 | 0x80, 1 | 2, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    fd = None
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY)
        final = kernel.GetFinalPathNameByHandleW
        final.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
        final.restype = wintypes.DWORD
        buffer = ctypes.create_unicode_buffer(32768)
        length = final(handle, buffer, len(buffer), 0)
        if not length or length >= len(buffer):
            raise ValueError('실제 파일 경로를 확인하지 못했습니다')
        actual = buffer.value.removeprefix('\\\\?\\')
        if (os.path.normcase(actual) != os.path.normcase(str(path))
                or not Path(actual).is_relative_to(root)
                or fingerprint(os.fstat(fd)) != expected):
            raise ValueError('파일 경로 또는 내용이 변경되었습니다')
        class Disposition(ctypes.Structure):
            _fields_ = [('delete', wintypes.BOOL)]
        delete = kernel.SetFileInformationByHandle
        delete.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        delete.restype = wintypes.BOOL
        info = Disposition(True)
        if not delete(handle, 4, ctypes.byref(info), ctypes.sizeof(info)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        if fd is not None:
            os.close(fd)
        else:
            close(handle)


class CleanupInventory:
    def __init__(self, root=None):
        self.root = Path(root) if root else Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'AppData/Local'))) / 'Temp'
        self.root = self.root.absolute()
        self.lock = threading.Lock()
        self.candidates = {}

    def safe_path(self, path):
        if not path.is_relative_to(self.root):
            return False
        current = path
        while True:
            if is_link(current):
                return False
            if current == self.root:
                break
            current = current.parent
        return True

    def scan(self):
        with self.lock:
            self.candidates = {}
            rows, visited, limited = [], 0, False
            started = time.monotonic()
            if not self.root.is_dir() or not self.safe_path(self.root):
                return {'files': [], 'limited': False, 'root': str(self.root)}
            stack = [self.root]
            while stack:
                directory = stack.pop()
                if not self.safe_path(directory):
                    continue
                try:
                    with os.scandir(directory) as entries:
                        for entry in entries:
                            visited += 1
                            if visited > 10000 or len(rows) >= 300 or time.monotonic()-started > 3:
                                limited = True
                                break
                            path = Path(entry.path)
                            try:
                                if not self.safe_path(path):
                                    continue
                                if entry.is_dir(follow_symlinks=False):
                                    stack.append(path)
                                    continue
                                # Windows의 DirEntry.stat은 파일 ID가 0일 수 있으므로 Path.stat 사용.
                                info = path.stat(follow_symlinks=False)
                                if (not stat.S_ISREG(info.st_mode) or path.suffix.lower() not in {'.tmp','.temp'}
                                        or max(info.st_mtime, info.st_atime) > time.time()-7*86400):
                                    continue
                                key = secrets.token_hex(16)
                                self.candidates[key] = (path, fingerprint(info), time.monotonic())
                                rows.append({'id':key, 'path':str(path), 'bytes':info.st_size, 'modified':info.st_mtime,
                                             'reason':'수정·접근 시각이 7일 이상 지난 임시 파일 (불필요 여부는 직접 확인 필요)'})
                            except OSError:
                                continue
                except OSError:
                    continue
                if limited:
                    break
            return {'files':rows, 'limited':limited, 'root':str(self.root)}

    def delete(self, ids):
        if not isinstance(ids, list) or not 1 <= len(ids) <= 300 or any(not isinstance(i,str) for i in ids):
            raise ValueError('선택 항목 형식 오류')
        with self.lock:
            results = []
            for key in dict.fromkeys(ids):
                candidate = self.candidates.pop(key, None)
                if candidate is None:
                    results.append({'id':key,'ok':False,'message':'목록을 다시 검사하세요'})
                    continue
                path, expected, scanned = candidate
                try:
                    if time.monotonic()-scanned > 600 or not self.safe_path(path):
                        raise ValueError('검사 결과가 만료되었거나 경로가 변경되었습니다')
                    if fingerprint(path.stat(follow_symlinks=False)) != expected:
                        raise ValueError('검사 후 파일이 변경되었습니다')
                    remove_exact(path, expected, self.root)
                    results.append({'id':key,'ok':True,'message':str(path),'bytes':expected[2]})
                except (OSError, ValueError) as e:
                    results.append({'id':key,'ok':False,'message':f'{path}: {e}'})
            return {'results':results, 'deleted_bytes':sum(r.get('bytes',0) for r in results if r['ok'])}
