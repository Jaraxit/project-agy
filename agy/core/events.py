"""Thread-safe + asyncio-friendly EventBus and rotating UTF-8 logger setup."""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path
import threading
import time
from typing import Any, Callable

EventCallback = Callable[[str, dict[str, Any]], Any]

_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_LOG_DATEFMT = "%Y-%m-%d %H:%M:%S"
_LOGGER_NAME = "project_agy"
_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
_BACKUP_COUNT = 5


def setup_logging(
    logs_dir: str | Path,
    level: int = logging.INFO,
    filename: str = "project_agy.log",
    console: bool = True,
) -> logging.Logger:
    """Configure rotating UTF-8 file logging (5 MB x 5 backups) for Project AGY."""
    logs_path = Path(logs_dir)
    logs_path.mkdir(parents=True, exist_ok=True)
    log_file = logs_path / filename

    root_logger = logging.getLogger(_LOGGER_NAME)
    root_logger.setLevel(level)
    root_logger.propagate = False

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_LOG_DATEFMT)

    target_resolved = str(log_file.resolve())
    has_file_handler = any(
        isinstance(h, RotatingFileHandler)
        and str(Path(h.baseFilename).resolve()) == target_resolved
        for h in root_logger.handlers
    )
    if not has_file_handler:
        fh = RotatingFileHandler(
            log_file,
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
            delay=True,
        )
        fh.setLevel(level)
        fh.setFormatter(formatter)
        root_logger.addHandler(fh)

    if console:
        has_console = any(
            isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
            for h in root_logger.handlers
        )
        if not has_console:
            sh = logging.StreamHandler()
            sh.setLevel(level)
            sh.setFormatter(formatter)
            root_logger.addHandler(sh)

    return root_logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Return a child logger under the ``project_agy`` namespace."""
    if not name:
        return logging.getLogger(_LOGGER_NAME)
    if name == _LOGGER_NAME or name.startswith(f"{_LOGGER_NAME}."):
        return logging.getLogger(name)
    return logging.getLogger(f"{_LOGGER_NAME}.{name}")


class _Subscription:
    __slots__ = ("callback", "topic", "loop")

    def __init__(
        self,
        callback: EventCallback,
        topic: str | None,
        loop: asyncio.AbstractEventLoop | None,
    ) -> None:
        self.callback = callback
        self.topic = topic
        self.loop = loop


class EventBus:
    """Thread-safe and asyncio-friendly in-process publish/subscribe bus.

    Maintains a 500-event ring buffer for diagnostics, dashboards, and replay.
    Subscribers may be synchronous functions or coroutine functions; async
    subscribers are scheduled onto their captured/configured event loop.
    """

    def __init__(self, maxlen: int = 500) -> None:
        self._lock = threading.RLock()
        self._seq = 0
        self._buffer: deque[dict[str, Any]] = deque(maxlen=max(1, int(maxlen)))
        self._subs: list[_Subscription] = []
        self._loop: asyncio.AbstractEventLoop | None = None
        self._logger = get_logger("events")

    def attach_loop(self, loop: asyncio.AbstractEventLoop | None) -> None:
        """Bind a default asyncio event loop for scheduling async subscribers."""
        with self._lock:
            self._loop = loop

    def subscribe(
        self,
        cb: EventCallback,
        topic: str | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> EventCallback:
        """Subscribe ``cb(topic, payload)`` to all events or a specific topic.

        Topics may be exact (e.g. ``"identity.changed"``) or prefix wildcards
        ending with ``"*"`` (e.g. ``"agydive.*"``).
        """
        bound_loop = loop
        if bound_loop is None and inspect.iscoroutinefunction(cb):
            try:
                bound_loop = asyncio.get_running_loop()
            except RuntimeError:
                bound_loop = None

        with self._lock:
            if not any(s.callback is cb and s.topic == topic for s in self._subs):
                self._subs.append(_Subscription(cb, topic, bound_loop))
        return cb

    def unsubscribe(self, cb: EventCallback, topic: str | None = None) -> int:
        """Unsubscribe ``cb`` (all matching topics when ``topic`` is None)."""
        with self._lock:
            before = len(self._subs)
            if topic is None:
                self._subs = [s for s in self._subs if s.callback is not cb]
            else:
                self._subs = [
                    s for s in self._subs if not (s.callback is cb and s.topic == topic)
                ]
            return before - len(self._subs)

    @staticmethod
    def _matches(pattern: str | None, topic: str) -> bool:
        if pattern is None or pattern == "*":
            return True
        if pattern.endswith("*"):
            return topic.startswith(pattern[:-1])
        return pattern == topic

    def emit(self, topic: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Publish an event synchronously, notifying all matching subscribers."""
        data = dict(payload) if payload is not None else {}
        ts = time.time()

        with self._lock:
            self._seq += 1
            record: dict[str, Any] = {
                "seq": self._seq,
                "topic": str(topic),
                "ts": ts,
                "payload": data,
            }
            if record["topic"] != "voice.level":
                self._buffer.append(record)
            targets = [s for s in self._subs if self._matches(s.topic, record["topic"])]
            default_loop = self._loop

        for sub in targets:
            try:
                if inspect.iscoroutinefunction(sub.callback):
                    target_loop = sub.loop or default_loop
                    if target_loop is not None and not target_loop.is_closed():
                        topic_arg = record["topic"]
                        payload_arg = dict(data)
                        cb_ref = sub.callback
                        try:
                            target_loop.call_soon_threadsafe(
                                lambda _lp=target_loop, _cb=cb_ref, _t=topic_arg, _p=payload_arg: _lp.create_task(_cb(_t, _p))
                            )
                        except RuntimeError:
                            self._logger.debug(
                                "Event loop closed while scheduling async subscriber on topic %s", topic
                            )
                    else:
                        self._logger.debug(
                            "No running loop for async subscriber on topic %s", topic
                        )
                else:
                    res = sub.callback(record["topic"], dict(data))
                    if inspect.isawaitable(res):
                        target_loop = sub.loop or default_loop
                        if target_loop is not None and not target_loop.is_closed():
                            try:
                                target_loop.call_soon_threadsafe(
                                    lambda _lp=target_loop, _coro=res: _lp.create_task(_coro)  # type: ignore[arg-type]
                                )
                            except RuntimeError:
                                if inspect.iscoroutine(res):
                                    res.close()
                                self._logger.debug(
                                    "Event loop closed while scheduling awaitable on topic %s", topic
                                )
                        elif inspect.iscoroutine(res):
                            res.close()
            except Exception:
                self._logger.exception("EventBus subscriber error on topic %s", topic)

        return record

    def recent(self, limit: int = 100, topic: str | None = None) -> list[dict[str, Any]]:
        """Return up to ``limit`` most recent events (oldest -> newest)."""
        lim = max(0, int(limit))
        if lim == 0:
            return []
        with self._lock:
            items = list(self._buffer)
        if topic is not None:
            items = [e for e in items if self._matches(topic, e["topic"])]
        if len(items) > lim:
            items = items[-lim:]
        return [
            {
                "seq": e["seq"],
                "topic": e["topic"],
                "ts": e["ts"],
                "payload": dict(e["payload"]),
            }
            for e in items
        ]

    def clear(self) -> None:
        """Clear the ring buffer (keeps subscribers)."""
        with self._lock:
            self._buffer.clear()


__all__ = [
    "EventBus",
    "EventCallback",
    "get_logger",
    "setup_logging",
]
