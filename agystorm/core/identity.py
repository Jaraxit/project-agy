"""Unified persona/actor registry and thread-safe IdentityTracker."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from enum import Enum
import threading
import time
from typing import Any, Iterator

from .events import EventBus


class Actor(str, Enum):
    """Canonical Project AGY actor identifiers."""

    ANTIGRAVITY = "antigravity"
    NEVADA = "nevada"
    AGYDIVE = "agydive"

    @classmethod
    def coerce(cls, value: "Actor | str | None", default: "Actor" = None) -> "Actor":  # type: ignore[assignment]
        if default is None:
            default = cls.NEVADA
        if isinstance(value, cls):
            return value
        if not value:
            return default
        norm = str(value).strip().lower()
        if norm.startswith("nevada") or norm.startswith("невад"):
            return cls.NEVADA
        if norm in (
            "agydive", "dive", "skydive", "agy_dive", "agy-dive",
            "агидайв", "аги дайв", "эйджи дайв", "эджи дайв", "аджи дайв", "скайдайв", "дайв",
        ):
            return cls.AGYDIVE
        if norm in ("antigravity", "agy", "phone", "agent", "антигравити"):
            return cls.ANTIGRAVITY
        try:
            return cls(norm)
        except ValueError:
            return default


SILENT_COLOR = "#64748B"
_UNSET: Any = object()

ACTOR_META: dict[str, dict[str, str]] = {
    Actor.ANTIGRAVITY.value: {
        "id": Actor.ANTIGRAVITY.value,
        "label_en": "ANTIGRAVITY",
        "label_ru": "ANTIGRAVITY",
        "color": "#7C5CFC",
        "silent_color": SILENT_COLOR,
        "icon": "bolt",
        "glyph": "⚡",
        "description_ru": "Основной ИИ-агент и чат (Antigravity)",
        "description_en": "Primary AI coding & reasoning agent",
    },
    Actor.NEVADA.value: {
        "id": Actor.NEVADA.value,
        "label_en": "NEVADA",
        "label_ru": "NEVADA",
        "color": "#00C2A8",
        "silent_color": SILENT_COLOR,
        "icon": "mic",
        "glyph": "🎙",
        "description_ru": "Быстрый голосовой и системный ассистент",
        "description_en": "Fast voice & desktop assistant",
    },
    Actor.AGYDIVE.value: {
        "id": Actor.AGYDIVE.value,
        "label_en": "AGYDIVE",
        "label_ru": "AGYDIVE",
        "color": "#FF8A00",
        "silent_color": SILENT_COLOR,
        "icon": "dive",
        "glyph": "🪂",
        "description_ru": "Визуальный агент управления экраном",
        "description_en": "Visual computer-use screen agent",
    },
}


_ASSISTANT_NAME: str = "Nevada"


def set_assistant_name(name: str | None) -> str:
    """Update the display name used for the ``nevada`` actor (keeps wire ID ``'nevada'`` intact)."""
    global _ASSISTANT_NAME
    cleaned = " ".join(str(name or "").strip().split())[:32]
    _ASSISTANT_NAME = cleaned or "Nevada"
    return _ASSISTANT_NAME


def get_assistant_name() -> str:
    """Return the active display name for the ``nevada`` actor (default ``'Nevada'``)."""
    return _ASSISTANT_NAME


def get_actor_meta(actor: Actor | str, silent: bool = False) -> dict[str, str]:
    """Return UI metadata for an actor, applying custom assistant name and silent tint."""
    resolved = Actor.coerce(actor)
    base = dict(ACTOR_META[resolved.value])
    base["active_color"] = SILENT_COLOR if silent else base["color"]
    if resolved == Actor.NEVADA:
        if silent:
            base["label_ru"] = "AGYQUICKTASK"
            base["label_en"] = "AGYQUICKTASK"
            base["display_label"] = "AGYQUICKTASK"
        else:
            up = _ASSISTANT_NAME.upper()
            base["label_ru"] = up
            base["label_en"] = up
            base["display_label"] = up
    else:
        base["display_label"] = base["label_ru"]
    return base


def format_chain_label(
    actor: Actor | str,
    parent: str | None = None,
    silent: bool = False,
    source: str | None = None,
) -> str:
    """Build a crisp breadcrumb label such as ``"AGYQUICKTASK → AGYDIVE"``."""
    parts: list[str] = []

    if source and str(source).strip().lower() == "phone":
        if not parent or str(parent).strip().lower() != "phone":
            parts.append("PHONE")

    if parent:
        p_norm = str(parent).strip().lower()
        if p_norm in ("nevada", "nevada_silent", "agyquicktask"):
            p_label = "AGYQUICKTASK" if (silent or p_norm in ("nevada_silent", "agyquicktask")) else _ASSISTANT_NAME.upper()
            parts.append(p_label)
        elif p_norm in ("agydive", "dive", "skydive"):
            parts.append("AGYDIVE")
        elif p_norm in ("antigravity", "agy"):
            parts.append("ANTIGRAVITY")
        elif p_norm == "phone":
            if "PHONE" not in parts:
                parts.append("PHONE")
        else:
            parts.append(p_norm.upper())

    resolved = Actor.coerce(actor)
    if resolved == Actor.NEVADA:
        a_label = "AGYQUICKTASK" if silent else _ASSISTANT_NAME.upper()
    else:
        a_label = resolved.value.upper()

    if not parts or parts[-1] != a_label:
        parts.append(a_label)

    return " → ".join(parts)


@dataclass(frozen=True)
class IdentitySnapshot:
    """Immutable point-in-time snapshot of the active Project AGY actor."""

    actor: str = Actor.NEVADA.value
    parent: str | None = None
    silent: bool = False
    source: str = "system"
    state: str = "idle"
    task: str = ""
    step: int = 0
    total_steps: int = 0
    updated_at: float = 0.0
    chain_label: str = "NEVADA"
    color: str = "#00C2A8"
    icon: str = "mic"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class IdentityTracker:
    """Thread-safe tracker of the currently active persona/delegation chain.

    Emits ``"identity.changed"`` on the attached :class:`EventBus` whenever any
    field changes.
    """

    def __init__(
        self,
        event_bus: EventBus | None = None,
        initial_actor: Actor | str = Actor.NEVADA,
        silent: bool = False,
    ) -> None:
        self._lock = threading.RLock()
        self._event_bus = event_bus
        self._stack: list[IdentitySnapshot] = []
        actor = Actor.coerce(initial_actor)
        meta = get_actor_meta(actor, silent=silent)
        self._current = IdentitySnapshot(
            actor=actor.value,
            parent=None,
            silent=bool(silent),
            source="system",
            state="idle",
            task="",
            step=0,
            total_steps=0,
            updated_at=time.time(),
            chain_label=format_chain_label(actor, parent=None, silent=bool(silent)),
            color=meta["active_color"],
            icon=meta["icon"],
        )

    def attach_bus(self, event_bus: EventBus | None) -> None:
        with self._lock:
            self._event_bus = event_bus

    def snapshot(self) -> dict[str, Any]:
        """Return a copy of the current identity snapshot as a plain dict."""
        with self._lock:
            return self._current.to_dict()

    def snapshot_obj(self) -> IdentitySnapshot:
        """Return the current immutable :class:`IdentitySnapshot`."""
        with self._lock:
            return self._current

    def _build_snapshot(
        self,
        *,
        actor: Actor | str,
        parent: str | None,
        silent: bool,
        source: str,
        state: str,
        task: str,
        step: int,
        total_steps: int,
    ) -> IdentitySnapshot:
        resolved = Actor.coerce(actor)
        eff_silent = bool(silent)
        meta = get_actor_meta(resolved, silent=eff_silent)
        return IdentitySnapshot(
            actor=resolved.value,
            parent=(str(parent).strip().lower() if parent else None),
            silent=eff_silent,
            source=str(source or "system"),
            state=str(state or "idle"),
            task=str(task or ""),
            step=max(0, int(step)),
            total_steps=max(0, int(total_steps)),
            updated_at=time.time(),
            chain_label=format_chain_label(
                resolved,
                parent=parent,
                silent=eff_silent,
                source=source,
            ),
            color=meta["active_color"],
            icon=meta["icon"],
        )

    def _emit(self, snap: IdentitySnapshot) -> None:
        bus = self._event_bus
        if bus is not None:
            bus.emit("identity.changed", snap.to_dict())

    def set(
        self,
        actor: Actor | str | None = None,
        *,
        parent: Any = _UNSET,
        silent: bool | None = None,
        source: str | None = None,
        state: str | None = None,
        task: str | None = None,
        step: int | None = None,
        total_steps: int | None = None,
        keep_parent: bool = False,
        force_emit: bool = False,
    ) -> dict[str, Any]:
        """Update the current identity and emit ``"identity.changed"`` if changed."""
        with self._lock:
            cur = self._current
            eff_actor = cur.actor if actor is None else Actor.coerce(actor).value
            if parent is _UNSET:
                eff_parent = cur.parent if keep_parent else None
            else:
                eff_parent = parent
            eff_silent = cur.silent if silent is None else bool(silent)
            eff_source = cur.source if source is None else source
            eff_state = cur.state if state is None else state
            eff_task = cur.task if task is None else task
            eff_step = cur.step if step is None else int(step)
            eff_total = cur.total_steps if total_steps is None else int(total_steps)

            new_snap = self._build_snapshot(
                actor=eff_actor,
                parent=eff_parent,
                silent=eff_silent,
                source=eff_source,
                state=eff_state,
                task=eff_task,
                step=eff_step,
                total_steps=eff_total,
            )

            changed = (
                new_snap.actor != cur.actor
                or new_snap.parent != cur.parent
                or new_snap.silent != cur.silent
                or new_snap.source != cur.source
                or new_snap.state != cur.state
                or new_snap.task != cur.task
                or new_snap.step != cur.step
                or new_snap.total_steps != cur.total_steps
                or new_snap.chain_label != cur.chain_label
                or new_snap.color != cur.color
            )
            self._current = new_snap

        if changed or force_emit:
            self._emit(new_snap)
        return new_snap.to_dict()

    def update(self, **kwargs: Any) -> dict[str, Any]:
        """Partial update helper preserving omitted fields (incl. ``parent``).

        Passing ``parent=None`` explicitly clears ``parent``; omitting ``parent``
        preserves the current parent.
        """
        kwargs.setdefault("keep_parent", True)
        return self.set(**kwargs)

    def push(
        self,
        actor: Actor | str,
        *,
        parent: str | None = None,
        silent: bool | None = None,
        source: str | None = None,
        state: str = "working",
        task: str = "",
        step: int = 0,
        total_steps: int = 0,
    ) -> dict[str, Any]:
        """Push the current identity onto a stack and switch to a delegated actor."""
        with self._lock:
            prev = self._current
            self._stack.append(prev)
            eff_parent = prev.actor if parent is None else parent
            eff_silent = prev.silent if silent is None else bool(silent)
            eff_source = prev.source if source is None else source
            new_snap = self._build_snapshot(
                actor=actor,
                parent=eff_parent,
                silent=eff_silent,
                source=eff_source,
                state=state,
                task=task,
                step=step,
                total_steps=total_steps,
            )
            self._current = new_snap

        self._emit(new_snap)
        return new_snap.to_dict()

    def pop(self) -> dict[str, Any]:
        """Restore the previously pushed identity snapshot."""
        with self._lock:
            if not self._stack:
                cur = self._current
                restored = self._build_snapshot(
                    actor=cur.actor,
                    parent=None,
                    silent=cur.silent,
                    source="system",
                    state="idle",
                    task="",
                    step=0,
                    total_steps=0,
                )
            else:
                prev = self._stack.pop()
                restored = IdentitySnapshot(
                    actor=prev.actor,
                    parent=prev.parent,
                    silent=prev.silent,
                    source=prev.source,
                    state=prev.state,
                    task=prev.task,
                    step=prev.step,
                    total_steps=prev.total_steps,
                    updated_at=time.time(),
                    chain_label=prev.chain_label,
                    color=prev.color,
                    icon=prev.icon,
                )
            self._current = restored

        self._emit(restored)
        return restored.to_dict()

    def restore(self, snap: dict[str, Any] | IdentitySnapshot) -> dict[str, Any]:
        """Restore from a previously captured snapshot dict or dataclass."""
        if isinstance(snap, IdentitySnapshot):
            data = snap.to_dict()
        else:
            data = dict(snap)
        return self.set(
            actor=data.get("actor", Actor.NEVADA.value),
            parent=data.get("parent"),
            silent=bool(data.get("silent", False)),
            source=str(data.get("source", "system")),
            state=str(data.get("state", "idle")),
            task=str(data.get("task", "")),
            step=int(data.get("step", 0)),
            total_steps=int(data.get("total_steps", 0)),
            keep_parent=False,
        )

    @contextmanager
    def scope(
        self,
        actor: Actor | str,
        *,
        parent: str | None = None,
        silent: bool | None = None,
        source: str | None = None,
        state: str = "working",
        task: str = "",
        step: int = 0,
        total_steps: int = 0,
    ) -> Iterator[dict[str, Any]]:
        """Context manager that pushes a delegated actor and restores it on exit."""
        snap = self.push(
            actor,
            parent=parent,
            silent=silent,
            source=source,
            state=state,
            task=task,
            step=step,
            total_steps=total_steps,
        )
        try:
            yield snap
        finally:
            self.pop()


__all__ = [
    "ACTOR_META",
    "Actor",
    "IdentitySnapshot",
    "IdentityTracker",
    "SILENT_COLOR",
    "format_chain_label",
    "get_actor_meta",
]
