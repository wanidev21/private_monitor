"""단일 인스턴스 + 다시 실행 시 기존 인스턴스 교체.

이미 실행 중일 때 다시 실행하면(바로가기 더블클릭) 기존 인스턴스에 재시작 이벤트를 보내
종료시키고, 뮤텍스가 풀리면 새 인스턴스가 이어받는다. 오버레이가 사라지는 등 상태가
이상할 때 더블클릭 한 번으로 복구하기 위한 장치다.
"""
import ctypes
import ctypes.wintypes as wt
import logging
import os
import threading
import time

log = logging.getLogger(__name__)

MUTEX_NAME = "Local\\PCMonitor_SingleInstance"
RESTART_EVENT_NAME = "Local\\PCMonitor_Restart"
TAKEOVER_TIMEOUT_SEC = 15.0
FORCE_EXIT_SEC = 6.0

_ERROR_ALREADY_EXISTS = 183
_EVENT_MODIFY_STATE = 0x0002
_INFINITE = 0xFFFFFFFF
_WAIT_OBJECT_0 = 0

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.restype = wt.HANDLE
_k32.CreateMutexW.argtypes = (ctypes.c_void_p, wt.BOOL, wt.LPCWSTR)
_k32.CreateEventW.restype = wt.HANDLE
_k32.CreateEventW.argtypes = (ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR)
_k32.OpenEventW.restype = wt.HANDLE
_k32.OpenEventW.argtypes = (wt.DWORD, wt.BOOL, wt.LPCWSTR)
_k32.SetEvent.restype = wt.BOOL
_k32.SetEvent.argtypes = (wt.HANDLE,)
_k32.WaitForSingleObject.restype = wt.DWORD
_k32.WaitForSingleObject.argtypes = (wt.HANDLE, wt.DWORD)
_k32.CloseHandle.restype = wt.BOOL
_k32.CloseHandle.argtypes = (wt.HANDLE,)


def _try_create_mutex(name: str):
    """뮤텍스를 새로 만들었으면 핸들, 이미 있으면 None (열린 핸들은 닫는다 — 안 닫으면 객체가 계속 남음)."""
    handle = _k32.CreateMutexW(None, False, name)
    if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
        if handle:
            _k32.CloseHandle(handle)
        return None
    return handle


def request_restart(event_name: str = RESTART_EVENT_NAME) -> bool:
    """실행 중인 인스턴스에 종료 요청. 이벤트가 없으면(구버전 등) False."""
    ev = _k32.OpenEventW(_EVENT_MODIFY_STATE, False, event_name)
    if not ev:
        return False
    try:
        return bool(_k32.SetEvent(ev))
    finally:
        _k32.CloseHandle(ev)


def acquire(mutex_name: str = MUTEX_NAME, event_name: str = RESTART_EVENT_NAME,
            timeout: float = TAKEOVER_TIMEOUT_SEC):
    """단일 인스턴스 뮤텍스 획득. 이미 실행 중이면 종료를 요청하고 timeout까지 기다린다.

    반환된 핸들은 프로세스 종료까지 유지해야 한다. 이어받지 못하면 None.
    """
    handle = _try_create_mutex(mutex_name)
    if handle:
        return handle
    signalled = request_restart(event_name)
    log.info("already running; restart requested=%s", signalled)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        time.sleep(0.2)
        handle = _try_create_mutex(mutex_name)
        if handle:
            log.info("took over from previous instance")
            return handle
    return None


def listen_for_restart(on_request, event_name: str = RESTART_EVENT_NAME,
                       force_exit_sec: float | None = FORCE_EXIT_SEC):
    """재시작 요청을 기다리는 daemon 스레드 시작. 요청이 오면 on_request() 호출.

    force_exit_sec 안에 프로세스가 끝나지 않으면(메인 스레드 멈춤 등) os._exit로 강제 종료.
    반환: 이벤트 핸들 (테스트에서 닫기용) 또는 None.
    """
    ev = _k32.CreateEventW(None, False, False, event_name)  # 자동 리셋
    if not ev:
        log.warning("cannot create restart event (error %d)", ctypes.get_last_error())
        return None

    def wait():
        if _k32.WaitForSingleObject(ev, _INFINITE) != _WAIT_OBJECT_0:
            return
        log.info("restart requested by new instance; exiting")
        if force_exit_sec is not None:
            timer = threading.Timer(force_exit_sec, lambda: os._exit(0))
            timer.daemon = True
            timer.start()
        try:
            on_request()
        except Exception:
            log.exception("restart handler failed")

    threading.Thread(target=wait, name="restart-listener", daemon=True).start()
    return ev


def close_handle(handle) -> None:
    if handle:
        _k32.CloseHandle(handle)
