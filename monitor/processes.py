"""화면에서 요청할 때만 갱신하는 프로세스 자원 목록."""
import os
import math
import threading
import time
from pathlib import Path

import psutil
from monitor.process_advice import describe_process
from monitor.app_actions import AppActions


class ProcessInventory:
    def __init__(self, native=True):
        self._lock = threading.Lock()
        self._previous = {}
        self._sample = None
        self.native = None
        self.apps = AppActions()
        if native and os.name == 'nt':
            from monitor.process_native import NativeReader
            self.native = NativeReader()

    def snapshot(self):
        with self._lock:
            now = time.monotonic()
            if self._sample and now - self._sample[0] < 2:
                return self._sample[1]
            rows, previous = [], {}
            cores = psutil.cpu_count() or 1
            for p in psutil.process_iter():
                try:
                    if self.native:
                        values = self.native.read(p.pid)
                        if values is None:
                            continue
                        path, created, ticks, rss = values
                    else:
                        with p.oneshot():
                            path = p.exe()
                            created = p.create_time()
                            times = p.cpu_times()
                            ticks = times.user + times.system
                            rss = p.memory_info().rss
                    key = (p.pid, created)
                    old = self._previous.get(key)
                    cpu = None if old is None else round(min(100, max(0, (ticks-old[0]) / (now-old[1]) / cores * 100)), 1)
                    previous[key] = (ticks, now)
                    rows.append({"pid": p.pid, "created": created, "name": os.path.basename(path) or p.name(),
                                 "path": path, "user": "",
                                 "ram_mb": round(rss / 1048576, 1),
                                 "cpu": cpu})
                except (psutil.Error, OSError):
                    continue
            self._previous = previous
            rows.sort(key=lambda row: row["ram_mb"], reverse=True)
            groups = {}
            for row in rows:
                key = row["path"].casefold() or f'{row["name"]}:{row["pid"]}'
                group = groups.setdefault(key, {"name": row["name"], "path": row["path"], "ram_mb": 0, "cpu": None, "processes": []})
                group["processes"].append(row)
                group["ram_mb"] += row["ram_mb"]
                if row["cpu"] is not None:
                    group["cpu"] = (group["cpu"] or 0) + row["cpu"]
            for group in groups.values():
                pid = group['processes'][0]['pid'] if len(group['processes']) == 1 else None
                group['advice'] = describe_process(group['name'], group['path'], pid)
                group['action'] = self.apps.register(group)
            result = {"timestamp": time.time(), "monitor_pid": os.getpid(), "groups": sorted(groups.values(), key=lambda g: g["ram_mb"], reverse=True),
                      "note": "접근 권한이 없는 프로세스는 목록에서 제외됩니다. RAM은 프로세스 작업 집합 합계로 공유 메모리가 중복될 수 있습니다. CPU는 PC 전체 기준이며 첫 측정은 대기입니다."}
            self._sample = (now, result)
            return result

    def terminate(self, pid, created):
        """명시적 확인 후 개별 프로세스만 종료. 앱 전체 일괄 종료는 하지 않는다."""
        if (type(pid) is not int or not isinstance(created, (int, float))
                or isinstance(created, bool) or not math.isfinite(created)):
            raise ValueError('프로세스 식별 정보가 올바르지 않습니다')
        protected = {os.getpid(), 0, 4}
        protected.update(p.pid for p in psutil.Process().parents())
        p = psutil.Process(pid)
        if abs(p.create_time() - created) > 0.00001:
            raise ValueError('프로세스가 변경되었습니다. 목록을 새로 확인하세요')
        current = psutil.Process()
        path = p.exe()
        system = os.path.normcase(os.path.abspath(os.environ.get('SystemRoot', r'C:\Windows')))
        if (pid in protected or p.username().casefold() != current.username().casefold()
                or not path or Path(os.path.normcase(os.path.abspath(path))).is_relative_to(Path(system))
                or p.name().casefold() in {'chrome.exe', 'msedge.exe', 'explorer.exe', 'dwm.exe',
                    'winlogon.exe', 'csrss.exe', 'lsass.exe', 'services.exe', 'smss.exe', 'svchost.exe'}):
            raise ValueError('보호 대상입니다. 브라우저는 탭별 조치를 사용하세요')
        # psutil은 생성 시각을 검사해 PID 재사용으로 다른 프로세스를 종료하는 것을 방지한다.
        p.terminate()
        try:
            p.wait(timeout=1)
            return {'message': '프로세스 종료를 확인했습니다'}
        except psutil.TimeoutExpired:
            return {'message': '종료를 요청했습니다. 아직 실행 중일 수 있습니다'}
