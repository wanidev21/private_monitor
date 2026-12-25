"""카드의 앱 단위 종료. 검사 시점 구성원만 대상으로 하고 새 프로세스는 포함하지 않는다."""
import hashlib
import hmac
import ntpath
import os
import secrets
import threading
import time
from time import monotonic

import psutil
from monitor.process_advice import termination_allowed


class AppActions:
    def __init__(self, closer=None, wait_seconds=2):
        self.lock = threading.Lock()
        self.secret = secrets.token_bytes(32)
        self.targets = {}
        self.operations = {}
        self.closer = closer
        self.wait_seconds = wait_seconds

    def register(self, group):
        """사람이 선택한 앱 카드와 정확한 프로세스 목록을 연결한다."""
        rows = tuple(sorted((p['pid'], p['created']) for p in group['processes']))
        path = ntpath.normcase(group['path'])
        signature = repr((path, rows)).encode()
        key = hmac.new(self.secret, signature, hashlib.sha256).hexdigest()
        eligible = (group['advice']['level'] == 'optional'
                    and termination_allowed(group['name'], group['path'], app=True))
        # 같은 python/node 실행 파일을 공유하는 서로 다른 작업을 일괄 종료하지 않는다.
        eligible = eligible and all(pid != os.getpid() for pid, _ in rows)
        with self.lock:
            self.targets = {k:v for k,v in self.targets.items() if monotonic()-v['seen'] < 120}
            self.operations = {k:v for k,v in self.operations.items() if monotonic()-v['created'] < 120}
            self.targets[key] = {'path':path, 'members':rows, 'eligible':eligible, 'seen':monotonic()}
        return {'id':key, 'can_close':bool(eligible), 'reason': '앱 전체 종료는 확인된 일반 앱에 제공합니다. 공용 실행기·시스템 항목은 고급 정보에서 확인하세요.'}

    def validate(self, target):
        if monotonic()-target['seen'] > 120 or not target['eligible']:
            raise ValueError('대상이 만료되었거나 앱 전체 종료를 지원하지 않는 항목입니다')
        protected = {os.getpid(), 0, 4}
        protected.update(p.pid for p in psutil.Process().parents())
        owner = psutil.Process().username().casefold()
        alive = []
        # 하나라도 다른 사용자·경로·PID 재사용이면 아무것도 종료하지 않는다.
        for pid, created in target['members']:
            try:
                p = psutil.Process(pid)
                if (pid in protected or abs(p.create_time()-created) > 0.00001
                        or ntpath.normcase(p.exe()) != target['path'] or p.username().casefold() != owner
                        or not termination_allowed(ntpath.basename(p.exe()), p.exe(), pid, app=True)):
                    raise ValueError('앱 구성이 변경되었거나 보호 대상입니다. 새로 확인하세요')
                alive.append(p)
            except psutil.NoSuchProcess:
                continue
        return alive

    def remaining(self, members):
        alive=[]
        for pid, created in members:
            try:
                p=psutil.Process(pid)
                if abs(p.create_time()-created) <= 0.00001 and p.is_running():
                    alive.append((pid, created))
            except psutil.NoSuchProcess:
                continue
        return tuple(alive)

    def close(self, key):
        with self.lock:
            target = self.targets.get(key)
        if target is None:
            raise ValueError('앱 목록을 새로 확인하세요')
        processes = self.validate(target)
        if self.closer is None:
            from monitor.winapi import close_app_windows
            closer = close_app_windows
        else:
            closer = self.closer
        identities = {p.pid:p.create_time() for p in processes}
        windows = closer(identities)
        deadline = monotonic()+self.wait_seconds
        while True:
            remaining = self.remaining(target['members'])
            if not remaining or monotonic() >= deadline:
                break
            time.sleep(.1)
        operation = secrets.token_urlsafe(24) if remaining else None
        if operation:
            with self.lock:
                self.operations[operation] = {**target, 'members':remaining, 'created':monotonic()}
        if not remaining:
            message='앱 종료를 확인했습니다.'
        elif windows:
            message='창에 종료를 요청했지만 앱이 아직 실행 중입니다. 저장 확인 창이나 트레이를 확인하세요. 필요하면 아래에서 앱 강제 종료를 선택할 수 있습니다.'
        else:
            message='종료를 요청할 창을 찾지 못했습니다. 트레이에서 실행 중일 수 있습니다. 필요하면 아래에서 앱 강제 종료를 선택할 수 있습니다.'
        return {'message':message,'operation_id':operation,'remaining':len(remaining), 'force_available':bool(remaining)}

    def force(self, operation):
        with self.lock:
            target = self.operations.pop(operation, None)
        if target is None or monotonic()-target['created'] > 120:
            raise ValueError('먼저 앱 종료 요청을 실행하세요. 강제 종료 선택은 2분 후 만료됩니다')
        processes=self.validate(target)
        errors=[]
        for p in reversed(processes):
            try:
                p.terminate()
            except psutil.NoSuchProcess:
                pass
            except psutil.Error:
                errors.append('권한 또는 앱 상태 때문에 일부 구성 요소를 종료하지 못했습니다')
        psutil.wait_procs(processes, timeout=2)
        remaining=self.remaining(target['members'])
        return {'message':'앱 강제 종료를 확인했습니다.' if not remaining else '일부 구성 요소가 남아 있습니다. 다시 실행되거나 권한이 부족할 수 있습니다.',
                'remaining':len(remaining),'force_available':False,'errors':errors}
