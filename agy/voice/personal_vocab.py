"""Thread-safe persistent personal STT vocabulary store (`data/personal_vocab.json`).

Stores user-taught:
- `hotwords`: custom names/terms injected dynamically (capped!) into Whisper `hotwords`
- `corrections`: `wrong -> right` single-pass post-STT replacements
- `wake_aliases`: additional wake-word aliases routed to Nevada

All writes are atomic (`temp file -> os.replace` with Windows `PermissionError` retry).
Corrupt or missing JSON degrades gracefully to empty defaults without crashing voice capture.
"""

from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Iterator

DEFAULT_VOCAB_PATH = Path(__file__).resolve().parent.parent / "data" / "personal_vocab.json"

_EDGE_PUNCT = " \t\r\n,.;:!?\"'«»„“”()[]{}"
_WORD_CHAR_CLASS = r"a-zA-Zа-яА-ЯёЁ0-9"
_WS_RE = re.compile(r"\s+")


@lru_cache(maxsize=32)
def _compile_correction_regex(keys_desc: tuple[str, ...]) -> re.Pattern[str]:
    # Match longest phrases first; treat ё and е equivalently in pattern
    alts = [re.escape(wk).replace("е", "[её]") for wk in keys_desc]
    pat = rf"(?<![{_WORD_CHAR_CLASS}])(?:{'|'.join(alts)})(?![{_WORD_CHAR_CLASS}])"
    return re.compile(pat, re.IGNORECASE)


