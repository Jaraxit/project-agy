"""Unified Project AGY configuration, atomic persistence, migration, and hot reload."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import secrets
import shutil
import threading
import time
from typing import Any, Callable

from .events import get_logger

_DEFAULT_ROOT = Path(__file__).resolve().parent.parent
_LEGACY_AGY_PHONE_CONFIG = (
    Path.home() / ".gemini" / "antigravity" / "scratch" / "agy-phone" / "server" / "data" / "config.json"
)
_DEFAULT_AGY_EXE = (
    Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    / "agy"
    / "bin"
    / "agy.exe"
)

DEFAULT_WAKE_WORDS = [
    "невада",
    "эй невада",
    "слушай невада",
    "nevada",
    "агидайв",
    "agydive",
]

_SAFE_MIGRATION_FIELDS = (
    "pairingToken",
    "activeConversationId",
    "publicUrl",
    "allowPcCommands",
    "agyPath",
    "workspaceDir",
    "language",
    "agyMode",
)


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    encoded = json.dumps(data, ensure_ascii=False, indent=2)
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(encoded)
            fh.flush()
            os.fsync(fh.fileno())
        last_err: Exception | None = None
        for attempt in range(4):
            try:
                os.replace(tmp, path)
                last_err = None
                break
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.025 * (attempt + 1))
        if last_err is not None:
            raise last_err
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _parse_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on", "да"):
        return True
    if text in ("0", "false", "no", "off", "нет"):
        return False
    return default


def _parse_list(value: Any, default: list[str]) -> list[str]:
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    if isinstance(value, str):
        parts = [p.strip() for p in value.split(",") if p.strip()]
        return parts or list(default)
    return list(default)


def _default_agy_path() -> str:
    if _DEFAULT_AGY_EXE.exists():
        return str(_DEFAULT_AGY_EXE)
    found = shutil.which("agy")
    return found or str(_DEFAULT_AGY_EXE)


@dataclass(frozen=True)
class ProjectPaths:
    """Canonical directory and file paths rooted at ``Project AGY``."""

    ROOT: Path
    DATA_DIR: Path
    MODELS_DIR: Path
    LOGS_DIR: Path
    SCREENSHOTS_DIR: Path
    CONFIG_PATH: Path
    HISTORY_PATH: Path
    RUNTIME_PATH: Path
    TASKS_PATH: Path
    APK_PATH: Path

    @classmethod
    def from_root(cls, root: str | Path | None = None) -> "ProjectPaths":
        base = Path(root).resolve() if root else _DEFAULT_ROOT
        data = base / "data"
        return cls(
            ROOT=base,
            DATA_DIR=data,
            MODELS_DIR=base / "models",
            LOGS_DIR=data / "logs",
            SCREENSHOTS_DIR=data / "screenshots",
            CONFIG_PATH=data / "config.json",
            HISTORY_PATH=data / "history.json",
            RUNTIME_PATH=data / "runtime.json",
            TASKS_PATH=data / "tasks.json",
            APK_PATH=base / "AgyPhone.apk",
        )

    def ensure_dirs(self) -> None:
        for p in (self.DATA_DIR, self.LOGS_DIR, self.SCREENSHOTS_DIR):
            p.mkdir(parents=True, exist_ok=True)


paths = ProjectPaths.from_root()


# Maps snake_case aliases and env suffixes to canonical camelCase config keys.
_ALIAS_MAP: dict[str, str] = {
    "host": "host",
    "port": "port",
    "pairing_token": "pairingToken",
    "pairingtoken": "pairingToken",
    "agy_path": "agyPath",
    "agypath": "agyPath",
    "voice_model": "voiceModel",
    "voicemodel": "voiceModel",
    "fallback_model": "fallbackModel",
    "fallbackmodel": "fallbackModel",
    "escalation_model": "fallbackModel",
    "escalationmodel": "fallbackModel",
    "dive_model": "diveModel",
    "divemodel": "diveModel",
    "dive_deep_model": "diveDeepModel",
    "divedeepmodel": "diveDeepModel",
    "scout_model": "scoutModel",
    "scoutmodel": "scoutModel",
    "scout_deep_model": "scoutDeepModel",
    "scoutdeepmodel": "scoutDeepModel",
    "scout_activity_level": "scoutActivityLevel",
    "scoutactivitylevel": "scoutActivityLevel",
    "scout_monitoring_power": "scoutMonitoringPower",
    "scoutmonitoringpower": "scoutMonitoringPower",
    "scout_pc_scan_enabled": "scoutPcScanEnabled",
    "scoutpcscanenabled": "scoutPcScanEnabled",
    "scout_news_enabled": "scoutNewsEnabled",
    "scoutnewsenabled": "scoutNewsEnabled",
    "scout_push_enabled": "scoutPushEnabled",
    "scoutpushenabled": "scoutPushEnabled",
    "scout_screenshots_enabled": "scoutScreenshotsEnabled",
    "scout_idle_delegation_enabled": "scoutIdleDelegationEnabled",
    "scoutscreenshotsenabled": "scoutScreenshotsEnabled",
    "scoutidledelegationenabled": "scoutIdleDelegationEnabled",
    "call_model": "callModel",
    "callmodel": "callModel",
    "chat_model": "chatModel",
    "chatmodel": "chatModel",
    "agy_mode": "agyMode",
    "agymode": "agyMode",
    "agydive_mode": "agydiveMode",
    "agydiveMode": "agydiveMode",
    "agydivemode": "agydiveMode",
    "stt_engine": "sttEngine",
    "sttengine": "sttEngine",
    "tts_provider": "ttsProvider",
    "ttsprovider": "ttsProvider",
    "voice_name": "voiceName",
    "voicename": "voiceName",
    "voice_rate": "voiceRate",
    "voicerate": "voiceRate",
    "language": "language",
    "nevada_silent": "nevadaSilent",
    "nevadasilent": "nevadaSilent",
    "gaming_mode": "gamingMode",
    "gamingmode": "gamingMode",
    "auto_gaming_mode": "autoGamingMode",
    "autogamingmode": "autoGamingMode",
    "auto_gaming_threshold": "autoGamingThreshold",
    "autogamingthreshold": "autoGamingThreshold",
    "wake_enabled": "wakeEnabled",
    "wakeenabled": "wakeEnabled",
    "wake_engine": "wakeEngine",
    "wakeengine": "wakeEngine",
    "wake_actors": "wakeActors",
    "wakeactors": "wakeActors",
    "wake_words": "wakeWords",
    "wakewords": "wakeWords",
    "overlay_enabled": "overlayEnabled",
    "overlayenabled": "overlayEnabled",
    "tray_enabled": "trayEnabled",
    "trayenabled": "trayEnabled",
    "allow_pc_commands": "allowPcCommands",
    "allowpccommands": "allowPcCommands",
    "workspace_dir": "workspaceDir",
    "workspacedir": "workspaceDir",
    "public_url": "publicUrl",
    "publicurl": "publicUrl",
    "active_conversation_id": "activeConversationId",
    "activeconversationid": "activeConversationId",
    "active_actor": "activeActor",
    "activeactor": "activeActor",
    "chimes_enabled": "chimesEnabled",
    "chimesenabled": "chimesEnabled",
    "models_dir": "modelsDir",
    "modelsdir": "modelsDir",
    "edition": "edition",
    "theme": "theme",
    "low_spec": "lowSpec",
    "lowspec": "lowSpec",
    "disable_xhigh": "disableXhigh",
    "disablexhigh": "disableXhigh",
    "reduced_effects": "reducedEffects",
    "reducedeffects": "reducedEffects",
    "cpu_only": "cpuOnly",
    "cpuonly": "cpuOnly",
    "gigaam_threads": "gigaamThreads",
    "gigaamthreads": "gigaamThreads",
    "enable_denoiser": "enableDenoiser",
    "enabledenoiser": "enableDenoiser",
    "enable_silero_gate": "enableSileroGate",
    "enablesilerogate": "enableSileroGate",
    "whisper_beam_size": "whisperBeamSize",
    "whisperbeamsize": "whisperBeamSize",
    "assistant_name": "assistantName",
    "assistantname": "assistantName",
    "nevada_name": "assistantName",
    "nevadaname": "assistantName",
    "ui_language": "uiLanguage",
    "uilanguage": "uiLanguage",
    "ui_lang": "uiLanguage",
    "modules": "modules",
    "disabled_mcp_tools": "disabledMcpTools",
    "disabledmcptools": "disabledMcpTools",
    "disabledMcpTools": "disabledMcpTools",
    "prompt_enabled": "promptEnabled",
    "promptenabled": "promptEnabled",
    "prompt_modules": "promptModules",
    "promptmodules": "promptModules",
    "prompt_section_texts": "promptSectionTexts",
    "promptsectiontexts": "promptSectionTexts",
    "prompt_custom_text": "promptCustomText",
    "promptcustomtext": "promptCustomText",
    "update_repo": "updateRepo",
    "updaterepo": "updateRepo",
    "update_github_token": "updateGithubToken",
    "updategithubtoken": "updateGithubToken",
}

_ENV_MAP: dict[str, tuple[str, str]] = {
    "PROJECT_AGY_HOST": ("host", "str"),
    "PROJECT_AGY_PORT": ("port", "int"),
    "PROJECT_AGY_TOKEN": ("pairingToken", "str"),
    "PROJECT_AGY_PAIRING_TOKEN": ("pairingToken", "str"),
    "PROJECT_AGY_AGY_PATH": ("agyPath", "str"),
    "PROJECT_AGY_VOICE_MODEL": ("voiceModel", "str"),
    "PROJECT_AGY_FALLBACK_MODEL": ("fallbackModel", "str"),
    "PROJECT_AGY_ESCALATION_MODEL": ("fallbackModel", "str"),
    "PROJECT_AGY_CHAT_MODEL": ("chatModel", "str"),
    "PROJECT_AGY_AGY_MODE": ("agyMode", "str"),
    "PROJECT_AGY_AGYDIVE_MODE": ("agydiveMode", "str"),
    "PROJECT_AGY_STT_ENGINE": ("sttEngine", "str"),
    "PROJECT_AGY_TTS_PROVIDER": ("ttsProvider", "str"),
    "PROJECT_AGY_VOICE_NAME": ("voiceName", "str"),
    "PROJECT_AGY_VOICE_RATE": ("voiceRate", "str"),
    "PROJECT_AGY_LANGUAGE": ("language", "str"),
    "PROJECT_AGY_NEVADA_SILENT": ("nevadaSilent", "bool"),
    "PROJECT_AGY_GAMING_MODE": ("gamingMode", "bool"),
    "PROJECT_AGY_WAKE_ENABLED": ("wakeEnabled", "bool"),
    "PROJECT_AGY_WAKE_ENGINE": ("wakeEngine", "str"),
    "PROJECT_AGY_WAKE_WORDS": ("wakeWords", "list"),
    "PROJECT_AGY_OVERLAY_ENABLED": ("overlayEnabled", "bool"),
    "PROJECT_AGY_TRAY_ENABLED": ("trayEnabled", "bool"),
    "PROJECT_AGY_ALLOW_PC_COMMANDS": ("allowPcCommands", "bool"),
    "PROJECT_AGY_WORKSPACE_DIR": ("workspaceDir", "str"),
    "PROJECT_AGY_PUBLIC_URL": ("publicUrl", "str"),
    "PROJECT_AGY_ACTIVE_CONVERSATION_ID": ("activeConversationId", "str"),
    "PROJECT_AGY_ACTIVE_ACTOR": ("activeActor", "str"),
    "PROJECT_AGY_CHIMES_ENABLED": ("chimesEnabled", "bool"),
    "PROJECT_AGY_MODELS_DIR": ("modelsDir", "str"),
    "PROJECT_AGY_EDITION": ("edition", "str"),
    "PROJECT_AGY_THEME": ("theme", "str"),
    "PROJECT_AGY_LOW_SPEC": ("lowSpec", "bool"),
    "PROJECT_AGY_DISABLE_XHIGH": ("disableXhigh", "bool"),
    "PROJECT_AGY_REDUCED_EFFECTS": ("reducedEffects", "bool"),
    "PROJECT_AGY_CPU_ONLY": ("cpuOnly", "bool"),
    "PROJECT_AGY_GIGAAM_THREADS": ("gigaamThreads", "int"),
    "PROJECT_AGY_ENABLE_DENOISER": ("enableDenoiser", "bool"),
    "PROJECT_AGY_ENABLE_SILERO_GATE": ("enableSileroGate", "bool"),
    "PROJECT_AGY_WHISPER_BEAM_SIZE": ("whisperBeamSize", "int"),
    "PROJECT_AGY_ASSISTANT_NAME": ("assistantName", "str"),
    "PROJECT_AGY_UI_LANGUAGE": ("uiLanguage", "str"),
}


@dataclass
class ProjectAgyConfig:
    """Single source of truth for Project AGY runtime settings.

    Stored atomically as UTF-8 JSON at ``data/config.json``. Never hardcodes a
    pairing token in source: migrates safely from legacy AgyPhone config on
    first creation or generates a fresh CSPRNG token via ``secrets.token_urlsafe(16)``.
    """

    host: str = "0.0.0.0"
    port: int = 8765
    pairingToken: str = field(default_factory=lambda: secrets.token_urlsafe(16))
    agyPath: str = field(default_factory=_default_agy_path)
    voiceModel: str = "gemini-helium-low"
    fallbackModel: str = "gemini-helium-xhigh"
    diveModel: str = ""
    diveDeepModel: str = ""
    scoutModel: str = "gemini-helium-low"
    scoutDeepModel: str = "gemini-helium-xhigh"
    scoutActivityLevel: str = "medium"
    scoutMonitoringPower: str = "medium"
    scoutPcScanEnabled: bool = True
    scoutNewsEnabled: bool = True
    scoutPushEnabled: bool = True
    scoutScreenshotsEnabled: bool = False
    scoutIdleDelegationEnabled: bool = False
    callModel: str = ""
    chatModel: str = "gemini-helium-low"
    agyMode: str = "auto"
    agydiveMode: str = "auto"
    sttEngine: str = "tinyasr"
    ttsProvider: str = "silero"
    voiceName: str = "baya"
    voiceRate: str = "+0%"
    language: str = "ru-RU"
    nevadaSilent: bool = False
    gamingMode: bool = False
    autoGamingMode: bool = True
    autoGamingThreshold: int = 60
    wakeEnabled: bool = True
    wakeEngine: str = "tinyasr"  # "tinyasr" (default CPU EN/RU/UK) | "whisper" (CUDA + GigaAM verify) | "gigaam" (CPU RU)
    wakeActors: list[str] = field(default_factory=lambda: ["nevada"])
    wakeWords: list[str] = field(default_factory=lambda: list(DEFAULT_WAKE_WORDS))
    overlayEnabled: bool = True
    trayEnabled: bool = True
    allowPcCommands: bool = True
    workspaceDir: str = field(
        default_factory=lambda: str(Path.home() / "Desktop")
    )
    publicUrl: str = ""
    activeConversationId: str = ""
    activeActor: str = "nevada"
    chimesEnabled: bool = True
    modelsDir: str = field(default_factory=lambda: str(paths.MODELS_DIR))
    edition: str = "agy"
    theme: str = "agy"
    lowSpec: bool = False
    disableXhigh: bool = False
    reducedEffects: bool = False
    cpuOnly: bool = False
    gigaamThreads: int = 0
    enableDenoiser: bool = True
    enableSileroGate: bool = True
    whisperBeamSize: int = 5
    assistantName: str = "Nevada"
    uiLanguage: str = "ru"
    modules: dict[str, bool] = field(
        default_factory=lambda: {
            "agyDive": True,
            "agyPhone": True,
            "agyConsole": True,
            "agyQuickTask": True,
            "agyScout": False,
        }
    )
    disabledMcpTools: list[str] = field(default_factory=list)
    promptEnabled: bool = True
    promptModules: dict[str, bool] = field(
        default_factory=lambda: {
            "mcp_awareness": True,
            "mcp_proactive": True,
            "tester_push": True,
            "calls_policy": True,
            "limit_control": True,
            "admin_no_deflect": True,
            "voice_speak_caution": True,
        }
    )
    promptSectionTexts: dict[str, str] = field(default_factory=dict)
    promptCustomText: str = ""
    updateRepo: str = "Jaraxit/project-agy"
    updateGithubToken: str = ""

    # Internal non-serialized bookkeeping
    _config_path: Path = field(default=paths.CONFIG_PATH, repr=False, compare=False)
    _lock: threading.RLock = field(
        default_factory=threading.RLock, repr=False, compare=False
    )
    _save_lock: threading.Lock = field(
        default_factory=threading.Lock, repr=False, compare=False
    )
    _persisted_gaming_mode: bool | None = field(default=None, repr=False, compare=False)
    _last_mtime: int = field(default=0, repr=False, compare=False)
    _watcher_stop: threading.Event | None = field(default=None, repr=False, compare=False)
    _watcher_thread: threading.Thread | None = field(default=None, repr=False, compare=False)

    def to_dict(self, include_secrets: bool = True) -> dict[str, Any]:
        with self._lock:
            data = {
                "host": self.host,
                "port": int(self.port),
                "pairingToken": self.pairingToken if include_secrets else "<redacted>",
                "agyPath": self.agyPath,
                "voiceModel": self.voiceModel,
                "fallbackModel": self.fallbackModel,
                "diveModel": self.diveModel,
                "diveDeepModel": self.diveDeepModel,
                "scoutModel": self.scoutModel,
                "scoutDeepModel": self.scoutDeepModel,
                "scoutActivityLevel": self.scoutActivityLevel,
                "scoutMonitoringPower": self.scoutMonitoringPower,
                "scoutPcScanEnabled": bool(self.scoutPcScanEnabled),
                "scoutNewsEnabled": bool(self.scoutNewsEnabled),
                "scoutPushEnabled": bool(self.scoutPushEnabled),
                "scoutScreenshotsEnabled": bool(self.scoutScreenshotsEnabled),
                "scoutIdleDelegationEnabled": bool(self.scoutIdleDelegationEnabled),
                "callModel": self.callModel,
                "chatModel": self.chatModel,
                "agyMode": self.agyMode,
                "agydiveMode": self.agydiveMode,
                "sttEngine": self.sttEngine,
                "ttsProvider": self.ttsProvider,
                "voiceName": self.voiceName,
                "voiceRate": self.voiceRate,
                "language": self.language,
                "nevadaSilent": bool(self.nevadaSilent),
                "gamingMode": bool(self.gamingMode),
                "autoGamingMode": bool(self.autoGamingMode),
                "autoGamingThreshold": int(self.autoGamingThreshold),
                "wakeEnabled": bool(self.wakeEnabled),
            "wakeEngine": str(self.wakeEngine or "whisper"),
            "wakeActors": list(self.wakeActors or ["nevada"]),
                "wakeWords": list(self.wakeWords),
                "overlayEnabled": bool(self.overlayEnabled),
                "trayEnabled": bool(self.trayEnabled),
                "allowPcCommands": bool(self.allowPcCommands),
                "workspaceDir": self.workspaceDir,
                "publicUrl": self.publicUrl,
                "activeConversationId": self.activeConversationId,
                "activeActor": self.activeActor,
                "chimesEnabled": bool(self.chimesEnabled),
                "modelsDir": self.modelsDir,
                "edition": self.edition,
                "theme": self.theme,
                "lowSpec": bool(self.lowSpec),
                "disableXhigh": bool(self.disableXhigh),
                "reducedEffects": bool(self.reducedEffects),
                "cpuOnly": bool(self.cpuOnly),
                "gigaamThreads": int(self.gigaamThreads),
                "enableDenoiser": bool(self.enableDenoiser),
                "enableSileroGate": bool(self.enableSileroGate),
                "whisperBeamSize": int(self.whisperBeamSize),
                "assistantName": str(self.assistantName or "Nevada"),
                "uiLanguage": "en" if str(self.uiLanguage or "ru").lower().startswith("en") else "ru",
                "modules": {
                    "agyDive": bool((self.modules or {}).get("agyDive", True)),
                    "agyPhone": bool((self.modules or {}).get("agyPhone", True)),
                    "agyConsole": bool((self.modules or {}).get("agyConsole", True)),
                    "agyQuickTask": bool((self.modules or {}).get("agyQuickTask", True)),
                    "agyScout": bool((self.modules or {}).get("agyScout", False)),
                },
                "disabledMcpTools": sorted({str(x).strip() for x in (self.disabledMcpTools or []) if str(x).strip()}),
                "promptEnabled": bool(self.promptEnabled),
                "promptModules": dict(self.promptModules) if isinstance(self.promptModules, dict) else {},
                "promptSectionTexts": dict(self.promptSectionTexts) if isinstance(self.promptSectionTexts, dict) else {},
                "promptCustomText": str(self.promptCustomText or ""),
                "updateRepo": str(self.updateRepo or "Jaraxit/project-agy"),
                "updateGithubToken": (self.updateGithubToken if include_secrets else ("<redacted>" if self.updateGithubToken else "")),
            }
        return data

    def apply_dict(self, data: dict[str, Any]) -> list[str]:
        """Apply partial updates (accepting camelCase or snake_case keys)."""
        changed: list[str] = []
        with self._lock:
            for raw_key, value in data.items():
                key = _ALIAS_MAP.get(raw_key) or _ALIAS_MAP.get(raw_key.lower())
                if not key or not hasattr(self, key):
                    continue
                if key == "port":
                    try:
                        port_val = int(value)
                    except (TypeError, ValueError):
                        get_logger("config").warning("Invalid port value %r ignored", value)
                        continue
                    if not (1 <= port_val <= 65535):
                        get_logger("config").warning("Out-of-range port %r ignored", port_val)
                        continue
                    coerced: Any = port_val
                elif key == "agydiveMode":
                    mode_norm = str(value or "auto").strip().lower()
                    coerced = "guide" if mode_norm == "guide" else "auto"
                elif key in (
                    "nevadaSilent",
                    "gamingMode",
                    "autoGamingMode",
                    "wakeEnabled",
                    "overlayEnabled",
                    "trayEnabled",
                    "allowPcCommands",
                    "chimesEnabled",
                    "lowSpec",
                    "disableXhigh",
                    "reducedEffects",
                    "cpuOnly",
                    "enableDenoiser",
                    "enableSileroGate",
                    "promptEnabled",
                    "scoutPcScanEnabled",
                    "scoutNewsEnabled",
                    "scoutPushEnabled",
                    "scoutScreenshotsEnabled",
                    "scoutIdleDelegationEnabled",
                ):
                    coerced = _parse_bool(value, getattr(self, key))
                elif key in ("gigaamThreads", "whisperBeamSize", "autoGamingThreshold"):
                    try:
                        iv = int(value)
                    except (TypeError, ValueError):
                        continue
                    if key == "gigaamThreads":
                        coerced = max(0, min(16, iv))
                    elif key == "autoGamingThreshold":
                        coerced = max(20, min(95, iv))
                    else:
                        coerced = max(1, min(8, iv))
                elif key in ("edition", "theme"):
                    norm = str(value or "agy").strip().lower()
                    coerced = "agystorm" if norm in ("agystorm", "storm", "agy_storm", "agy-storm") else "agy"
                elif key == "assistantName":
                    cleaned_name = " ".join(str(value or "").strip().split())[:32]
                    coerced = cleaned_name or "Nevada"
                elif key == "uiLanguage":
                    coerced = "en" if str(value or "ru").strip().lower().startswith("en") else "ru"
                elif key == "modules":
                    if not isinstance(value, dict):
                        get_logger("config").warning("Invalid modules value %r ignored (expected dict)", value)
                        continue
                    merged = {
                        "agyDive": bool((self.modules or {}).get("agyDive", True)),
                        "agyPhone": bool((self.modules or {}).get("agyPhone", True)),
                        "agyConsole": bool((self.modules or {}).get("agyConsole", True)),
                        "agyQuickTask": bool((self.modules or {}).get("agyQuickTask", True)),
                        "agyScout": bool((self.modules or {}).get("agyScout", False)),
                    }
                    for mk in ("agyDive", "agyPhone", "agyConsole", "agyQuickTask", "agyScout"):
                        if mk in value:
                            merged[mk] = _parse_bool(value[mk], merged[mk])
                    coerced = merged
                elif key == "disabledMcpTools":
                    if isinstance(value, (list, tuple, set)):
                        coerced = sorted({str(x).strip() for x in value if str(x).strip()})
                    elif isinstance(value, str):
                        parts = sorted({p.strip() for p in value.split(",") if p.strip()})
                        if not value.strip():
                            coerced = []
                        elif parts:
                            coerced = parts
                        else:
                            get_logger("config").warning("Invalid disabledMcpTools value %r ignored", value)
                            continue
                    else:
                        get_logger("config").warning("Invalid disabledMcpTools value %r ignored (expected list)", value)
                        continue
                elif key == "promptModules":
                    if not isinstance(value, dict):
                        get_logger("config").warning("Invalid promptModules value %r ignored (expected dict)", value)
                        continue
                    from . import prompt_builder as _pb

                    merged_pm = _pb.normalize_prompt_modules(self.promptModules)
                    for sid in _pb.SECTION_IDS:
                        if sid in value:
                            merged_pm[sid] = _parse_bool(value[sid], merged_pm[sid])
                    coerced = merged_pm
                elif key == "promptSectionTexts":
                    if not isinstance(value, dict):
                        get_logger("config").warning("Invalid promptSectionTexts value %r ignored (expected dict)", value)
                        continue
                    from . import prompt_builder as _pb

                    coerced = _pb.normalize_section_texts(value)
                elif key == "updateRepo":
                    rep = str(value or "").strip()
                    coerced = rep or "Jaraxit/project-agy"
                elif key == "updateGithubToken":
                    coerced = "" if value is None else str(value).strip()
                elif key == "wakeEngine":
                    we = str(value or "tinyasr").strip().lower()
                    if we in ("gigaam", "cpu"):
                        coerced = "gigaam"
                    elif we == "whisper":
                        coerced = "whisper"
                    else:
                        coerced = "tinyasr"
                elif key == "wakeActors":
                    if isinstance(value, (list, tuple, set)):
                        cleaned_a = [str(x).strip().lower() for x in value if str(x).strip()]
                        coerced = cleaned_a or ["nevada"]
                    else:
                        raw_a = _parse_list(value, ["nevada"])
                        coerced = [str(x).strip().lower() for x in raw_a if str(x).strip()] or ["nevada"]
                elif key == "wakeWords":
                    raw_list = _parse_list(value, DEFAULT_WAKE_WORDS)
                    seen_w: set[str] = set()
                    deduped: list[str] = []
                    for w in raw_list:
                        wl = w.lower()
                        if wl not in seen_w:
                            seen_w.add(wl)
                            deduped.append(w)
                    coerced = deduped or list(DEFAULT_WAKE_WORDS)
                elif key == "pairingToken":
                    tok = str(value).strip()
                    if not tok:
                        continue
                    coerced = tok
                else:
                    coerced = "" if value is None else str(value)

                if getattr(self, key) != coerced:
                    setattr(self, key, coerced)
                    changed.append(key)
            if self.disableXhigh:
                for attr in ("diveModel", "scoutModel", "callModel", "diveDeepModel", "scoutDeepModel"):
                    if "xhigh" in str(getattr(self, attr) or "").lower():
                        setattr(self, attr, "" if "Deep" in attr else "gemini-helium-low")
                        if attr not in changed:
                            changed.append(attr)
                if "xhigh" in str(self.voiceModel or "").lower():
                    self.voiceModel = "gemini-helium-low"
                    if "voiceModel" not in changed:
                        changed.append("voiceModel")
                if "xhigh" in str(self.chatModel or "").lower():
                    self.chatModel = "gemini-helium-low"
                    if "chatModel" not in changed:
                        changed.append("chatModel")
                if self.fallbackModel:
                    self.fallbackModel = ""
                    if "fallbackModel" not in changed:
                        changed.append("fallbackModel")
        return changed

    def apply_env(self, env: dict[str, str] | None = None) -> list[str]:
        """Apply ``PROJECT_AGY_*`` environment overrides."""
        source = os.environ if env is None else env
        updates: dict[str, Any] = {}
        for env_key, (cfg_key, kind) in _ENV_MAP.items():
            raw = source.get(env_key)
            if raw is None or raw == "":
                continue
            try:
                if kind == "int":
                    updates[cfg_key] = int(raw)
                elif kind == "bool":
                    updates[cfg_key] = _parse_bool(raw)
                elif kind == "list":
                    updates[cfg_key] = _parse_list(raw, DEFAULT_WAKE_WORDS)
                else:
                    updates[cfg_key] = raw
            except ValueError:
                get_logger("config").warning("Invalid env %s=%r ignored", env_key, raw)
        return self.apply_dict(updates)

    def set_transient_gaming_mode(self, enabled: bool) -> list[str]:
        """Temporarily override runtime ``gamingMode`` without persisting it on unrelated saves."""
        eff = bool(enabled)
        with self._lock:
            if self._persisted_gaming_mode is None:
                self._persisted_gaming_mode = bool(self.gamingMode)
            if self.gamingMode == eff:
                return []
            self.gamingMode = eff
            return ["gamingMode"]

    def save(self, path: str | Path | None = None) -> Path:
        """Atomically persist configuration to disk (disk I/O runs outside ``_lock``)."""
        with self._save_lock:
            with self._lock:
                target = Path(path) if path is not None else self._config_path
                payload = self.to_dict(include_secrets=True)
                if self._persisted_gaming_mode is not None:
                    payload["gamingMode"] = bool(self._persisted_gaming_mode)
            _atomic_write_json(target, payload)
            try:
                mtime_ns = target.stat().st_mtime_ns
            except OSError:
                mtime_ns = 0
            with self._lock:
                self._config_path = target
                if mtime_ns:
                    self._last_mtime = mtime_ns
        return target

    def update(self, patch: dict[str, Any], persist: bool = True) -> list[str]:
        """Update fields atomically and optionally save to ``data/config.json``."""
        changed = self.apply_dict(patch)
        if persist and ("gamingMode" in patch or "gaming_mode" in patch):
            with self._lock:
                self._persisted_gaming_mode = None
            if not changed:
                self.save()
                return changed
        if persist and changed:
            self.save()
        return changed

    def apply_edition_profile(self, edition: str) -> None:
        """Apply edition defaults in-memory (``agy`` vs CPU-only ``agystorm``)."""
        ed = "agystorm" if str(edition or "").strip().lower() in ("agystorm", "storm", "agy_storm", "agy-storm") else "agy"
        with self._lock:
            self.edition = ed
            if ed == "agystorm":
                self.theme = "agystorm"
                self.lowSpec = True
                self.disableXhigh = True
                self.reducedEffects = True
                self.cpuOnly = True
                self.gigaamThreads = 3
                self.enableDenoiser = False
                self.enableSileroGate = True
                self.whisperBeamSize = 1
                self.sttEngine = "tinyasr"
                self.wakeEngine = "tinyasr"
                self.ttsProvider = "local_piper"
                self.voiceName = "ru_RU-irina-medium"
                self.apply_dict({"disableXhigh": True})
            else:
                self.theme = "agy" if self.theme == "agystorm" else self.theme
                self.lowSpec = False
                self.disableXhigh = False
                self.reducedEffects = False
                self.cpuOnly = False
                self.gigaamThreads = 0
                self.enableDenoiser = True
                self.enableSileroGate = True
                self.whisperBeamSize = 5
                self.sttEngine = "tinyasr"
                self.wakeEngine = "tinyasr"
                self.ttsProvider = "silero"
                self.voiceName = "baya"

    def reload(self, apply_env_overrides: bool = True) -> list[str]:
        """Reload values from ``self._config_path`` if readable."""
        if not self._config_path.exists():
            return []
        try:
            raw = json.loads(self._config_path.read_text(encoding="utf-8-sig"))
        except Exception:
            get_logger("config").exception("Failed to reload config from %s", self._config_path)
            return []
        if not isinstance(raw, dict):
            return []
        with self._lock:
            before = self.to_dict(include_secrets=True)
            saved_transient = self._persisted_gaming_mode
            self.apply_dict(raw)
            if apply_env_overrides:
                self.apply_env()
            if saved_transient is not None and "gamingMode" in raw:
                self._persisted_gaming_mode = _parse_bool(raw["gamingMode"], saved_transient)
            after = self.to_dict(include_secrets=True)
            changed = [k for k in after if before.get(k) != after.get(k)]
        try:
            self._last_mtime = self._config_path.stat().st_mtime_ns
        except OSError:
            pass
        return changed

    def start_watcher(
        self,
        on_change: Callable[["ProjectAgyConfig", list[str]], Any],
        poll_interval: float = 1.0,
    ) -> None:
        """Start a lightweight background polling watcher for hot-reloading JSON edits."""
        self.stop_watcher()
        stop_ev = threading.Event()
        self._watcher_stop = stop_ev

        def _loop() -> None:
            logger = get_logger("config")
            while not stop_ev.wait(max(0.2, float(poll_interval))):
                try:
                    if not self._config_path.exists():
                        continue
                    mtime = self._config_path.stat().st_mtime_ns
                    if mtime <= self._last_mtime:
                        continue
                    changed = self.reload(apply_env_overrides=True)
                    if changed:
                        logger.info("Hot-reloaded config fields: %s", ", ".join(changed))
                        on_change(self, changed)
                except Exception:
                    logger.exception("Config hot-reload watcher error")

        t = threading.Thread(target=_loop, name="project-agy-config-watch", daemon=True)
        self._watcher_thread = t
        t.start()

    def stop_watcher(self) -> None:
        if self._watcher_stop is not None:
            self._watcher_stop.set()
        if self._watcher_thread is not None and self._watcher_thread.is_alive():
            self._watcher_thread.join(timeout=1.5)
        self._watcher_stop = None
        self._watcher_thread = None

    @classmethod
    def load(
        cls,
        config_path: str | Path | None = None,
        *,
        legacy_config_path: str | Path | None = _LEGACY_AGY_PHONE_CONFIG,
        create_if_missing: bool = True,
        apply_env_overrides: bool = True,
        models_dir: str | Path | None = None,
    ) -> "ProjectAgyConfig":
        """Load unified config, migrating safe fields from legacy AgyPhone on first run."""
        logger = get_logger("config")
        target = Path(config_path) if config_path is not None else paths.CONFIG_PATH
        eff_models = str(Path(models_dir).resolve()) if models_dir else str(paths.MODELS_DIR)
        cfg = cls(modelsDir=eff_models, _config_path=target)

        if target.exists():
            try:
                raw = json.loads(target.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict):
                    cfg.apply_dict(raw)
                cfg._last_mtime = target.stat().st_mtime_ns
            except Exception:
                logger.exception("Failed reading %s; falling back to defaults", target)
        else:
            migrated: list[str] = []
            if legacy_config_path:
                legacy = Path(legacy_config_path)
                if legacy.exists():
                    try:
                        legacy_data = json.loads(legacy.read_text(encoding="utf-8-sig"))
                        if isinstance(legacy_data, dict):
                            safe_patch = {
                                k: legacy_data[k]
                                for k in _SAFE_MIGRATION_FIELDS
                                if k in legacy_data and legacy_data[k] not in (None, "")
                            }
                            migrated = cfg.apply_dict(safe_patch)
                            if migrated:
                                logger.info(
                                    "Migrated safe config fields from legacy AgyPhone: %s",
                                    ", ".join(
                                        "<pairingToken>" if k == "pairingToken" else k
                                        for k in migrated
                                    ),
                                )
                    except Exception:
                        logger.exception("Could not migrate legacy config from %s", legacy)

            if not cfg.pairingToken:
                cfg.pairingToken = secrets.token_urlsafe(16)

            if create_if_missing:
                cfg.save(target)

        if apply_env_overrides:
            cfg.apply_env()

        if not cfg.pairingToken:
            cfg.pairingToken = secrets.token_urlsafe(16)

        return cfg

    # Convenience snake_case properties (read+write) for clean interop with sibling modules
    @property
    def paths(self) -> ProjectPaths:
        return paths

    @property
    def pairing_token(self) -> str:
        return self.pairingToken

    @pairing_token.setter
    def pairing_token(self, value: str) -> None:
        self.apply_dict({"pairingToken": value})

    @property
    def voice_model(self) -> str:
        return self.voiceModel

    @voice_model.setter
    def voice_model(self, value: str) -> None:
        self.voiceModel = "" if value is None else str(value)

    @property
    def fallback_model(self) -> str:
        return self.fallbackModel

    @fallback_model.setter
    def fallback_model(self, value: str) -> None:
        self.fallbackModel = "" if value is None else str(value)

    @property
    def escalation_model(self) -> str:
        return self.fallbackModel

    @escalation_model.setter
    def escalation_model(self, value: str) -> None:
        self.fallbackModel = "" if value is None else str(value)

    @property
    def chat_model(self) -> str:
        return self.chatModel

    @chat_model.setter
    def chat_model(self, value: str) -> None:
        self.chatModel = "" if value is None else str(value)

    @property
    def agy_path(self) -> str:
        return self.agyPath

    @agy_path.setter
    def agy_path(self, value: str) -> None:
        self.agyPath = "" if value is None else str(value)

    @property
    def agy_mode(self) -> str:
        return self.agyMode

    @agy_mode.setter
    def agy_mode(self, value: str) -> None:
        self.agyMode = "" if value is None else str(value)

    @property
    def agydive_mode(self) -> str:
        return self.agydiveMode

    @agydive_mode.setter
    def agydive_mode(self, value: str) -> None:
        self.apply_dict({"agydiveMode": value})

    @property
    def stt_engine(self) -> str:
        return self.sttEngine

    @stt_engine.setter
    def stt_engine(self, value: str) -> None:
        self.sttEngine = "" if value is None else str(value)

    @property
    def tts_provider(self) -> str:
        return self.ttsProvider

    @tts_provider.setter
    def tts_provider(self, value: str) -> None:
        self.ttsProvider = "" if value is None else str(value)

    @property
    def voice_name(self) -> str:
        return self.voiceName

    @voice_name.setter
    def voice_name(self, value: str) -> None:
        self.voiceName = "" if value is None else str(value)

    @property
    def voice_rate(self) -> str:
        return self.voiceRate

    @voice_rate.setter
    def voice_rate(self, value: str) -> None:
        self.voiceRate = "" if value is None else str(value)

    @property
    def nevada_silent(self) -> bool:
        return self.nevadaSilent

    @nevada_silent.setter
    def nevada_silent(self, value: Any) -> None:
        self.nevadaSilent = _parse_bool(value, self.nevadaSilent)

    @property
    def gaming_mode(self) -> bool:
        return self.gamingMode

    @gaming_mode.setter
    def gaming_mode(self, value: Any) -> None:
        self.gamingMode = _parse_bool(value, self.gamingMode)

    @property
    def wake_enabled(self) -> bool:
        return self.wakeEnabled

    @wake_enabled.setter
    def wake_enabled(self, value: Any) -> None:
        self.wakeEnabled = _parse_bool(value, self.wakeEnabled)

    @property
    def wake_engine(self) -> str:
        val = str(self.wakeEngine or "tinyasr").strip().lower()
        if val in ("gigaam", "cpu"):
            return "gigaam"
        if val == "whisper":
            return "whisper"
        return "tinyasr"

    @wake_engine.setter
    def wake_engine(self, value: Any) -> None:
        self.apply_dict({"wakeEngine": value})

    @property
    def wake_actors(self) -> list[str]:
        raw = self.wakeActors if isinstance(self.wakeActors, list) else ["nevada"]
        cleaned = [str(x).strip().lower() for x in raw if str(x).strip()]
        return cleaned or ["nevada"]

    @wake_actors.setter
    def wake_actors(self, value: Any) -> None:
        if isinstance(value, (list, tuple, set)):
            self.apply_dict({"wakeActors": value})

    @property
    def wake_words(self) -> list[str]:
        return list(self.wakeWords)

    @wake_words.setter
    def wake_words(self, value: Any) -> None:
        self.apply_dict({"wakeWords": value})

    @property
    def overlay_enabled(self) -> bool:
        return self.overlayEnabled

    @overlay_enabled.setter
    def overlay_enabled(self, value: Any) -> None:
        self.overlayEnabled = _parse_bool(value, self.overlayEnabled)

    @property
    def tray_enabled(self) -> bool:
        return self.trayEnabled

    @tray_enabled.setter
    def tray_enabled(self, value: Any) -> None:
        self.trayEnabled = _parse_bool(value, self.trayEnabled)

    @property
    def allow_pc_commands(self) -> bool:
        return self.allowPcCommands

    @allow_pc_commands.setter
    def allow_pc_commands(self, value: Any) -> None:
        self.allowPcCommands = _parse_bool(value, self.allowPcCommands)

    @property
    def workspace_dir(self) -> str:
        return self.workspaceDir

    @workspace_dir.setter
    def workspace_dir(self, value: str) -> None:
        self.workspaceDir = "" if value is None else str(value)

    @property
    def public_url(self) -> str:
        return self.publicUrl

    @public_url.setter
    def public_url(self, value: str) -> None:
        self.publicUrl = "" if value is None else str(value)

    @property
    def active_conversation_id(self) -> str:
        return self.activeConversationId

    @active_conversation_id.setter
    def active_conversation_id(self, value: str) -> None:
        self.activeConversationId = "" if value is None else str(value)

    @property
    def active_actor(self) -> str:
        return self.activeActor

    @active_actor.setter
    def active_actor(self, value: str) -> None:
        self.activeActor = "" if value is None else str(value)

    @property
    def chimes_enabled(self) -> bool:
        return self.chimesEnabled

    @chimes_enabled.setter
    def chimes_enabled(self, value: Any) -> None:
        self.chimesEnabled = _parse_bool(value, self.chimesEnabled)

    @property
    def models_dir(self) -> Path:
        return Path(self.modelsDir)

    @models_dir.setter
    def models_dir(self, value: str | Path) -> None:
        if value is not None and str(value).strip():
            self.modelsDir = str(value)

    @property
    def low_spec(self) -> bool:
        return bool(self.lowSpec)

    @low_spec.setter
    def low_spec(self, value: Any) -> None:
        self.lowSpec = _parse_bool(value, self.lowSpec)

    @property
    def disable_xhigh(self) -> bool:
        return bool(self.disableXhigh)

    @disable_xhigh.setter
    def disable_xhigh(self, value: Any) -> None:
        self.apply_dict({"disableXhigh": value})

    @property
    def reduced_effects(self) -> bool:
        return bool(self.reducedEffects)

    @reduced_effects.setter
    def reduced_effects(self, value: Any) -> None:
        self.reducedEffects = _parse_bool(value, self.reducedEffects)

    @property
    def cpu_only(self) -> bool:
        return bool(self.cpuOnly)

    @cpu_only.setter
    def cpu_only(self, value: Any) -> None:
        self.cpuOnly = _parse_bool(value, self.cpuOnly)

    @property
    def gigaam_threads(self) -> int:
        return int(self.gigaamThreads)

    @gigaam_threads.setter
    def gigaam_threads(self, value: Any) -> None:
        self.apply_dict({"gigaamThreads": value})

    @property
    def enable_denoiser(self) -> bool:
        return bool(self.enableDenoiser)

    @enable_denoiser.setter
    def enable_denoiser(self, value: Any) -> None:
        self.enableDenoiser = _parse_bool(value, self.enableDenoiser)

    @property
    def enable_silero_gate(self) -> bool:
        return bool(self.enableSileroGate)

    @enable_silero_gate.setter
    def enable_silero_gate(self, value: Any) -> None:
        self.enableSileroGate = _parse_bool(value, self.enableSileroGate)

    @property
    def whisper_beam_size(self) -> int:
        return int(self.whisperBeamSize)

    @whisper_beam_size.setter
    def whisper_beam_size(self, value: Any) -> None:
        self.apply_dict({"whisperBeamSize": value})

    @property
    def assistant_name(self) -> str:
        return str(self.assistantName or "Nevada")

    @assistant_name.setter
    def assistant_name(self, value: Any) -> None:
        self.apply_dict({"assistantName": value})


def load_config(**kwargs: Any) -> ProjectAgyConfig:
    """Convenience module-level loader."""
    return ProjectAgyConfig.load(**kwargs)


__all__ = [
    "DEFAULT_WAKE_WORDS",
    "ProjectAgyConfig",
    "ProjectPaths",
    "load_config",
    "paths",
]
