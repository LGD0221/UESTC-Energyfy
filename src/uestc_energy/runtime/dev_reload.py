"""开发模式热重载守护进程：监控 .py 文件变动自动重启服务，保持端口与 Token 不变。"""

from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from ..storage import config


def _is_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _choose_port(preferred: int) -> int:
    if preferred > 0 and _is_port_free(preferred):
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def snapshot_py_files(root: Path) -> dict[str, int]:
    """扫描项目 Python 源码文件的 mtime_ns 快照。"""
    snap: dict[str, int] = {}
    targets = [root / "main.py"]
    for pkg_dir in (root / "src" / "uestc_energy", root / "uestc_energy"):
        if pkg_dir.exists():
            targets.extend(pkg_dir.rglob("*.py"))
    for path in targets:
        try:
            if path.is_file():
                snap[str(path)] = path.stat().st_mtime_ns
        except OSError:
            continue
    return snap


def detect_changes(before: dict[str, int], after: dict[str, int]) -> list[str]:
    changed: list[str] = []
    for path, mtime in after.items():
        if before.get(path) != mtime:
            changed.append(path)
    for path in before:
        if path not in after:
            changed.append(path)
    return sorted(changed)


def _terminate(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=3.0)
    except Exception:
        try:
            proc.kill()
            proc.wait(timeout=2.0)
        except Exception:
            pass


def run_dev(port: int = 18420, open_browser: bool = True, poll_interval: float = 0.35) -> int:
    """启动开发模式热重载：改 .py 自动重启后端，改 index.html 实时刷新浏览器。"""
    root = config.app_dir()
    actual_port = _choose_port(port)
    token = secrets.token_urlsafe(24)
    url = f"http://127.0.0.1:{actual_port}/?token={token}"

    env = os.environ.copy()
    env["UESTC_DEV_MODE"] = "1"
    env["UESTC_DEV_TOKEN"] = token

    main_py = root / "main.py"
    child_cmd = [sys.executable, str(main_py), "web", "--port", str(actual_port), "--no-browser", "--dev"]

    print(f"[dev] 热更新开发模式已启动：{url}", flush=True)
    print("[dev] 监听 .py（后端自动重启）与 index.html（前端秒级刷新），按 Ctrl+C 退出", flush=True)

    proc = subprocess.Popen(child_cmd, env=env)
    opened = False
    snap = snapshot_py_files(root)

    try:
        while True:
            if open_browser and not opened:
                # 稍等子进程监听端口后再打开浏览器
                time.sleep(0.5)
                webbrowser.open(url)
                opened = True

            time.sleep(poll_interval)
            new_snap = snapshot_py_files(root)
            changed = detect_changes(snap, new_snap)
            if changed:
                # 简单防抖：连续保存多文件时合并为一次重启
                time.sleep(0.15)
                snap = snapshot_py_files(root)
                rel = ", ".join(os.path.relpath(p, root) for p in changed[:3])
                print(f"[dev] 检测到变更（{rel}），正在热重启后端…", flush=True)
                _terminate(proc)
                proc = subprocess.Popen(child_cmd, env=env)
                continue

            if proc.poll() is not None:
                # 子进程因语法错误退出时等待下一次文件保存再自动拉起
                code = proc.returncode
                print(f"[dev] 后端进程已退出（code={code}），修复文件保存后将自动重启…", flush=True)
                while True:
                    time.sleep(poll_interval)
                    retry_snap = snapshot_py_files(root)
                    if detect_changes(snap, retry_snap):
                        snap = retry_snap
                        print("[dev] 检测到文件更新，重新启动后端…", flush=True)
                        proc = subprocess.Popen(child_cmd, env=env)
                        break
    except KeyboardInterrupt:
        print("\n[dev] 正在停止开发服务器…", flush=True)
        return 0
    finally:
        _terminate(proc)
