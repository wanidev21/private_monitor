"""프로세스 이름·경로 기반의 설명. 정상 파일/미사용 여부를 보증하지 않는다."""
import ntpath
import os


def advice(title, role, level, guidance, basis):
    labels = {'keep': '유지 권장', 'optional': '안 쓰면 종료 고려',
              'review': '확인 후 판단', 'browser': '탭별 정리 권장'}
    return {'title': title, 'role': role, 'level': level, 'label': labels[level],
            'guidance': guidance, 'basis': basis}


# 이름과 일반적인 설치 경로가 함께 일치할 때만 앱 설명을 제공한다.
# 공통 런타임은 어떤 앱이 사용하는지 이름만으로 알 수 없으므로 종료를 권하지 않는다.
APPS = {
    'chrome.exe': ('Google Chrome', ('\\google\\chrome\\',), 'browser',
                   '열린 웹사이트와 확장 프로그램을 실행하는 브라우저입니다.',
                   'Chrome 전체보다 사용하지 않는 탭부터 정리하세요. 탭 상세에서 사이트를 확인할 수 있습니다.'),
    'msedge.exe': ('Microsoft Edge', ('\\microsoft\\edge\\',), 'browser',
                   '열린 웹사이트와 확장 프로그램을 실행하는 브라우저입니다.',
                   'Edge 작업 관리자에서 탭별로 확인하세요. 프로세스를 강제로 종료하면 여러 탭에 영향을 줄 수 있습니다.'),
    'firefox.exe': ('Firefox', ('\\mozilla firefox\\',), 'browser',
                   '웹사이트를 실행하는 브라우저입니다.',
                   '사용하지 않는 탭부터 닫으세요. 다운로드·작성 중인 내용이 있는지 확인하세요.'),
    'msedgewebview2.exe': ('앱 내부 웹 화면', ('\\microsoft\\edgewebview\\', '\\microsoft.webview2\\'), 'review',
                   '다른 앱 안의 로그인·채팅·웹 화면을 표시하는 공용 구성 요소입니다.',
                   '어떤 앱에 연결되어 있는지 먼저 확인하세요. 이 프로세스만 종료하면 해당 앱의 화면이 멈출 수 있습니다.'),
    'chatgpt.exe': ('ChatGPT', ('\\openai.chatgpt', '\\chatgpt\\', '\\openai.codex'), 'optional',
                   'ChatGPT 앱의 대화·웹 화면 등을 실행합니다. 여러 프로세스가 함께 동작할 수 있습니다.',
                   '답변 생성·음성·작업이 끝났고 사용하지 않는다면 앱 메뉴에서 종료를 고려하세요. 진행 중인 작업은 먼저 확인하세요.'),
    'codex.exe': ('Codex', ('\\openai.codex', '\\codex\\'), 'review',
                   '코딩 작업을 실행하거나 Codex 앱 화면을 표시합니다.',
                   '에이전트·터미널 작업이 진행 중인지 확인하세요. 작업을 마친 뒤 앱에서 종료하세요.'),
    'code.exe': ('Visual Studio Code', ('\\microsoft vs code\\', '\\vscode\\'), 'optional',
                   '코드 편집기입니다. 확장·터미널·개발 서버가 함께 실행될 수 있습니다.',
                   '파일을 저장하고 터미널 작업이 끝났다면 앱에서 종료할 수 있습니다. 하위 프로세스만 강제 종료하는 것은 피하세요.'),
    'kakaotalk.exe': ('카카오톡', ('\\kakao\\kakaotalk\\',), 'optional',
                   '메신저와 알림·통화·파일 전송을 처리합니다.',
                   '통화·파일 전송이 없고 알림이 필요 없다면 트레이 메뉴에서 종료를 고려하세요. 종료 중에는 알림을 받을 수 없습니다.'),
    'snippingtool.exe': ('캡처 도구', ('\\microsoft.screensketch_', '\\windowsapps\\'), 'optional',
                   '화면 캡처와 녹화·편집을 하는 Windows 앱입니다.',
                   '캡처·녹화를 끝내고 결과를 저장했다면 창을 닫아도 됩니다.'),
    'microsoft.notes.exe': ('스티커 메모', ('\\microsoft.microsoftstickynotes_',), 'optional',
                   '바탕화면 메모를 표시하고 동기화합니다.',
                   '메모 저장·동기화를 확인하고 당장 표시할 필요가 없다면 앱에서 종료를 고려하세요.'),
    'ollama.exe': ('Ollama 로컬 AI 실행기', ('\\ollama\\',), 'review',
                   '이 PC에서 AI 모델과 API를 실행합니다.',
                   '다른 앱이 로컬 모델을 사용 중인지 확인하세요. 사용하지 않을 때 모델을 내리거나 Ollama 메뉴에서 종료하세요.'),
    'ollama app.exe': ('Ollama', ('\\ollama\\',), 'optional',
                   '로컬 AI 앱의 화면·트레이 기능입니다.',
                   'AI 응답 생성이나 연결된 앱의 작업이 없다면 앱 메뉴에서 종료를 고려하세요.'),
    'nvidia overlay.exe': ('NVIDIA 게임 오버레이', ('\\nvidia corporation\\',), 'optional',
                   '게임 내 오버레이·화면 녹화·성능 표시 등을 지원합니다.',
                   '녹화·오버레이를 사용하지 않는다면 NVIDIA 앱 설정에서 해당 기능을 끄는 편이 좋습니다. 녹화 중에는 종료하지 마세요.'),
    'nvcontainer.exe': ('NVIDIA 드라이버 보조 구성 요소', ('\\nvidia corporation\\', '\\driverstore\\'), 'keep',
                   '그래픽 드라이버와 NVIDIA 기능을 보조합니다.',
                   '드라이버 기능에 영향을 줄 수 있어 유지하세요. 사용량이 계속 높다면 원인을 확인한 뒤 드라이버·앱을 점검하세요.'),
}