@contextmanager
def _file_lock(path: Path, timeout_s: float = 5.0) -> Iterator[None]:
    """Cross-process advisory sidecar lock (`<path>.lock`) around read-modify-replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(f"{path.name}.lock")
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    locked = False
    try:
        if os.name == "nt":
            import msvcrt

            if os.fstat(fd).st_size == 0:
                os.write(fd, b"0")
            deadline = time.monotonic() + max(0.5, float(timeout_s))
            while True:
                try:
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    locked = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out waiting for vocab lock: {lock_path}")
                    time.sleep(0.01)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX)
            locked = True
        yield
    finally:
        if locked:
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        try:
            os.close(fd)
        except OSError:
            pass


def _clean_term(value: str, *, max_len: int = 80) -> str:
    cleaned = _WS_RE.sub(" ", str(value or "").strip(_EDGE_PUNCT))
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].strip()
    return cleaned


def _norm_key(value: str) -> str:
    return _clean_term(value).lower().replace("ё", "е")


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    try:
        tmp_path.write_text(payload, encoding="utf-8")
        last_exc: Exception | None = None
        for attempt in range(5):
            try:
                os.replace(str(tmp_path), str(path))
                return
            except PermissionError as exc:
                last_exc = exc
                time.sleep(0.03 * (attempt + 1))
        if last_exc is not None:
            raise last_exc
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass


class PersonalVocab:
    """Thread-safe persistent personal vocabulary for Whisper hotwords, corrections, and wake aliases."""

    def __init__(self, path: str | os.PathLike[str] | None = None) -> None:
        self.path = Path(path).expanduser().resolve() if path is not None else DEFAULT_VOCAB_PATH
        self._lock = threading.RLock()
        self._hotwords: list[str] = []
        self._corrections: dict[str, str] = {}
        self._wake_aliases: list[str] = []
        self._revision: int = 0
        self._loaded_mtime_ns: int = -1
        self._corr_pattern: re.Pattern[str] | None = None
        self._corr_lookup: dict[str, str] = {}
        self._load_locked(force=True)

    @property
    def revision(self) -> int:
        with self._lock:
            self._maybe_reload_locked()
            return self._revision

    def _rebuild_correction_regex_locked(self) -> None:
        lookup: dict[str, str] = {}
        for wrong, right in self._corrections.items():
            wk = _norm_key(wrong)
            rv = _clean_term(right)
            if wk and rv and wk != _norm_key(rv):
                lookup[wk] = rv
        self._corr_lookup = lookup
        if not lookup:
            self._corr_pattern = None
            return
        keys_desc = tuple(sorted(lookup.keys(), key=len, reverse=True))
        self._corr_pattern = _compile_correction_regex(keys_desc)

    def _load_locked(self, *, force: bool = False) -> None:
        try:
            st = self.path.stat()
            mtime_ns = int(st.st_mtime_ns)
        except FileNotFoundError:
            if force or self._loaded_mtime_ns != 0:
                self._hotwords = []
                self._corrections = {}
                self._wake_aliases = []
                self._loaded_mtime_ns = 0
                self._rebuild_correction_regex_locked()
                self._revision += 1
            return
        except OSError:
            # Preserve existing in-memory vocab on transient stat()/sharing errors.
            return

        if not force and mtime_ns == self._loaded_mtime_ns:
            return

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return
        except Exception:
            # Preserve existing in-memory vocab on transient IO/JSON errors instead of wiping it.
            return

        hw: list[str] = []
        seen_hw: set[str] = set()
        for item in raw.get("hotwords", []) if isinstance(raw.get("hotwords"), list) else []:
            cleaned = _clean_term(item)
            k = _norm_key(cleaned)
            if len(cleaned) >= 2 and k not in seen_hw:
                seen_hw.add(k)
                hw.append(cleaned)

        corr: dict[str, str] = {}
        raw_corr = raw.get("corrections", {})
        if isinstance(raw_corr, dict):
            for w, r in raw_corr.items():
                wc = _clean_term(w)
                rc = _clean_term(r)
                if len(wc) >= 2 and len(rc) >= 1 and _norm_key(wc) != _norm_key(rc):
                    corr[wc] = rc

        wa: list[str] = []
        seen_wa: set[str] = set()
        for item in raw.get("wake_aliases", []) if isinstance(raw.get("wake_aliases"), list) else []:
            cleaned = _clean_term(item)
            k = _norm_key(cleaned)
            if len(cleaned) >= 3 and k not in seen_wa:
                seen_wa.add(k)
                wa.append(cleaned)

        self._hotwords = hw
        self._corrections = corr
        self._wake_aliases = wa
        self._loaded_mtime_ns = mtime_ns
        self._rebuild_correction_regex_locked()
        self._revision += 1

    def _maybe_reload_locked(self) -> None:
        try:
            cur_mtime = int(self.path.stat().st_mtime_ns)
        except FileNotFoundError:
            cur_mtime = 0
        except OSError:
            # Preserve existing in-memory vocab on transient IO errors.
            return
        if cur_mtime != self._loaded_mtime_ns:
            self._load_locked(force=False)

    def _save_locked(self) -> None:
        data = {
            "hotwords": list(self._hotwords),
            "corrections": dict(self._corrections),
            "wake_aliases": list(self._wake_aliases),
        }
        _atomic_write_json(self.path, data)
        try:
            self._loaded_mtime_ns = int(self.path.stat().st_mtime_ns)
        except OSError:
            self._loaded_mtime_ns = -1
        self._rebuild_correction_regex_locked()
        self._revision += 1

    def _snapshot_locked(self) -> dict[str, Any]:
        return {
            "hotwords": list(self._hotwords),
            "corrections": dict(self._corrections),
            "wake_aliases": list(self._wake_aliases),
            "counts": {
                "hotwords": len(self._hotwords),
                "corrections": len(self._corrections),
                "wake_aliases": len(self._wake_aliases),
            },
            "path": str(self.path),
            "revision": self._revision,
        }

    def list_vocab(self) -> dict[str, Any]:
        with self._lock:
            self._maybe_reload_locked()
            return self._snapshot_locked()

    def add_word(self, word: str) -> dict[str, Any]:
        cleaned = _clean_term(word)
        key = _norm_key(cleaned)
        with self._lock:
            with _file_lock(self.path):
                self._load_locked(force=True)
                if len(cleaned) < 2 or not key:
                    return {"ok": False, "changed": False, "error": "word_too_short", "vocab": self._snapshot_locked()}
                existing = next((w for w in self._hotwords if _norm_key(w) == key), None)
                if existing is not None:
                    return {"ok": True, "changed": False, "word": existing, "vocab": self._snapshot_locked()}
                self._hotwords.append(cleaned)
                self._save_locked()
                return {"ok": True, "changed": True, "word": cleaned, "vocab": self._snapshot_locked()}

    def remove_word(self, word: str) -> dict[str, Any]:
        cleaned = _clean_term(word)
        key = _norm_key(cleaned)
        with self._lock:
            with _file_lock(self.path):
                self._load_locked(force=True)
                before = len(self._hotwords)
                self._hotwords = [w for w in self._hotwords if _norm_key(w) != key]
                changed = len(self._hotwords) != before
                if changed:
                    self._save_locked()
                return {"ok": True, "changed": changed, "word": cleaned, "vocab": self._snapshot_locked()}

    def learn_correction(self, wrong: str, right: str) -> dict[str, Any]:
        wc = _clean_term(wrong)
        rc = _clean_term(right)
        wk = _norm_key(wc)
        rk = _norm_key(rc)
        with self._lock:
            with _file_lock(self.path):
                self._load_locked(force=True)
                if len(wc) < 2 or len(rc) < 1 or not wk or not rk or wk == rk:
                    return {
                        "ok": False,
                        "changed": False,
                        "error": "invalid_correction",
                        "vocab": self._snapshot_locked(),
                    }
                # Inspect prior case/ё-equivalent mapping before mutating keys
                matching_keys = [existing_k for existing_k in self._corrections.keys() if _norm_key(existing_k) == wk]
                prev_same = len(matching_keys) == 1 and matching_keys[0] == wc and self._corrections[wc] == rc
                changed = not prev_same
                for existing_k in matching_keys:
                    if existing_k != wc:
                        del self._corrections[existing_k]
                self._corrections[wc] = rc
                # Also boost target word in hotwords if not already present (helps Whisper emit it natively)
                if len(rc) >= 2 and all(_norm_key(w) != rk for w in self._hotwords):
                    self._hotwords.append(rc)
                    changed = True
                if changed:
                    self._save_locked()
                return {
                    "ok": True,
                    "changed": changed,
                    "wrong": wc,
                    "right": rc,
                    "vocab": self._snapshot_locked(),
                }

    def remove_correction(self, wrong: str) -> dict[str, Any]:
        wc = _clean_term(wrong)
        wk = _norm_key(wc)
        with self._lock:
            with _file_lock(self.path):
                self._load_locked(force=True)
                removed = False
                for k in list(self._corrections.keys()):
                    if _norm_key(k) == wk:
                        del self._corrections[k]
                        removed = True
                if removed:
                    self._save_locked()
                return {"ok": True, "changed": removed, "wrong": wc, "vocab": self._snapshot_locked()}

    def add_wake_alias(self, alias: str) -> dict[str, Any]:
        cleaned = _clean_term(alias)
        key = _norm_key(cleaned)
        with self._lock:
            with _file_lock(self.path):
                self._load_locked(force=True)
                if len(cleaned) < 3 or not key:
                    return {"ok": False, "changed": False, "error": "alias_too_short", "vocab": self._snapshot_locked()}
                if any(_norm_key(a) == key for a in self._wake_aliases):
                    return {"ok": True, "changed": False, "alias": cleaned, "vocab": self._snapshot_locked()}
                self._wake_aliases.append(cleaned)
                self._save_locked()
                return {"ok": True, "changed": True, "alias": cleaned, "vocab": self._snapshot_locked()}

    def remove_wake_alias(self, alias: str) -> dict[str, Any]:
        cleaned = _clean_term(alias)
        key = _norm_key(cleaned)
        with self._lock:
            with _file_lock(self.path):
                self._load_locked(force=True)
                before = len(self._wake_aliases)
                self._wake_aliases = [a for a in self._wake_aliases if _norm_key(a) != key]
                changed = len(self._wake_aliases) != before
                if changed:
                    self._save_locked()
                return {"ok": True, "changed": changed, "alias": cleaned, "vocab": self._snapshot_locked()}

    def apply_corrections(self, text: str) -> str:
        """Apply learned `wrong -> right` corrections in a single Unicode word-boundary pass."""
        if not text:
            return text
        with self._lock:
            self._maybe_reload_locked()
            pat = self._corr_pattern
            lookup = self._corr_lookup
        if pat is None or not lookup:
            return text

        def _repl(match: re.Match[str]) -> str:
            orig = match.group(0)
            key = orig.lower().replace("ё", "е")
            rep = lookup.get(key)
            if rep is None:
                return orig
            if orig and orig[0].isupper() and rep and rep[0].islower():
                return rep[0].upper() + rep[1:]
            return rep

        return pat.sub(_repl, text)

    def merged_hotwords(
        self,
        base_hotwords: str = "",
        *,
        max_extra: int = 25,
        max_chars: int = 420,
    ) -> str:
        """Merge base Whisper hotwords with user vocabulary, capped to prevent prompt leaks."""
        base_items: list[str] = []
        seen: set[str] = set()
        for raw in (base_hotwords or "").split(","):
            t = _clean_term(raw)
            k = _norm_key(t)
            if t and k not in seen:
                seen.add(k)
                base_items.append(t)

        with self._lock:
            self._maybe_reload_locked()
            # Prefer most recently added personal words first so new words aren't starved by cap
            extras_source = list(reversed(self._hotwords))

        chosen = list(base_items)
        total_len = len(", ".join(chosen))
        added = 0
        for term in extras_source:
            if added >= max(0, int(max_extra)):
                break
            k = _norm_key(term)
            if not k or k in seen:
                continue
            cand_len = total_len + (2 if chosen else 0) + len(term)
            if cand_len > max(40, int(max_chars)):
                continue
            chosen.append(term)
            seen.add(k)
            total_len = cand_len
            added += 1

        return ", ".join(chosen)


_SINGLETON_LOCK = threading.Lock()
_SINGLETONS: dict[str, PersonalVocab] = {}


def get_personal_vocab(path: str | os.PathLike[str] | None = None) -> PersonalVocab:
    """Return the process-wide `PersonalVocab` singleton for `path` (default `data/personal_vocab.json`)."""
    resolved = str((Path(path).expanduser().resolve() if path is not None else DEFAULT_VOCAB_PATH))
    key = os.path.normcase(resolved)
    with _SINGLETON_LOCK:
        inst = _SINGLETONS.get(key)
        if inst is None:
            inst = PersonalVocab(resolved)
            _SINGLETONS[key] = inst
        return inst
