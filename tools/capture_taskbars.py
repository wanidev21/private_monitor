"""모든 모니터의 작업표시줄을 캡처해 오버레이 모양을 확인하는 개발용 도구.

사용 (프로젝트 루트에서, 앱이 실행 중일 때):
    .venv\\Scripts\\python.exe tools\\capture_taskbars.py
    .venv\\Scripts\\python.exe tools\\capture_taskbars.py --all-looks      # 디자인 6종을 차례로 바꿔 캡처 후 원래 값 복원
    .venv\\Scripts\\python.exe tools\\capture_taskbars.py --out-dir D:\\shots

결과: 작업표시줄마다 PNG 한 장 (<out-dir>\\<디자인>_<primary|secondaryN>.png). 저장 경로를 출력한다.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SETTLE_SEC = 2.5  # 오버레이 갱신 주기(1초) + 그리기 여유


def _enable_dpi_awareness() -> None:
    # 물리 픽셀 좌표로 캡처하려면 winapi 호출 전에 켜야 한다.
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass


def _api(port: int, method: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _capture_all(out_dir: str, prefix: str) -> list[str]:
    from PIL import ImageGrab

    from monitor import winapi

    paths = []
    secondary = 0
    for tb in winapi.find_taskbars():
        if tb.notify is not None:
            name = "primary"
        else:
            secondary += 1
            name = f"secondary{secondary}"
        image = ImageGrab.grab(bbox=tb.bar, all_screens=True)
        path = os.path.join(out_dir, f"{prefix}_{name}.png")
        image.save(path)
        state = "hidden" if tb.hidden else "visible"
        paths.append(path)
        print(f"{path}  bar={tb.bar} dpi={tb.dpi} {state}")
    if not paths:
        print("작업표시줄을 찾지 못했습니다.", file=sys.stderr)
    return paths


def main() -> int:
    if sys.platform != "win32":
        print("Windows 전용입니다.", file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", default=os.path.join(tempfile.gettempdir(), "pc-monitor-capture"))
    parser.add_argument("--all-looks", action="store_true", help="디자인 6종을 바꿔가며 캡처 (실행 중인 앱 필요)")
    parser.add_argument("--port", type=int, default=18099, help="실행 중인 앱의 대시보드 포트")
    args = parser.parse_args()

    _enable_dpi_awareness()
    os.makedirs(args.out_dir, exist_ok=True)

    if not args.all_looks:
        try:
            look = _api(args.port, "GET", "/api/config")["overlay_icon_look"]
        except (urllib.error.URLError, OSError, KeyError, ValueError):
            look = "current"
            print("경고: 앱에 연결하지 못했습니다 — 앱이 실행 중인지 확인하세요.", file=sys.stderr)
        return 0 if _capture_all(args.out_dir, look) else 1

    from monitor.config import OVERLAY_LOOKS

    try:
        original = _api(args.port, "GET", "/api/config")["overlay_icon_look"]
    except (urllib.error.URLError, OSError) as exc:
        print(f"앱에 연결하지 못했습니다 (127.0.0.1:{args.port}): {exc}", file=sys.stderr)
        return 1

    ok = True
    try:
        for look in OVERLAY_LOOKS:
            _api(args.port, "POST", "/api/config", {"overlay_icon_look": look})
            time.sleep(SETTLE_SEC)
            ok = bool(_capture_all(args.out_dir, look)) and ok
    finally:
        _api(args.port, "POST", "/api/config", {"overlay_icon_look": original})
        print(f"디자인 복원: {original}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
