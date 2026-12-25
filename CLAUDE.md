# PC Monitor

Windows 11 작업표시줄 위에 CPU·RAM·GPU·디스크·네트워크 수치를 띄우는 상주 앱 (Python + tkinter + FastAPI, PyInstaller exe).
**모듈별 알고리즘·수치·결정 이력 전체는 [docs/SPEC.md](docs/SPEC.md).** 모듈을 고치기 전에 아래 표의 SPEC 절을 먼저 읽는다.
코드와 문서가 다르면 코드가 기준이고, 문서(이 파일 + SPEC)를 같은 작업에서 고친다.

## 명령어

항상 `.venv\Scripts\python.exe`를 쓴다 (PATH의 `python`은 다른 버전일 수 있음). 아래는 PowerShell 기준.

```powershell
# 개발 의존성 (httpx 없으면 test_webserver가 import 오류로 통째로 빠진다)
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 전체 테스트 — `-t .` 필수 (다른 테스트가 tests.test_display를 import)
.venv\Scripts\python.exe -m unittest discover -s tests -t .
# 파일 하나 / 테스트 하나
.venv\Scripts\python.exe -m unittest tests.test_overlay
.venv\Scripts\python.exe -m unittest tests.test_overlay.ComputePlacementTest.test_exact_fit_is_allowed

# 실행 (--mock: 더미 데이터). 이미 실행 중이면 기존 인스턴스를 종료시키고 이어받는다(instance.py) → 먼저 기존 프로세스 확인
#   Get-CimInstance Win32_Process | ? { $_.Name -eq 'PCMonitor.exe' -or $_.CommandLine -like "*$PWD\main.py*" } | select ProcessId, CommandLine
.venv\Scripts\python.exe main.py [--mock]

# 화면 확인 (앱 실행 중일 때): 모든 모니터 작업표시줄 캡처 → PNG 경로 출력
.venv\Scripts\python.exe tools\capture_taskbars.py                # 현재 디자인
.venv\Scripts\python.exe tools\capture_taskbars.py --all-looks    # 6종 순회 후 원래 디자인 복원

# 모듈 단독 점검
.venv\Scripts\python.exe -m monitor.config                        # 설정 경로·내용
.venv\Scripts\python.exe -m monitor.collector [--mock]            # 수집 1회 JSON
.venv\Scripts\python.exe -m monitor.iconrender --out $env:TEMP\overlay_preview.png   # 6종 × 라이트/다크 (앱 불필요)

# exe 빌드 (실행 중인 PCMonitor.exe를 먼저 종료해야 함) → dist\PCMonitor\PCMonitor.exe
& cmd.exe /c .\build.bat /nopause
# 설치 (%LOCALAPPDATA%\Programs\PCMonitor + 바로가기 + 실행). 사용자용 원클릭은 setup.bat(빌드+설치), SPEC §7
& cmd.exe /c .\install.bat /nopause
# 릴리스 zip (install/uninstall.bat + exe 폴더 + chrome_extension) → dist\release\
powershell -NoProfile -ExecutionPolicy Bypass -File tools\make_release.ps1 -Version X.Y.Z
```

## 아키텍처 한눈에

`main.py`(SPEC §4)가 tk root(숨김)를 만들고 daemon 스레드들을 띄운 뒤 `root.mainloop()`.

| 모듈 | 스레드 | 역할 | SPEC |
|---|---|---|---|
| `overlay.py` | **메인 (tk)** | 모니터별 작업표시줄 오버레이 창, 툴팁, 우클릭 메뉴 | §6.9 |
| `popup.py` | **메인 (tk)** | 좌클릭 상세 팝업 (수치 + 60초 그래프 + 코어 막대) | §6.11 |
| `collector.py` | collector | psutil + pynvml 수집. `_latest` dict를 **통째로 교체**(수정 금지), 히스토리는 Lock | §5.1, §6.3 |
| `gpu_generic.py` | collector | D3DKMT 노드/세그먼트/온도 + DXGI 메타데이터, WDDM GPU 선택·NVML 대체 | §6.3 |
| `tray.py`, `notifyicon.py` | tray | 대체 트레이 아이콘 — 오버레이를 어디에도 못 띄울 때만 | §6.10 |
| `notifier.py` | notifier | 임계값 판정 + winotify 토스트 (항목별 5분 쿨다운) | §6.14 |
| `logger.py` | metrics-log | app.log 설정 + 1분 평균 CSV, 7일 보관 | §6.15 |
| `webserver.py`, `templates/dashboard.html` | webserver | `http://127.0.0.1:18099` 대시보드/설정 API | §6.12, §6.13 |
| `display.py` | (순수) | 오버레이·툴팁·팝업 문자열과 부하색 | §6.4 |
| `graph.py` | (순수 + tk) | 히스토리 시리즈·좌표, 미니 그래프 | §6.5 |
| `iconrender.py` | (순수) | Pillow로 오버레이 디자인 6종 렌더링 (웹 미리보기도 같은 함수) | §6.7 |
| `instance.py` | (공용) | 단일 인스턴스 뮤텍스 + 다시 실행 시 기존 인스턴스 교체 | §6.1-1 |
| `config.py`, `paths.py` | (공용) | 스키마 검증 + 원자적 저장 / 데이터·리소스 경로 | §6.1, §6.2 |
| `winapi.py`, `fonts.py`, `startup.py` | (공용) | ctypes Win32 / 레지스트리 글꼴 / HKCU Run 자동 실행 | §6.6, §6.8, §6.16 |

