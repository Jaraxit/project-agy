"""GitHub Releases & Git auto-updater for Project AGY / AGYstorm.

Supports:
- Public repositories (zero auth required).
- Private / Collaborator repositories via optional local ``updateGithubToken``
  in ``data/config.json``, ``GITHUB_TOKEN`` / ``PROJECT_AGY_GITHUB_TOKEN`` env,
  or an existing ``gh auth login`` session (``gh auth token``).

Never overwrites user runtime state (``data/``, ``models/``, Android signing
keys, or ``desktop-hub/node_modules/``) and defends ZIP extraction against
path-traversal attacks.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import zipfile

log = logging.getLogger("project_agy.updater")

APP_VERSION = "2.4.5.1"
DEFAULT_REPO = "Jaraxit/project-agy"
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_MAX_ZIP_ENTRIES = 5000
_MAX_ZIP_FILE_BYTES = 128 * 1024 * 1024
_MAX_ZIP_TOTAL_BYTES = 512 * 1024 * 1024

PROTECTED_TOP_DIRS = {"data", "models", ".git", ".gradle", ".kotlin"}
PROTECTED_REL_PARTS = {"node_modules", "__pycache__"}
PROTECTED_FILE_NAMES = {"keystore.properties", "local.properties"}
PROTECTED_SUFFIXES = (".jks", ".keystore", ".log")


class _SafeAuthRedirect(urllib.request.HTTPRedirectHandler):
    """Strip Authorization on cross-origin redirects and reject HTTPS->HTTP downgrades."""

    def redirect_request(self, req_obj, fp, code, msg, headers, newurl):
        old_p = urllib.parse.urlparse(req_obj.full_url)
        new_p = urllib.parse.urlparse(newurl)
        if old_p.scheme.lower() == "https" and new_p.scheme.lower() != "https":
            raise urllib.error.URLError(f"Refused insecure redirect downgrade to {new_p.scheme!r}")
        new_req = super().redirect_request(req_obj, fp, code, msg, headers, newurl)
        if new_req is not None:
            if (old_p.netloc or "").lower() != (new_p.netloc or "").lower():
                for hk in list(new_req.headers.keys()):
                    if hk.lower() == "authorization":
                        del new_req.headers[hk]
                for hk in list(new_req.unredirected_hdrs.keys()):
                    if hk.lower() == "authorization":
                        del new_req.unredirected_hdrs[hk]
        return new_req


def _build_safe_opener():
    from core.ssl_utils import get_ssl_context

    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=get_ssl_context()),
        _SafeAuthRedirect(),
    )


def parse_semver(version: str) -> tuple[int, ...]:
    """Parse ``v2.2.8.1`` or ``2.4.5-rc.1`` for numeric comparison."""
    raw = str(version or "").strip().lstrip("vV")
    pre = re.fullmatch(r"(\d+\.\d+\.\d+)-?(alpha|beta|rc)\.?(\d*)", raw, re.I)
    if pre:
        tag_rank = {"alpha": -3, "beta": -2, "rc": -1}[pre[2].lower()]
        num = int(pre[3]) if pre[3] else 0
        return (*map(int, pre[1].split(".")), tag_rank, num)
    nums = [int(p) for p in re.findall(r"\d+", raw)[:5]]
    return tuple(nums) if nums else (0,)


def is_newer(remote_version: str, local_version: str = APP_VERSION) -> bool:
    r = list(parse_semver(remote_version))
    l = list(parse_semver(local_version))
    width = max(len(r), len(l))
    r.extend([0] * (width - len(r)))
    l.extend([0] * (width - len(l)))
    return tuple(r) > tuple(l)


def validate_repo(repo: str) -> str:
    clean = str(repo or "").strip().strip("/")
    clean = re.sub(r"^https?://github\.com/", "", clean, flags=re.I)
    clean = re.sub(r"\.git$", "", clean, flags=re.I).strip("/")
    if not _REPO_RE.match(clean):
        raise ValueError(f"Invalid GitHub repository slug: {repo!r} (expected owner/repo)")
    for seg in clean.split("/"):
        if seg in (".", "..") or ".." in seg or seg.endswith("."):
            raise ValueError(f"Invalid GitHub repository segment: {repo!r}")
    return clean


def mask_token(token: str) -> str:
    tok = str(token or "").strip()
    if not tok:
        return ""
    if len(tok) <= 8:
        return "•" * len(tok)
    return f"{tok[:4]}…{tok[-4:]}"


def resolve_github_token(explicit_token: str = "") -> tuple[str, str]:
    """Return ``(token, source)`` where source is config|env|gh_cli|git_credential|none."""
    tok = str(explicit_token or "").strip()
    if tok:
        return tok, "config"
    for env_key in ("PROJECT_AGY_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        ev = os.environ.get(env_key, "").strip()
        if ev:
            return ev, "env"
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    gh_exe = shutil.which("gh")
    if gh_exe:
        try:
            proc = subprocess.run(
                [gh_exe, "auth", "token"],
                capture_output=True,
                text=True,
                timeout=3.5,
                check=False,
                creationflags=no_window,
            )
            if proc.returncode == 0:
                lines = (proc.stdout or "").strip().splitlines()
                gh_tok = lines[0].strip() if lines else ""
                if gh_tok:
                    return gh_tok, "gh_cli"
        except Exception:
            pass
    git_exe = shutil.which("git")
    if git_exe:
        try:
            git_env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
            proc = subprocess.run(
                [git_exe, "-c", "credential.interactive=never", "credential", "fill"],
                input="protocol=https\nhost=github.com\n\n",
                capture_output=True,
                text=True,
                timeout=3.5,
                check=False,
                env=git_env,
                creationflags=no_window,
            )
            if proc.returncode == 0:
                for line in (proc.stdout or "").splitlines():
                    if line.startswith("password="):
                        git_tok = line.split("=", 1)[1].strip()
                        if git_tok:
                            return git_tok, "git_credential"
        except Exception:
            pass
    return "", "none"


def _github_headers(token: str, accept: str = "application/vnd.github+json") -> dict[str, str]:
    headers = {
        "Accept": accept,
        "User-Agent": f"ProjectAGY-Updater/{APP_VERSION}",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _pick_release_asset(release: dict[str, Any], edition: str = "agy") -> dict[str, Any] | None:
    assets = release.get("assets")
    if not isinstance(assets, list):
        return None
    zips = [
        a for a in assets
        if isinstance(a, dict) and str(a.get("name") or "").lower().endswith(".zip")
    ]
    if not zips:
        return None
    want_storm = str(edition or "agy").strip().lower() == "agystorm"
    preferred = [
        a for a in zips
        if ("agystorm" in str(a.get("name") or "").lower()) == want_storm
    ]
    pool = preferred or zips
    # Prefer Manual Install zip (direct code replacement), then Recommended Install zip.
    for kw in ("manual", "install", "recommended"):
        for a in pool:
            if kw in str(a.get("name") or "").lower():
                return a
    return pool[0]


def _is_git_repo(root_dir: Path) -> bool:
    return (root_dir / ".git").exists() and shutil.which("git") is not None


def _is_protected_rel(rel_path: Path) -> bool:
    parts = [p.lower() for p in rel_path.parts]
    if not parts:
        return True
    if parts[0] in PROTECTED_TOP_DIRS:
        return True
    if any(p in PROTECTED_REL_PARTS for p in parts):
        return True
    name_low = rel_path.name.lower()
    if name_low in PROTECTED_FILE_NAMES:
        return True
    if any(name_low.endswith(sfx) for sfx in PROTECTED_SUFFIXES):
        return True
    return False


def _check_for_update_impl(
    *,
    repo: str = DEFAULT_REPO,
    current_version: str = APP_VERSION,
    token: str = "",
    edition: str = "agy",
    root_dir: str | Path | None = None,
    timeout: float = 12.0,
) -> tuple[dict[str, Any], str]:
    """Internal helper returning ``(info, resolved_token)`` without leaking token in info."""
    try:
        slug = validate_repo(repo or DEFAULT_REPO)
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "currentVersion": current_version}, ""

    eff_token, auth_source = resolve_github_token(token)
    root = Path(root_dir).resolve() if root_dir else Path(__file__).resolve().parent.parent
    is_git = _is_git_repo(root)
    url = f"https://api.github.com/repos/{slug}/releases/latest"
    req = urllib.request.Request(url, headers=_github_headers(eff_token), method="GET")

    try:
        opener = _build_safe_opener()
        with opener.open(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        if not isinstance(data, dict):
            return {
                "ok": False,
                "error": "GitHub API вернул неожиданный формат ответа (ожидался JSON-объект).",
                "repo": slug,
                "authSource": auth_source,
                "currentVersion": current_version,
                "isGitRepo": is_git,
            }, eff_token
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            hint = (
                "Репозиторий не найден, приватный (войдите через `gh auth login` или укажите Collaborator PAT) либо релизов ещё нет."
                if auth_source == "none"
                else "Релизы не найдены или у токена нет доступа к репозиторию (нужен доступ Collaborator / scope `repo`)."
            )
            return {
                "ok": False,
                "error": f"HTTP 404: {hint}",
                "statusCode": 404,
                "repo": slug,
                "authSource": auth_source,
                "currentVersion": current_version,
                "isGitRepo": is_git,
            }, eff_token
        if exc.code in (401, 403):
            return {
                "ok": False,
                "error": f"HTTP {exc.code}: Проверьте GitHub токен (нужен доступ Collaborator / rate limit).",
                "statusCode": exc.code,
                "repo": slug,
                "authSource": auth_source,
                "currentVersion": current_version,
                "isGitRepo": is_git,
            }, eff_token
        return {
            "ok": False,
            "error": f"GitHub API HTTP {exc.code}",
            "statusCode": exc.code,
            "repo": slug,
            "authSource": auth_source,
            "currentVersion": current_version,
            "isGitRepo": is_git,
        }, eff_token
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Не удалось проверить обновления: {exc}",
            "repo": slug,
            "authSource": auth_source,
            "currentVersion": current_version,
            "isGitRepo": is_git,
        }, eff_token

    tag = str(data.get("tag_name") or "").strip()
    remote_ver = tag.lstrip("vV") or "0.0.0"
    asset = _pick_release_asset(data, edition=edition)
    body = str(data.get("body") or "").strip()
    notes_preview = body[:800] + ("…" if len(body) > 800 else "")
    update_available = is_newer(remote_ver, current_version)
    return {
        "ok": True,
        "repo": slug,
        "authSource": auth_source,
        "currentVersion": current_version,
        "latestVersion": remote_ver,
        "tagName": tag,
        "updateAvailable": update_available,
        "releaseName": str(data.get("name") or tag),
        "publishedAt": str(data.get("published_at") or ""),
        "htmlUrl": str(data.get("html_url") or ""),
        "notes": notes_preview,
        "method": "git" if is_git else "zip",
        "isGitRepo": is_git,
        "assetName": str(asset.get("name") or "") if asset else "",
        "assetApiUrl": str(asset.get("url") or "") if asset else "",
        "assetBrowserUrl": str(asset.get("browser_download_url") or "") if asset else "",
        "assetDigest": str(asset.get("digest") or "") if asset else "",
        "assetSizeBytes": int(asset.get("size") or 0) if asset else 0,
        "zipballUrl": str(data.get("zipball_url") or ""),
    }, eff_token


def check_for_update(
    *,
    repo: str = DEFAULT_REPO,
    current_version: str = APP_VERSION,
    token: str = "",
    edition: str = "agy",
    root_dir: str | Path | None = None,
    timeout: float = 12.0,
) -> dict[str, Any]:
    """Query GitHub latest release and compare semver against ``current_version``."""
    info, _ = _check_for_update_impl(
        repo=repo,
        current_version=current_version,
        token=token,
        edition=edition,
        root_dir=root_dir,
        timeout=timeout,
    )
    return info


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    """Safely extract a zip archive rejecting traversal, symlinks, ADS, reserved names, and zip-bombs."""
    dest_root = dest_dir.resolve()
    total_written = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > _MAX_ZIP_ENTRIES:
            raise ValueError(f"Update zip exceeds max entry count ({len(infos)} > {_MAX_ZIP_ENTRIES})")
        for info in infos:
            name = info.filename.replace("\\", "/")
            if not name or name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ":" in name:
                raise ValueError(f"Unsafe zip entry path: {info.filename!r}")
            for part in name.split("/"):
                if not part:
                    continue
                stem = part.split(".", 1)[0].upper()
                if stem in _WIN_RESERVED_NAMES:
                    raise ValueError(f"Reserved Windows device name in update zip: {info.filename!r}")
            # Reject POSIX symlinks stored inside zip
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise ValueError(f"Refusing symlink inside update zip: {info.filename!r}")
            target = (dest_root / name).resolve()
            if not target.is_relative_to(dest_root):
                raise ValueError(f"Path traversal blocked in update zip: {info.filename!r}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                file_written = 0
                with zf.open(info, "r") as src, open(target, "wb") as dst:
                    while True:
                        chunk = src.read(65536)
                        if not chunk:
                            break
                        file_written += len(chunk)
                        total_written += len(chunk)
                        if file_written > _MAX_ZIP_FILE_BYTES:
                            raise ValueError(f"Update zip entry too large: {info.filename!r}")
                        if total_written > _MAX_ZIP_TOTAL_BYTES:
                            raise ValueError("Update zip exceeds total extracted size cap")
                        dst.write(chunk)


def _locate_payload_root(extracted_dir: Path) -> Path:
    """Find the directory containing ``project_agy.py`` inside an extracted release zip."""
    if (extracted_dir / "project_agy.py").is_file():
        return extracted_dir
    for depth1 in extracted_dir.iterdir():
        if not depth1.is_dir():
            continue
        if (depth1 / "project_agy.py").is_file():
            return depth1
        if (depth1 / "agy" / "project_agy.py").is_file():
            return depth1 / "agy"
        for depth2 in depth1.iterdir():
            if depth2.is_dir() and (depth2 / "project_agy.py").is_file():
                return depth2
    # Fallback: unwrap single wrapper directory
    entries = [p for p in extracted_dir.iterdir() if p.name != "__MACOSX"]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return extracted_dir


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def _prune_old_backups(backup_root: Path, keep: int = 3) -> None:
    try:
        if not backup_root.is_dir():
            return
        dirs = sorted((p for p in backup_root.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)
        for old in dirs[keep:]:
            shutil.rmtree(old, ignore_errors=True)
    except Exception:
        log.debug("Failed pruning old update backups in %s", backup_root, exc_info=True)


def apply_update(
    *,
    root_dir: str | Path,
    repo: str = DEFAULT_REPO,
    current_version: str = APP_VERSION,
    token: str = "",
    edition: str = "agy",
    timeout: float = 120.0,
    force: bool = False,
    expected_sha256: str = "",
    require_digest: bool = False,
) -> dict[str, Any]:
    """Download and apply the latest GitHub release safely without touching user data."""
    root = Path(root_dir).resolve()
    info, eff_token = _check_for_update_impl(
        repo=repo,
        current_version=current_version,
        token=token,
        edition=edition,
        root_dir=root,
    )
    if not info.get("ok"):
        return info
    if not info.get("updateAvailable") and not force:
        return {
            "ok": True,
            "updated": False,
            "reason": "up_to_date",
            "currentVersion": current_version,
            "latestVersion": info.get("latestVersion"),
            "tagName": info.get("tagName"),
            "restartRequired": False,
        }

    # 1. Git checkout fast-forward update
    if _is_git_repo(root):
        try:
            st = subprocess.run(
                ["git", "status", "--porcelain", "--untracked-files=no"],
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if st.returncode != 0:
                return {
                    "ok": False,
                    "error": f"git status завершился с ошибкой: {(st.stderr or st.stdout).strip()[:300]}",
                    "method": "git",
                }
            if st.stdout.strip():
                return {
                    "ok": False,
                    "error": "В git-репозитории есть локальные незакоммиченные изменения. Сначала сохраните их или примените обновление вручную.",
                    "method": "git",
                }
            git_env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
            git_cmd = ["git"]
            if eff_token:
                basic = base64.b64encode(f"x-access-token:{eff_token}".encode("utf-8")).decode("ascii")
                git_cmd.extend(["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}"])
            git_cmd.extend(["pull", "--ff-only"])
            pull = subprocess.run(
                git_cmd,
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
                env=git_env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if pull.returncode != 0:
                return {
                    "ok": False,
                    "error": f"git pull завершился с ошибкой: {(pull.stderr or pull.stdout).strip()[:300]}",
                    "method": "git",
                }
            return {
                "ok": True,
                "updated": True,
                "method": "git",
                "updatedVersion": info.get("latestVersion"),
                "output": (pull.stdout or "").strip()[:500],
                "restartRequired": True,
            }
        except Exception as exc:
            return {"ok": False, "error": f"Ошибка git-обновления: {exc}", "method": "git"}

    # 2. Release ZIP / zipball download with staging + backup + optional digest verification
    dl_url = info.get("assetApiUrl") if (eff_token and info.get("assetApiUrl")) else (info.get("assetBrowserUrl") or info.get("zipballUrl"))
    if not dl_url:
        return {"ok": False, "error": "В последнем релизе нет ZIP-архива для обновления."}

    raw_digest = str(expected_sha256 or "").strip()
    if not raw_digest and dl_url in (info.get("assetApiUrl"), info.get("assetBrowserUrl")):
        raw_digest = str(info.get("assetDigest") or "").strip()
    want_sha256 = raw_digest.split(":", 1)[-1].strip().lower() if raw_digest else ""
    if require_digest and not want_sha256:
        return {"ok": False, "error": "Релиз не содержит ожидаемый SHA-256 digest.", "method": "zip"}

    accept = "application/octet-stream" if (eff_token and dl_url == info.get("assetApiUrl")) else "application/vnd.github+json"
    req = urllib.request.Request(dl_url, headers=_github_headers(eff_token, accept=accept), method="GET")

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_root = root / "data" / "update_backup"
    backup_dir = backup_root / ts

    with tempfile.TemporaryDirectory(prefix="agy_update_") as td:
        tmp_dir = Path(td)
        zip_path = tmp_dir / "release.zip"
        stage_dir = tmp_dir / "extracted"
        stage_dir.mkdir(parents=True, exist_ok=True)
        try:
            opener = _build_safe_opener()
            with opener.open(req, timeout=timeout) as resp, open(zip_path, "wb") as out:
                shutil.copyfileobj(resp, out)
        except Exception as exc:
            return {"ok": False, "error": f"Ошибка загрузки релиза: {exc}", "method": "zip"}

        sha256_verified = False
        if want_sha256:
            got_sha256 = _file_sha256(zip_path)
            if got_sha256 != want_sha256:
                return {
                    "ok": False,
                    "error": f"Проверка целостности SHA-256 не пройдена (ожидался {want_sha256[:12]}…, получен {got_sha256[:12]}…).",
                    "method": "zip",
                }
            sha256_verified = True

        try:
            _safe_extract_zip(zip_path, stage_dir)
        except Exception as exc:
            return {"ok": False, "error": f"Архив обновления отклонён проверкой безопасности: {exc}", "method": "zip"}

        payload_root = _locate_payload_root(stage_dir)
        copied = 0
        backed_up = 0
        replaced_records: list[tuple[Path, Path | None]] = []
        created_dirs: list[Path] = []
        try:
            for src in payload_root.rglob("*"):
                if not src.is_file():
                    continue
                rel = src.relative_to(payload_root)
                if _is_protected_rel(rel):
                    continue
                dst = (root / rel).resolve()
                if not dst.is_relative_to(root):
                    continue
                missing_parents: list[Path] = []
                cur_p = dst.parent
                while cur_p != root and not cur_p.exists():
                    missing_parents.append(cur_p)
                    cur_p = cur_p.parent
                dst.parent.mkdir(parents=True, exist_ok=True)
                created_dirs.extend(missing_parents)
                bak_path: Path | None = None
                if dst.exists():
                    bak = backup_dir / rel
                    bak.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(dst, bak)
                    bak_path = bak
                    backed_up += 1
                tmp_dst = dst.with_name(f".{dst.name}.{os.getpid()}.upd_tmp")
                try:
                    shutil.copy2(src, tmp_dst)
                    os.replace(tmp_dst, dst)
                finally:
                    try:
                        tmp_dst.unlink(missing_ok=True)
                    except OSError:
                        pass
                replaced_records.append((dst, bak_path))
                copied += 1
        except Exception as exc:
            rollback_errors: list[str] = []
            for dst_r, bak_r in reversed(replaced_records):
                try:
                    if bak_r is not None and bak_r.exists():
                        tmp_rb = dst_r.with_name(f".{dst_r.name}.{os.getpid()}.rb_tmp")
                        shutil.copy2(bak_r, tmp_rb)
                        os.replace(tmp_rb, dst_r)
                    elif dst_r.exists():
                        dst_r.unlink()
                except Exception as rb_exc:
                    log.exception("Failed rolling back %s", dst_r)
                    rollback_errors.append(f"{dst_r.name}: {rb_exc}")
            for d_new in sorted(set(created_dirs), key=lambda p: len(p.parts), reverse=True):
                try:
                    d_new.rmdir()
                except OSError:
                    pass
            err_msg = f"Обновление отменено и откачено из бэкапа: {exc}"
            if rollback_errors:
                err_msg += f" (ошибки отката: {'; '.join(rollback_errors[:3])})"
            return {
                "ok": False,
                "error": err_msg,
                "method": "zip",
            }

    if backed_up > 0:
        _prune_old_backups(backup_root, keep=3)

    return {
        "ok": True,
        "updated": True,
        "method": "zip",
        "updatedVersion": info.get("latestVersion"),
        "tagName": info.get("tagName"),
        "filesUpdated": copied,
        "filesBackedUp": backed_up,
        "sha256Verified": sha256_verified,
        "backupDir": str(backup_dir) if backed_up > 0 else "",
        "restartRequired": True,
    }


__all__ = [
    "APP_VERSION",
    "DEFAULT_REPO",
    "apply_update",
    "check_for_update",
    "is_newer",
    "mask_token",
    "parse_semver",
    "resolve_github_token",
    "validate_repo",
]
