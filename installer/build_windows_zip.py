"""Build the common AGY/AGYstorm archive from committed files and a signed APK."""
import argparse
import hashlib
import io
import json
import re
from pathlib import Path
import subprocess
import zipfile


def build(ref: str, apk: Path, dest: Path) -> Path:
    tree = subprocess.check_output(
        ["git", "archive", "--format=zip", ref, "agy", "agy-console", "installer",
         "install.ps1", "Install Project AGY.bat", "LICENSE", "THIRD_PARTY_NOTICES.md", "licenses"],
        cwd=Path(__file__).resolve().parents[1],
    )
    with zipfile.ZipFile(io.BytesIO(tree)) as archive:
        files = {f.filename: archive.read(f) for f in archive.infolist() if not f.is_dir()}
    meta = json.loads(files["agy/apk_meta.json"])
    signed = apk.read_bytes()
    if len(signed) != meta["sizeBytes"] or hashlib.sha256(signed).hexdigest() != meta["sha256"]:
        raise ValueError("Signed AgyPhone.apk does not match agy/apk_meta.json")
    files["agy/AgyPhone.apk"] = signed
    # Existing ZIP updaters copy only the agy subtree. Ship the repair wizard there too.
    for name in ("install.ps1", "installer/ProjectAGY-Setup.ps1", "LICENSE",
                 "THIRD_PARTY_NOTICES.md", "licenses/TinyASR-Apache-2.0.txt"):
        files["agy/" + name] = files[name]
    match = re.search(r'^__version__ = "([0-9.]+)"', files["agy/core/__init__.py"].decode(), re.M)
    if not match:
        raise ValueError("Missing version in core/__init__.py")
    version = match[1]
    dest.mkdir(exist_ok=True, parents=True)
    path = dest / f"Project-AGY-Windows-{version}.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(f"Project-AGY-{version}/{name}")
            entry.create_system = 0
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--ref", default="HEAD")
    args = parser.parse_args()
    print(build(args.ref, args.apk, args.dest))