- 로직은 순수 모듈(`display`, `graph`, `config`, `iconrender`)에 두면 화면 없이 테스트할 수 있다. UI 모듈은 `collector.latest`, `collector.get_history()`, `config`만 읽는다.
- 설정 변경은 `Config.update()` 하나로만 검증한다 (Pydantic 없음). 알 수 없는 키는 버린다. 저장은 임시 파일 + `os.replace`.
- 사용자 데이터는 `%USERPROFILE%\.pc-monitor\` (config.json, logs\app.log, logs\YYYY-MM-DD.csv). `PC_MONITOR_HOME`으로 바꿀 수 있다.
- `tools/`는 개발용 도구이며 exe에 포함되지 않는다.

## 반드시 지킬 것 (어기면 실제로 깨졌던 것들)

**스레딩·Win32**
- tkinter는 **메인 스레드에서만**. 다른 스레드(pystray 콜백, 웹 요청)는 `root.after(0, fn)`로 넘기거나, config만 바꾸고 해당 스레드를 깨운다.
- ctypes로 HWND/HANDLE을 주고받을 때는 `argtypes`/`restype`를 지정한다 (64비트 핸들 잘림). `GetLastError`는 `WinDLL(..., use_last_error=True)`.
- `SetProcessDpiAwareness(2)`는 `tk.Tk()` 전에 호출한다. 좌표는 물리 픽셀, 크기·간격은 DPI 배율을 곱한다. 보조 모니터 좌표는 **음수일 수 있다**.

**오버레이**
- 화면 캡처는 `winapi.grab_screen_region`. `ImageGrab.grab(all_screens=True)`는 가상 화면 전체를 찍어 1픽셀에도 ~60ms라 쓰지 않는다. 1초·200ms 주기 작업에 비싼 호출을 넣지 말 것 (상주 CPU 목표 <1%).
- 창 스타일 `WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE`. **`WS_EX_TRANSPARENT` 금지** (직접 클릭을 받아야 함).
- 작업표시줄 위에 유지하는 방법은 **소유자 = 작업표시줄**(`GWLP_HWNDPARENT`). 주기적 TOPMOST 재지정은 깜빡여서 사용자가 거부했다.
- 전체화면 판정은 **Z-order에서 작업표시줄보다 위이면서 그 모니터 전체를 덮는 창**으로, 모니터별로 한다. `is_fullscreen_app_running`/`foreground_fullscreen_monitor`는 다른 모니터 오버레이까지 숨기므로 쓰지 않는다.
- 보조 모니터 시계는 창 핸들이 없어 **픽셀로 찾는다**. 틈 허용치 20px(알림 종 아이콘 포함), 자기 오버레이 구간 ignore 필수.
- `°` 뒤 간격은 실제 렌더 픽셀로 잰다 (`font.getbbox`는 글꼴에 따라 칸 전체를 돌려줌).
- 값이 바뀌어도 오버레이 폭이 흔들리면 안 된다 (두 줄 텍스트는 최대 길이 샘플로 열 폭 고정).

**트레이**
- pystray 0.19.5는 모든 아이콘을 uID=0으로 등록하는 버그가 있다 → `notifyicon.GuidIcon`(고정 GUID + `NIM_DELETE` 선행)으로 우회. **GUID 네임스페이스 UUID를 바꾸지 말 것.**
- Win11 자동 표시(`IsPromoted`)는 값이 **없을 때만** 쓴다 (사용자가 끈 설정 존중).

**exe (콘솔 없음)**
- `sys.stdout/stderr`가 None → main이 devnull로 대체. uvicorn은 `log_config=None` 필수 (없으면 isatty에서 크래시).
- subprocess를 쓰면 `CREATE_NO_WINDOW`. 글꼴 목록은 PowerShell이 아니라 `tkinter.font.families()`.
- `build.bat`·`install.bat`·`uninstall.bat`·`setup.bat`은 **CRLF**, `setup.ps1`은 **UTF-8 BOM**(PS 5.1 한글)을 유지하고, `if (...)` 블록 안 `echo`에 괄호를 쓰지 않는다. `--onefile` 금지 (onedir만).
- 런타임 import를 새로 추가하면 `build.bat`의 `--hidden-import`가 필요한지 `build\PCMonitor\warn-PCMonitor.txt`로 확인한다.

**웹서버**
- Host 헤더 검사(localhost/127.0.0.1만)와 "POST는 `application/json` 아니면 415"를 약하게 만들지 말 것. 서버 문자열은 JS에서 `textContent`로만 넣는다. 외부 CDN 금지.
- 브라우저는 `localhost`가 아니라 `127.0.0.1`로 연다 (IPv6 우선 시도로 느림).

**안정성**
- 수집 항목·오버레이 갱신·알림·CSV·레지스트리 실패는 로그만 남기고 앱은 계속 돈다. 같은 오류 로그는 복구될 때까지 1회만.

## 사용자 결정 (바꾸려면 먼저 물어볼 것)

- 표시는 **오버레이만**. 트레이 아이콘은 대체 수단일 뿐이다 (16px 숫자 아이콘은 폐기·삭제됨).
- 디자인 6종(`label` 기본, badge, gauge, ring, spark, text), 글꼴 **Segoe UI Semibold**, 크기 **32**. 주/보조 모니터 동일 표시.
- 오버레이 직접 클릭: 좌클릭 팝업, 우클릭 메뉴. 더블클릭 없음.
- CPU 온도·클럭은 수집하지 않는다 (Windows에서 신뢰할 수 있는 방법 없음).
- 설정 키 `tray_visible_items`는 실제로는 오버레이 항목 목록이지만 호환 때문에 이름 유지. 배열 순서 = 표시 순서.
- `config.OVERLAY_LOOKS`와 `display.OVERLAY_LOOK_LABELS`는 순서까지 일치해야 한다 (테스트가 확인).
- 폐기한 방식과 이유 전체: SPEC §9. 같은 방식을 다시 제안하지 않는다.

## 테스트 규칙

- 프레임워크는 `unittest` (pytest 아님). 새 로직에는 테스트를 같이 추가한다.
- **실제 사용자 상태를 건드리지 않는다**: 설정은 `PC_MONITOR_HOME` 임시 폴더, 레지스트리는 `HKCU\Software\PCMonitorTest-<uuid>` 임시 키(끝나면 삭제), 알림은 `sender` 주입 + `async_send=False`, 시간은 `clock`/`today` 속성 교체.
- 화면 의존 API(작업표시줄, 커서 모니터, 글꼴 레지스트리)는 타입·범위만 확인하고, 환경이 없으면 skip.
- 개발 모드로 `main.py`를 실행하면 자동 실행 Run 값이 `pythonw.exe main.py`로 바뀐다. 사용자가 exe를 쓰고 있다면 확인 후 exe를 다시 실행해 되돌린다.

## 작업 완료 기준

1. 전체 테스트 통과. 실행된 테스트 수가 작업 전보다 줄지 않았는지 확인 (줄었으면 import 오류로 모듈이 빠진 것).
2. 오버레이·트레이·Win32 변경 → `tools\capture_taskbars.py`(디자인 관련이면 `--all-looks`)로 **두 모니터 모두** 캡처해 이미지를 직접 본다.
   팝업은 실제 `PopupWindow`를 띄워 캡처하고, 대시보드는 브라우저 자동화로 스크린샷과 콘솔 오류를 확인한다 (SPEC §8).
3. 패키징에 영향이 있으면 `build.bat` → exe 실행 → `%USERPROFILE%\.pc-monitor\logs\app.log`에 오류가 없는지 확인.
4. 동작·수치·결정이 바뀌었으면 SPEC 해당 절과 이 파일을 갱신. 폐기한 방식은 SPEC §9 표에 이유와 함께 추가.

## 개발 환경 참고

- Windows 11 전용. Python은 **python.org 3.11+** (개발·검증 3.14). **Microsoft Store판 금지** (HKCU Run 가상화, PyInstaller 문제). `build.bat`은 `.venv`가 없을 때만 `C:\Python314\python.exe`로 만든다.
- `pynvml`은 PyPI `nvidia-ml-py` 패키지로 설치 (`pynvml` 패키지·GPUtil 금지). NVIDIA 드라이버가 없으면 GPU는 None 처리.
- Pillow 12: `Image.getdata()` 대신 `getchannel()`/`tobytes()`.
- 이 폴더에는 `.git`이 없다 (원격은 README의 GitHub). 대량 수정 전에는 백업하거나 사용자에게 확인.
- Claude 도구 제약: PowerShell에서 2분 넘는 `Start-Sleep`은 막힘 → 백그라운드 실행으로 기다린다. bash heredoc은 역슬래시를 망가뜨릴 수 있으니 Python 스크립트는 파일 쓰기 도구로 만든다.
