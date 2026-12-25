"""인증된 로컬 확장 연결. 명령은 명시적 사용자 선택으로만 큐에 넣는다."""
import secrets
import threading
import time


class BrowserBridge:
    def __init__(self):
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.tabs = []
        self.updated = 0
        self.commands = []
        self.results = []

    def receive(self, data):
        tabs = data.get('tabs')
        if not isinstance(tabs, list) or len(tabs) > 2000:
            raise ValueError('탭 목록 형식 오류')
        clean = []
        for tab in tabs:
            if not isinstance(tab, dict) or type(tab.get('id')) is not int or not isinstance(tab.get('url'), str):
                raise ValueError('탭 형식 오류')
            clean.append({'id': tab['id'], 'title': str(tab.get('title', ''))[:500],
                          'url': tab['url'][:4096], 'active': bool(tab.get('active')),
                          'audible': bool(tab.get('audible')), 'discarded': bool(tab.get('discarded')),
                          'pinned': bool(tab.get('pinned'))})
        with self.lock:
            self.tabs = clean
            self.updated = time.time()

    def snapshot(self):
        with self.lock:
            return {'tabs': list(self.tabs), 'updated': self.updated,
                    'connected': time.time()-self.updated < 75, 'results': list(self.results),
                    'metrics_available': False}

    def enqueue(self, data):
        action, tab_id = data.get('action'), data.get('id')
        if action not in ('focus', 'discard', 'close') or type(tab_id) is not int:
            raise ValueError('잘못된 탭 명령')
        with self.lock:
            tab = next((t for t in self.tabs if t['id'] == tab_id), None)
            if time.time()-self.updated >= 75 or tab is None or tab['url'] != data.get('url'):
                raise ValueError('탭 정보가 바뀌었습니다. 새로 확인하세요')
            if action == 'discard' and (tab['active'] or tab['audible'] or tab['pinned']):
                raise ValueError('활성·소리 재생·고정 탭은 비활성화하지 않습니다')
            if len(self.commands) >= 20:
                raise ValueError('처리 대기 중입니다')
            command = {'command_id': secrets.token_hex(12), 'id': tab_id, 'url': tab['url'],
                       'action': action, 'expires': time.time()+65}
            self.commands.append(command)
            return command['command_id']

    def take(self):
        with self.lock:
            commands, self.commands = self.commands, []
            return [c for c in commands if c['expires'] > time.time()]

    def report(self, data):
        with self.lock:
            self.results = (self.results + [{'message': str(data.get('message', ''))[:500],
                                             'timestamp': time.time()}])[-10:]
