"""Frozen event contracts and thread-safe in-process EventBus for AgyDive."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field
import logging
import threading
import time
from typing import Any, Callable, Literal

_log = logging.getLogger("project_agy.agydive.events")

Mode = Literal["auto", "guide", "action", "pause"]
AgentState = Literal[
    "idle",
    "watching",
    "listening",
    "thinking",
    "acting",
    "guiding",
    "paused",
    "error",
]
DslVerb = Literal[
    "SAY",
    "MOVE",
    "POINT",
    "BOX",
    "CLICK",
    "DCLICK",
    "TCLICK",
    "RCLICK",
    "DRAG",
    "CIRCLE",
    "INFINITY",
    "PATH",
    "SCROLL",
    "SCROLL_TO",
    "CLICK_TEXT",
    "TREE",
    "WEB_SEARCH",
    "READ_PAGE",
    "TYPE",
    "KEY",
    "ZOOM",
    "WAIT",
    "WATCH",
    "VOL",
    "LAUNCH",
    "FOCUS",
    "ASK",
    "DONE",
]


# --- Voice -> Agent / Overlay ---


@dataclass(frozen=True)
class MicLevelEvent:
    """event = 'voice.level' (~33 Hz -> overlay.set_mic_level)."""

    level: float
    event: str = "voice.level"
    ts: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class SpeechStartEvent:
    """event = 'voice.speech_start' (barge-in + speculative pre-capture)."""

    event: str = "voice.speech_start"
    ts: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class SttPartialEvent:
    """event = 'voice.partial' (every ~500 ms while speaking)."""

    text: str
    event: str = "voice.partial"
    ts: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class SttFinalEvent:
    """event = 'voice.final' (triggers agent turn immediately)."""

    text: str
    lang: str = "ru"
    duration_ms: int = 0
    stt_ms: int = 0
    event: str = "voice.final"
    ts: float = field(default_factory=time.monotonic)


# --- HUD / Guard -> Agent ---


@dataclass(frozen=True)
class HudSubmitEvent:
    """event = 'hud.submit'."""

    text: str
    mode: Mode | None = None
    event: str = "hud.submit"
    ts: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class HudModeEvent:
    """event = 'hud.mode'."""

    mode: Mode
    event: str = "hud.mode"
    ts: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class HudMicToggleEvent:
    """event = 'hud.mic_toggle'."""

    active: bool
    event: str = "hud.mic_toggle"
    ts: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class HudStopEvent:
    """event = 'hud.stop'."""

    reason: str = "hud_button"
    event: str = "hud.stop"
    ts: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class UserOverrideEvent:
    """event = 'input.user_override' (physical mouse moved/clicked or emergency hotkey)."""

    dx: int
    dy: int
    kind: Literal["move", "click", "wheel", "hotkey"]
    reason: str = ""
    event: str = "input.user_override"
    ts: float = field(default_factory=time.monotonic)


# --- Engine -> Agent ---


@dataclass(frozen=True)
class FrameCapturedEvent:
    """event = 'screen.frame'."""

    frame_id: int
    jpeg_size_bytes: int
    image_size: tuple[int, int]
    screen_rect: tuple[int, int, int, int]
    cursor_norm: tuple[int, int]
    changed: bool
    mse: float
    capture_ms: float
    kind: Literal["full", "active_window", "cursor_zoom"] = "full"
    event: str = "screen.frame"
    ts: float = field(default_factory=time.monotonic)


# --- Model -> Agent -> Engine / Overlay ---


@dataclass(frozen=True)
class DslAction:
    """event = 'agent.action'. Coordinates are 0..1000 normalized (unless coord_mode='pixel')."""

    verb: DslVerb
    x: int | None = None
    y: int | None = None
    x2: int | None = None
    y2: int | None = None
    text: str = ""
    button: Literal["left", "right", "double", "triple", "middle"] = "left"
    delta: int = 0
    radius: int | None = None
    hold: bool = True
    points: tuple[tuple[int, int], ...] = ()
    raw_line: str = ""
    turn_id: int = 0
    coord_mode: Literal["norm", "pixel"] = "norm"
    event: str = "agent.action"
    ts: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class AgentTurnMetrics:
    """event = 'agent.metrics'."""

    turn_id: int
    model: str
    backend: Literal["acp", "gemini_direct"]
    capture_ms: float
    ttft_ms: float
    total_ms: float
    actions_executed: int
    escalated: bool = False
    event: str = "agent.metrics"
    ts: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class AgentStateEvent:
    """event = 'agent.state'."""

    state: AgentState
    mode: Mode
    status_text: str = ""
    latency_ms: int | None = None
    event: str = "agent.state"
    ts: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class SafetyPromptEvent:
    """event = 'safety.confirm_needed'."""

    action: DslAction
    reason: str
    risk: Literal["medium", "high"]
    event: str = "safety.confirm_needed"
    ts: float = field(default_factory=time.monotonic)


def event_to_dict(evt: Any) -> dict[str, Any]:
    """Serialize any frozen event dataclass to a JSON-friendly dictionary."""
    return asdict(evt)


EventHandler = Callable[[Any], None]


class EventBus:
    """Lightweight thread-safe publish/subscribe bus (zero socket overhead)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)

    def subscribe(self, event_name: str, handler: EventHandler) -> Callable[[], None]:
        """Subscribe to an event name (or '*' for all events). Returns unsubscribe fn."""
        with self._lock:
            self._handlers[event_name].append(handler)

        def _unsub() -> None:
            self.unsubscribe(event_name, handler)

        return _unsub

    def unsubscribe(self, event_name: str, handler: EventHandler) -> None:
        with self._lock:
            lst = self._handlers.get(event_name)
            if lst and handler in lst:
                lst.remove(handler)

    def emit(self, evt: Any) -> None:
        name = getattr(evt, "event", None)
        if not name:
            return
        with self._lock:
            targets = list(self._handlers.get(name, ())) + list(self._handlers.get("*", ()))
        for handler in targets:
            try:
                handler(evt)
            except Exception as exc:
                # Never let a subscriber exception break the reflex loop.
                _log.debug("EventBus subscriber failed for %s: %s", name, exc, exc_info=True)
                continue