WINDOWS = {
    'explorer.exe': ('Windows 탐색기', '바탕화면·작업표시줄·파일 탐색 창을 관리합니다.'),
    'svchost.exe': ('Windows 서비스 호스트', '네트워크·오디오 등 여러 Windows 서비스를 실행합니다.'),
    'dwm.exe': ('Windows 화면 관리자', '창 합성·화면 효과를 처리합니다.'),
    'runtimebroker.exe': ('Windows 앱 권한 중개', 'Windows 앱의 권한과 백그라운드 동작을 중개합니다.'),
    'searchhost.exe': ('Windows 검색', '시작 메뉴와 작업표시줄 검색을 처리합니다.'),
    'startmenuexperiencehost.exe': ('Windows 시작 메뉴', '시작 메뉴 화면을 표시합니다.'),
    'shellexperiencehost.exe': ('Windows 기본 화면', '알림 등 Windows 화면 구성 요소를 표시합니다.'),
    'textinputhost.exe': ('Windows 입력 기능', '텍스트 입력·터치 키보드·이모지 입력 등을 지원합니다.'),
    'conhost.exe': ('콘솔 창 지원', '명령줄 프로그램의 콘솔을 지원합니다. 연결된 작업이 실행 중일 수 있습니다.'),
    'dllhost.exe': ('Windows 구성 요소 호스트', '다른 앱이나 Windows의 구성 요소를 별도 프로세스로 실행합니다.'),
    'ctfmon.exe': ('Windows 입력 서비스', '한글 입력기와 언어 입력을 지원합니다.'),
}


def describe_process(name, path, pid=None, own_pid=None):
    name = name.casefold()
    path = ntpath.normpath(path).casefold() if path else ''
    windows = ntpath.normpath(os.environ.get('SystemRoot', r'C:\Windows')).casefold()
    in_windows = bool(path and (path == windows or path.startswith(windows+'\\')))
    basis = '실행 파일 이름과 경로로 추정합니다. 전자서명·현재 작업·악성 여부를 검사한 결과는 아닙니다.'
    if pid is not None and pid == (own_pid if own_pid is not None else os.getpid()):
        return advice('PC Monitor', '지금 보고 있는 자원 모니터입니다.', 'keep',
                      '유지하세요. 종료하면 작업표시줄 수치와 이 대시보드 연결이 중단됩니다.', '현재 모니터 프로세스 PID와 일치합니다.')
    if in_windows:
        title, role = WINDOWS.get(name, ('Windows 구성 요소', 'Windows 폴더에서 실행되는 구성 요소입니다. 개별 역할은 확인이 필요합니다.'))
        return advice(title, role, 'keep', '기본적으로 유지하세요. 강제 종료하면 화면·입력·서비스 또는 연결된 작업에 영향을 줄 수 있습니다.', basis)
    if any(part in path for part in ('\\fortinet\\', '\\ahnlab\\', '\\windows defender\\',
                                    '\\incainternet\\', '\\nprotect\\')):
        return advice('보안·VPN 관련 구성 요소', '보안 프로그램이나 회사 네트워크 연결에 관련된 것으로 보입니다.', 'keep',
                      '보호·접속이 중단될 수 있어 유지하세요. 사용하지 않는 제품인지 확인 후 해당 앱의 설정에서 관리하세요.', basis)
    if name in APPS:
        title, locations, level, role, guidance = APPS[name]
        if any(location in path for location in locations):
            return advice(title, role, level, guidance, basis)
        return advice(name, '알려진 앱과 이름은 같지만 일반적인 설치 경로와 일치하지 않습니다.', 'review',
                      '경로와 파일 속성의 게시자를 확인하세요. 이름만으로 역할이나 종료 영향을 판단하지 않습니다.', basis)
    if name in {'node.exe', 'python.exe', 'pythonw.exe', 'java.exe', 'javaw.exe', 'dotnet.exe', 'pwsh.exe'}:
        return advice('앱·개발 작업 실행기', '다른 앱의 기능, 스크립트, 개발 서버 또는 자동화 작업을 실행할 수 있습니다.', 'review',
                      '직접 실행한 작업인지 먼저 확인하세요. 연결된 앱·서버가 함께 멈출 수 있어 사용량만 보고 종료하지 마세요.', basis)
    return advice(name, '이름·경로만으로 역할을 확인하지 못했습니다.', 'review',
                  '실행 경로와 파일 속성의 게시자를 확인하고, 어떤 앱의 작업인지 확인한 뒤 판단하세요. 확인 전에는 유지하는 편이 좋습니다.', basis)


def termination_allowed(name, path, pid=None, *, app=False):
    """UI와 종료 API의 공통 정책. 앱 전체 종료는 optional에만 제공한다."""
    level = describe_process(name, path, pid)['level']
    # 설치 경로가 불명확한 브라우저도 전체 프로세스 종료 대신 탭별로 관리한다.
    if name.casefold() in {'chrome.exe', 'msedge.exe', 'firefox.exe'}:
        return False
    return level == 'optional' if app else level in {'optional', 'review'}
