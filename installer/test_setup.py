"""Offline Windows setup smoke tests. All writes are confined to disposable profiles."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "win32", "Windows installer")
class WindowsSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="agy setup ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.target = self.base / "My AGY"
        self.package = self.base / "Release"
        self.src = self.package / "agy"
        (self.src / "core").mkdir(parents=True)
        (self.package / "installer").mkdir()
        (self.package / "installer" / "wizard.txt").write_text("wizard")
        (self.src / "project_agy.py").write_text(
            "import sys, pathlib\n"
            "pathlib.Path('ran.txt').write_text(str(sys.prefix), encoding='utf8')\n"
        )
        self.version = self.src / "core" / "__init__.py"
        self.version.write_text('__version__ = "2.4.6.1"')
        self.apk = self.src / "AgyPhone.apk"
        self.apk.write_bytes(b"test APK")
        (self.src / "apk_meta.json").write_text(json.dumps({
            "versionName": "2.4.7", "sha256": hashlib.sha256(self.apk.read_bytes()).hexdigest()
        }))
        for start in (ROOT / "agy").glob("Start Project AGY*"):
            shutil.copyfile(start, self.src / start.name)
        self.env = os.environ.copy()
        self.env.pop("PSModulePath", None)  # let Windows PowerShell load its own built-ins
        for key in ["USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP"]:
            path = self.base / key
            path.mkdir()
            self.env[key] = str(path)

    def setup_cmd(self, *args, uninstall=False, success=True):
        cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
               "-File", str(ROOT / "install.ps1"), "-Silent", "-NoShortcuts", "-NoMcp",
               "-InstallDir", str(self.target)]
        if uninstall:
            cmd.append("-Uninstall")
        else:
            cmd.extend(["-SourceDir", str(self.package), "-Modules", "agyPhone",
                        "-SkipVenv", "-NoModels"])
        proc = subprocess.run(cmd + list(args), env=self.env, cwd=self.base, capture_output=True,
                              timeout=60, text=True, errors="replace")
        self.assertEqual(proc.returncode == 0, success, proc.stdout + proc.stderr)

    def test_repair_launch_and_remove(self):
        self.setup_cmd()
        config = self.target / "data/config.json"
        config.write_bytes(b'{"keep":true}')
        model = self.target / "models/custom"
        model.write_bytes(b"model")
        custom = self.target / "core/personal"
        custom.write_bytes(b"mine")
        self.version.write_text('__version__ = "2.4.7"')
        self.apk.write_bytes(b"new")
        self.setup_cmd(success=False)  # corrupt APK refused
        self.assertEqual((self.target / "AgyPhone.apk").read_bytes(), b"test APK")
        self.apk.write_bytes(b"test APK")
        for _ in range(2):
            self.setup_cmd()
            self.assertEqual((self.target / "core/__init__.py").read_bytes(), self.version.read_bytes())
            self.assertFalse((self.target / "core/core").exists())
            self.assertFalse((self.target / "installer/installer").exists())
        venv = self.target / ".venv"
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
        for start in sorted(self.target.glob("Start Project AGY*")):
            marker = self.target / "ran.txt"
            marker.unlink(missing_ok=True)
            cmd = (["cscript.exe", "//B", "//Nologo", str(start)] if start.suffix == ".vbs"
                   else ["cmd.exe", "/d", "/c", "call", start.name])
            subprocess.run(cmd, check=True, cwd=self.target, env=self.env,
                           timeout=15, stdin=subprocess.DEVNULL)
            for _ in range(100):
                if marker.exists() and marker.stat().st_size:
                    break
                time.sleep(.05)
            self.assertEqual(Path(marker.read_text(encoding="utf8")), venv, start.name)
        changed = self.target / "installer/wizard.txt"
        changed.write_bytes(b"mine")
        self.setup_cmd(uninstall=True)
        self.assertFalse((self.target / "project_agy.py").exists())
        self.assertEqual(config.read_bytes(), b'{"keep":true}')
        self.assertEqual(model.read_bytes(), b"model")
        self.assertEqual(custom.read_bytes(), b"mine")
        self.assertEqual(changed.read_bytes(), b"mine")

    def test_unrelated_folder_and_invalid_manifest(self):
        self.target.mkdir()
        note = self.target / "private"
        note.write_text("keep")
        self.setup_cmd(uninstall=True, success=False)
        self.assertEqual(note.read_text(), "keep")
        self.setup_cmd(success=False)
        self.assertEqual(note.read_text(), "keep")
        self.target = self.base / "Clean"
        self.setup_cmd()
        manifest = self.target / ".agy-install.json"
        original = json.loads(manifest.read_text())
        original["files"].append({"path": "../My AGY/private",
                                  "sha256": hashlib.sha256(note.read_bytes()).hexdigest()})
        manifest.write_text(json.dumps(original))
        self.setup_cmd(uninstall=True, success=False)
        self.assertTrue((self.target / "project_agy.py").exists())
        self.assertEqual(note.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
