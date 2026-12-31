"""Typed configuration loader for AgyDive (defaults + JSON + env + CLI overrides)."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
import json
import logging
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any

from .events import Mode

_log = logging.getLogger("project_agy.agydive.config")

VALID_MODES: frozenset[str] = frozenset({"auto", "guide", "action", "pause"})
DEFAULT_SCOUT_MAX_EDGE = 960
DEFAULT_SESSION_MAX_IMAGES = 5


def find_default_agy_path() -> str:
    """Locate the installed `agy` CLI executable without hardcoding failure paths."""
    found = shutil.which("agy") or shutil.which("agy.exe")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidate = Path(local_app) / "agy" / "bin" / "agy.exe"
        if candidate.is_file():
            return str(candidate)
    return "agy"


def default_runtime_dir() -> str:
    """Return a dedicated empty directory for ACP session cwd."""
    local_app = os.environ.get("LOCALAPPDATA", "")
    base = Path(local_app) / "project-agy" / "agydive-cwd" if local_app else Path(tempfile.gettempdir()) / "project-agy-agydive-cwd"
    return str(base)


def get_gemini_api_key(explicit_key: str | None = None) -> str | None:
    """Read optional BYO Gemini API key from explicit value or env vars (never logs it)."""
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(name)
        if val and val.strip():
            return val.strip()
    return None


@dataclass
class AppConfig:
    """Complete runtime configuration for AgyDive."""

    # Model & transport routing
    model: str = "gemini-helium-low"
    fallback_model: str = "gemini-helium-xhigh"
    escalation_model: str = "gemini-helium-xhigh"
    escalate_after_unchanged: int = 3
    escalate_after_errors: int = 2
    escalation_timeout_s: float = 60.0
    agy_path: str = field(default_factory=find_default_agy_path)
    acp_cwd: str = field(default_factory=default_runtime_dir)
    session_rotate_turns: int = 24
    session_max_images: int = DEFAULT_SESSION_MAX_IMAGES
    acp_timeout_s: float = 20.0
    adaptive_thinking: bool = False

    # Optional BYO direct Gemini Flash streaming backend
    direct_gemini: bool = False
    direct_gemini_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: str | None = field(default=None, repr=False)

    # Behavior & safety
    mode: Mode = "auto"
    extra_system_prompt: str = ""
    max_steps: int = 16
    continuous_max_steps: int = 100
    watch_poll_interval_s: float = 0.25
    watch_timeout_s: float = 20.0
    watch_settle_s: float = 0.12
    move_threshold_px: int = 14
    esc_stops: bool = True
    settle_delay_ms: int = 35
    transition_settle_ms: int = 495  # AUTO workflows only, counted from the last pointer action.
    quick_finish: bool = True
    cursor_glide_ms: int = 25
    fast_path_enabled: bool = True
    uia_context_enabled: bool = True
    trace_logs: bool = True

    # Scout 960x540@q52 on 16:9 screens. Turbo stays at 640x360@q52.
    scout_max_edge: int = DEFAULT_SCOUT_MAX_EDGE
    scout_quality: int = 52
    turbo: bool = False
    turbo_max_edge: int = 640
    turbo_quality: int = 52
    dense_max_edge: int = 1280
    dense_quality: int = 68
    zoom_radius: int = 320
    zoom_quality: int = 85
    max_edge_override: int | None = None
    capture_backend: str = "auto"
    pre_capture_ttl_s: float = 1.5

    # Overlay
    overlay_enabled: bool = True
    exclude_from_capture: bool = True
    target_fps: int = 60
    hud_position: str = "bottom"
    bubble_fade_after_s: float = 5.0

    # Voice (quiet-first default; unified `voice` engine is managed externally by Project AGY)
    voice_enabled: bool = True
    tts_enabled: bool = False
    silent: bool = False
    language: str = "ru"

    # Global hotkeys (non-conflicting with typing)
    hotkey_toggle: str = "ctrl+alt+space"
    hotkey_stop: str = "pause"

    def __post_init__(self) -> None:
        m = str(self.mode).strip().lower()
        if m not in VALID_MODES:
            raise ValueError(f"Unsupported mode: {self.mode!r} (expected one of {sorted(VALID_MODES)})")
        self.mode = m  # type: ignore[assignment]
        self.language = "en" if str(self.language or "ru").strip().lower().startswith("en") else "ru"
        self.max_steps = max(1, min(32, int(self.max_steps)))
        self.transition_settle_ms = max(0, min(1000, int(self.transition_settle_ms)))
        self.continuous_max_steps = max(self.max_steps, min(200, int(self.continuous_max_steps)))
        self.watch_poll_interval_s = max(0.05, float(self.watch_poll_interval_s))
        self.watch_timeout_s = max(0.2, float(self.watch_timeout_s))
        self.watch_settle_s = max(0.0, float(self.watch_settle_s))
        self.session_rotate_turns = max(1, int(self.session_rotate_turns))
        self.session_max_images = max(1, int(self.session_max_images))
        self.scout_max_edge = max(320, int(self.scout_max_edge))
        self.turbo_max_edge = max(320, int(self.turbo_max_edge))
        self.turbo_quality = max(25, min(95, int(self.turbo_quality)))
        self.dense_max_edge = max(self.scout_max_edge, int(self.dense_max_edge))
        self.scout_quality = max(25, min(95, int(self.scout_quality)))
        self.dense_quality = max(25, min(95, int(self.dense_quality)))
        self.zoom_radius = max(120, min(640, int(self.zoom_radius)))
        self.zoom_quality = max(40, min(98, int(self.zoom_quality)))
        if self.max_edge_override is not None:
            self.max_edge_override = max(320, int(self.max_edge_override))
        if self.gemini_api_key is None:
            self.gemini_api_key = get_gemini_api_key()

    def scout_profile(self) -> tuple[int, int]:
        """Return (max_edge, jpeg_quality) for the fast scout/guidance pass."""
        if self.max_edge_override is not None:
            q = self.turbo_quality if self.turbo else self.scout_quality
            return (self.max_edge_override, q)
        if self.turbo:
            return (self.turbo_max_edge, self.turbo_quality)
        return (self.scout_max_edge, self.scout_quality)

    def dense_profile(self) -> tuple[int, int]:
        """Return (max_edge, jpeg_quality) for the dense text / tiny icon pass."""
        edge = self.max_edge_override if self.max_edge_override is not None else self.dense_max_edge
        return (edge, self.dense_quality)

    def safe_dict(self) -> dict[str, Any]:
        """Export config dictionary with secrets redacted."""
        out: dict[str, Any] = {}
        for f in fields(self):
            val = getattr(self, f.name)
            if f.name == "gemini_api_key":
                out[f.name] = "***" if val else None
            else:
                out[f.name] = val
        return out


def load_config(
    config_path: str | Path | None = None,
    overrides: dict[str, Any] | None = None,
) -> AppConfig:
    """Build AppConfig from defaults, optional JSON file, env vars, and explicit overrides."""
    valid_names = {f.name for f in fields(AppConfig)}
    data: dict[str, Any] = {}

    # 1. Optional JSON config file
    if config_path:
        p = Path(config_path)
        if p.is_file():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                _log.warning("Failed to load AgyDive config %s: %s (using defaults)", p, exc)
                raw = None
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if k in valid_names:
                        data[k] = v

    # 2. Safe env var overrides (never read unrelated CSRF/auth tokens)
    env_map: dict[str, tuple[str, Any]] = {
        "AGY_DIVE_MODEL": ("model", str),
        "AGY_DIVE_MODE": ("mode", str),
        "AGY_DIVE_DIRECT_MODEL": ("direct_gemini_model", str),
        "AGY_DIVE_AGY_PATH": ("agy_path", str),
        "AGY_DIVE_TTS": ("tts_enabled", lambda s: s.strip().lower() in {"1", "true", "yes", "on"}),
        "AGY_DIVE_DIRECT": ("direct_gemini", lambda s: s.strip().lower() in {"1", "true", "yes", "on"}),
        "AGY_DIVE_MAX_EDGE": ("max_edge_override", int),
        "AGY_DIVE_MAX_STEPS": ("max_steps", int),
    }
    for env_name, (cfg_key, conv) in env_map.items():
        raw_val = os.environ.get(env_name)
        if raw_val is not None and raw_val.strip() != "":
            try:
                data[cfg_key] = conv(raw_val)
            except (ValueError, TypeError) as exc:
                _log.warning("Ignoring invalid env var %s=%r: %s", env_name, raw_val, exc)

    # 3. Explicit overrides (e.g. CLI flags)
    if overrides:
        for k, v in overrides.items():
            if k in valid_names and v is not None:
                data[k] = v

    # 4. API key resolution (explicit override > JSON > env)
    data["gemini_api_key"] = get_gemini_api_key(data.get("gemini_api_key"))

    return AppConfig(**data)
