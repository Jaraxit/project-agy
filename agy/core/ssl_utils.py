"""Shared SSL context helper using certifi CA bundle when available.

Avoids Windows certificate store expiration failures (``CERTIFICATE_VERIFY_FAILED``)
across urllib, torch.hub, and HuggingFace downloads.
"""

from __future__ import annotations

import os
from pathlib import Path
import ssl


def _is_ascii_path(path: str | Path) -> bool:
    return all(ord(ch) < 128 for ch in str(path))


def safe_torch_hub_dir(preferred_dir: str | Path | None = None) -> Path:
    """Return an ASCII-safe torch hub directory (fixes C++ fopen errno 2 on Cyrillic Windows usernames)."""
    default_hub = Path.home() / ".cache" / "torch" / "hub"
    if _is_ascii_path(default_hub):
        return default_hub
    candidates: list[Path] = []
    if preferred_dir:
        p = Path(preferred_dir) / "torch_hub"
        if _is_ascii_path(p):
            candidates.append(p)
    public_env = os.environ.get("PUBLIC")
    if public_env:
        p = Path(public_env) / "ProjectAGY" / "torch_hub"
        if _is_ascii_path(p):
            candidates.append(p)
    prog_data = os.environ.get("ProgramData") or r"C:\ProgramData"
    candidates.append(Path(prog_data) / "ProjectAGY" / "torch_hub")
    for cand in candidates:
        try:
            cand.mkdir(parents=True, exist_ok=True)
            return cand
        except OSError:
            continue
    return default_hub


def find_silero_v5_pt(models_dir: str | Path | None = None, *, min_bytes: int = 50_000_000) -> Path | None:
    """Locate a valid downloaded ``v5_ru.pt`` weight file (>50 MB) across safe & default Torch Hub dirs."""
    search_dirs: list[Path] = []
    for d in (safe_torch_hub_dir(models_dir), Path.home() / ".cache" / "torch" / "hub"):
        if d not in search_dirs:
            search_dirs.append(d)
    for hub_dir in search_dirs:
        if not hub_dir.is_dir():
            continue
        direct = hub_dir / "snakers4_silero-models_master" / "src" / "silero" / "model" / "v5_ru.pt"
        try:
            if direct.is_file() and direct.stat().st_size >= min_bytes:
                return direct
            for cand in hub_dir.rglob("v5_ru.pt"):
                if cand.is_file() and cand.stat().st_size >= min_bytes:
                    return cand
        except OSError:
            continue
    return None


def certifi_cafile() -> str | None:
    """Return ``certifi.where()`` path if certifi is installed and file exists."""
    try:
        import certifi

        ca = certifi.where()
        if ca and os.path.isfile(ca):
            return ca
    except Exception:
        pass
    return None


def get_ssl_context() -> ssl.SSLContext:
    """Build an SSLContext backed by certifi's CA bundle (or system default fallback)."""
    ca = certifi_cafile()
    if ca:
        return ssl.create_default_context(cafile=ca)
    return ssl.create_default_context()


def apply_certifi_env() -> str | None:
    """Set SSL_CERT_FILE / REQUESTS_CA_BUNDLE for libraries like torch.hub & huggingface_hub."""
    ca = certifi_cafile()
    if ca:
        os.environ.setdefault("SSL_CERT_FILE", ca)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", ca)
    return ca
