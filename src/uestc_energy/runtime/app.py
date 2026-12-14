"""应用主入口：启动本地 Web 服务 + 系统托盘（无桌面环境自动降级为纯 Web 模式）。"""

from __future__ import annotations

import threading
import webbrowser

from . import tray
from ..web.server import AppRuntime, WebServer


def main(port: int = 0, open_browser: bool = True, headless: bool = False, dev_mode: bool = False) -> int:
    stop_event = threading.Event()
    tray_ref: dict[str, object] = {}

    def _request_quit() -> None:
        stop_event.set()
        icon = tray_ref.get("icon")
        if icon is not None:
            try:
                icon.stop()  # type: ignore[attr-defined]
            except Exception:
                pass

    runtime = AppRuntime(on_quit=_request_quit)
    server = WebServer(runtime, host="127.0.0.1", port=port, dev_mode=dev_mode)
    server.start()
    runtime.log(f"本地 Web 面板已启动：{server.url}")

    try:
        ran_tray = False
        if not headless:
            ran_tray = tray.run_tray(
                runtime,
                server,
                open_browser=open_browser,
                on_icon_ready=lambda ic: tray_ref.__setitem__("icon", ic),
            )
        if not ran_tray:
            print(f"本地 Web 面板已启动：{server.url}", flush=True)
            if open_browser:
                webbrowser.open(server.url)
            try:
                while not stop_event.wait(timeout=0.5):
                    pass
            except KeyboardInterrupt:
                pass
    finally:
        server.stop()
        runtime.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
