"""标准库 logging 封装：滚动文件日志 + 内存环形缓冲 + SSE 实时广播。"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

LOGGER_NAME = "uestc_energy"


class LogHub:
    """线程安全的日志缓存与订阅广播器。"""

    def __init__(self, maxlen: int = 500) -> None:
        self._lock = threading.Lock()
        self._entries: deque[dict[str, Any]] = deque(maxlen=max(50, maxlen))
        self._subscribers: list[queue.Queue[dict[str, Any]]] = []

    def publish(self, entry: dict[str, Any]) -> None:
        with self._lock:
            self._entries.append(entry)
            subscribers = list(self._subscribers)
        for sub in subscribers:
            try:
                sub.put_nowait(entry)
            except queue.Full:
                try:
                    sub.get_nowait()
                    sub.put_nowait(entry)
                except Exception:
                    pass

    def recent(self, limit: int | None = None) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._entries)
        if limit is not None and limit > 0:
            return items[-limit:]
        return items

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        sub: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=200)
        with self._lock:
            self._subscribers.append(sub)
        return sub

    def unsubscribe(self, sub: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            if sub in self._subscribers:
                self._subscribers.remove(sub)


class _HubHandler(logging.Handler):
    def __init__(self, hub: LogHub) -> None:
        super().__init__()
        self.hub = hub

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            ts = time.strftime("%H:%M:%S", time.localtime(record.created))
            self.hub.publish({
                "ts": ts,
                "level": record.levelname,
                "message": message,
                "line": f"{ts} {message}",
            })
        except Exception:
            self.handleError(record)


_DEFAULT_HUB = LogHub()
_CONFIGURED = False
_CONFIG_LOCK = threading.Lock()


def get_hub() -> LogHub:
    return _DEFAULT_HUB


def get_logger(name: str = LOGGER_NAME) -> logging.Logger:
    return logging.getLogger(name)


def setup_logging(log_dir: Path | None = None, console: bool = False) -> logging.Logger:
    """初始化全局日志（幂等）：滚动落盘 data/logs/app.log + 广播到 LogHub。"""
    global _CONFIGURED
    logger = logging.getLogger(LOGGER_NAME)
    with _CONFIG_LOCK:
        if _CONFIGURED:
            return logger
        logger.setLevel(logging.INFO)
        logger.propagate = False

        hub_handler = _HubHandler(_DEFAULT_HUB)
        logger.addHandler(hub_handler)

        if log_dir is not None:
            try:
                log_dir.mkdir(parents=True, exist_ok=True)
                file_handler = RotatingFileHandler(
                    log_dir / "app.log",
                    maxBytes=1_000_000,
                    backupCount=3,
                    encoding="utf-8",
                )
                file_handler.setFormatter(
                    logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
                )
                logger.addHandler(file_handler)
            except Exception:
                pass

        if console:
            stream_handler = logging.StreamHandler()
            stream_handler.setFormatter(logging.Formatter("[%(asctime)s] %(message)s", "%H:%M:%S"))
            logger.addHandler(stream_handler)

        _CONFIGURED = True
    return logger


def emit(message: str, level: int = logging.INFO) -> None:
    logger = logging.getLogger(LOGGER_NAME)
    if not logger.handlers:
        setup_logging()
    logger.log(level, str(message))


def reset_logging() -> None:
    """关闭并清理全局日志处理器（主要用于优雅退出与单元测试清理）。"""
    global _CONFIGURED
    logger = logging.getLogger(LOGGER_NAME)
    with _CONFIG_LOCK:
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass
        _CONFIGURED = False

