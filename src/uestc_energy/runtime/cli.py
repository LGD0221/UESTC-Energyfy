"""命令行入口：login / check / run / notify / web / schedule。"""

from __future__ import annotations

import time

from .. import __version__
from ..core import browser_login, notify
from ..core.client import Client, UserNeedsMFA
from ..storage import config, log as log_mod
from ..storage.history import HistoryStore
from . import monitor, scheduler


def _log(message: str) -> None:
    log_mod.emit(message)


def _login(state: dict, user: dict) -> Client:
    client = Client(user, state, _log)
    try:
        client.start_login()
        return client
    except UserNeedsMFA as exc:
        if exc.kind not in ("sms", "email"):
            raise SystemExit(f"该账号需要「{exc.kind}」方式二次认证，请在 Web 面板里完成")
        kind = "邮件" if exc.kind == "email" else "短信"
        info = client.send_code("phone" if exc.kind == "sms" else "email")
        if not isinstance(info, dict) or info.get("res") != "success":
            raise SystemExit("验证码发送失败：" + str((info or {}).get("returnMessage") or info))
        _log(f"已发送{kind}验证码，请查看{kind}")
        code = input("请输入验证码（直接回车跳过）：").strip()
        if not code:
            raise SystemExit("未输入验证码，已取消")
        client.finish_login(code, trust=True)
        return client


def _find(cfg: dict, keys: list[str]) -> list[dict]:
    users = [u for u in cfg.get("users") or [] if u.get("username")]
    if not keys:
        return users
    picked = [u for u in users if u.get("username") in keys or u.get("name") in keys]
    return picked or users


def _print_help() -> None:
    print(
        f"uestc-energy {__version__}\n"
        "用法：uestc-energy [子命令]\n\n"
        "不带参数：启动系统托盘并在默认浏览器打开本地 Web 控制面板\n"
        "子命令：\n"
        "  dev [--port N] [--no-browser]   开发热更新模式（改 .py 自动重启，改 HTML 秒刷）\n"
        "  web [--port N] [--no-browser]   仅启动本地 Web 面板（不启动托盘）\n"
        "  check [学号/备注...]             立即查询一次电费（适合定时任务调用）\n"
        "  login [--browser] [学号/备注...] 登录并保存会话（--browser 弹出浏览器过图形验证码）\n"
        "  run                             持续前台轮询\n"
        "  notify                          向所有启用渠道发送自检消息\n"
        "  schedule [status|enable|disable] 管理本机系统定时任务（零常驻模式）\n"
        "  version                         查看版本号\n"
    )


def _handle_web(args: list[str]) -> int:
    from . import app as app_mod

    port = 0
    open_browser = True
    dev_mode = False
    idx = 0
    while idx < len(args):
        arg = args[idx]
        if arg == "--no-browser":
            open_browser = False
        elif arg == "--dev":
            dev_mode = True
        elif arg == "--port" and idx + 1 < len(args):
            port = int(args[idx + 1])
            idx += 1
        idx += 1
    return app_mod.main(port=port, open_browser=open_browser, headless=True, dev_mode=dev_mode)


def _handle_dev(args: list[str]) -> int:
    from . import dev_reload

    port = 18420
    open_browser = True
    idx = 0
    while idx < len(args):
        arg = args[idx]
        if arg == "--no-browser":
            open_browser = False
        elif arg == "--port" and idx + 1 < len(args):
            port = int(args[idx + 1])
            idx += 1
        idx += 1
    return dev_reload.run_dev(port=port, open_browser=open_browser)


def _handle_schedule(cfg: dict, args: list[str]) -> int:
    action = args[0] if args else "status"
    if action == "status":
        info = scheduler.get_status()
        print(f"状态：{'已启用' if info.get('enabled') else '未启用'}（{info.get('detail')}）")
        if info.get("command"):
            print(f"命令：{info['command']}")
        return 0
    if action == "enable":
        interval = cfg.get("intervalMinutes", 30)
        info = scheduler.enable(interval)
        print(info.get("detail") or "已注册系统定时任务")
        return 0
    if action == "disable":
        info = scheduler.disable()
        print(info.get("detail") or "已取消系统定时任务")
        return 0
    print("未知 schedule 子命令，请使用 status / enable / disable")
    return 2


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else "check"
    keys = argv[2:]

    if command in {"help", "-h", "--help"}:
        _print_help()
        return 0

    if command == "dev":
        return _handle_dev(keys)

    if command == "web":
        return _handle_web(keys)

    config.migrate_legacy_files()
    log_mod.setup_logging(config.logs_dir(), console=True)
    cfg = config.load()

    if command == "schedule":
        return _handle_schedule(cfg, keys)

    if command == "notify":
        title = "电费监控：渠道自检"
        body = "收到这条说明通知渠道可用。"
        for channel in [ch for ch in cfg.get("channels") or [] if ch.get("enabled")]:
            ok, detail = notify.send(channel, title, body)
            _log(f"{channel.get('tag')}：" + ("成功" if ok else f"失败 {detail}"))
        return 0

    state_store = config.StateStore()
    history_store = HistoryStore()
    if not [u for u in cfg.get("users") or [] if u.get("username")]:
        _log(f"还没有配置任何用户。请直接启动程序打开 Web 面板配置，或编辑 {config.config_path()}")
        return 1

    if command == "login":
        use_browser = "--browser" in keys
        filter_keys = [k for k in keys if k != "--browser"]
        for user in _find(cfg, filter_keys):
            if use_browser:
                res = browser_login.login_via_browser(log=_log)
                client = Client(user, state_store.data, _log)
                client.import_cookies(res["cookies"])
                if res.get("fingerprint"):
                    user["fingerprint"] = res["fingerprint"]
                    config.save(cfg)
            else:
                _login(state_store.data, user)
        state_store.save()
        _log("会话已保存")
        return 0

    if command == "run":
        interval = max(1, int(float(cfg.get("intervalMinutes") or 30) * 60))
        while True:
            monitor.check_all(cfg, state_store, _log, history=history_store)
            state_store.save()
            _log(f"下次检查：{interval // 60} 分钟后")
            time.sleep(interval)

    for user in _find(cfg, keys):
        monitor.check_user(cfg, state_store, user, _log, history=history_store)
    state_store.save()
    return 0
