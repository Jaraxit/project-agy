"""Regression tests for Git checkout detection and release ZIP layouts."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core import updater


class UpdaterRegressionTests(unittest.TestCase):
    def test_nested_git_checkout_does_not_use_zip_path(self):
        with tempfile.TemporaryDirectory() as td, patch.object(updater.shutil, "which", return_value="git"):
            root = Path(td)
            runtime = root / "agy"
            runtime.mkdir()
            (runtime / "project_agy.py").touch()
            (root / ".git").mkdir()
            (root / "installer").mkdir()
            (root / "installer" / "ProjectAGY-Setup.ps1").touch()
            self.assertTrue(updater._is_git_repo(runtime))
            unrelated = root / "other"
            unrelated.mkdir()
            self.assertFalse(updater._is_git_repo(unrelated))
            (root / "installer" / "ProjectAGY-Setup.ps1").unlink()
            self.assertFalse(updater._is_git_repo(runtime))

    def test_source_zip_includes_only_known_install_helpers(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            runtime = root / "agy"
            runtime.mkdir()
            (runtime / "project_agy.py").touch()
            (runtime / "Install Project AGY.bat").write_text("runtime")
            (root / "Install Project AGY.bat").write_text("duplicate")
            (root / "installer").mkdir()
            (root / "installer" / "ProjectAGY-Setup.ps1").touch()
            (root / "installer" / "unknown.exe").touch()
            (root / "install.ps1").touch()
            found = {rel.as_posix(): src for src, rel in updater._iter_update_files(runtime)}
            self.assertEqual(set(found), {"project_agy.py", "Install Project AGY.bat",
                                         "installer/ProjectAGY-Setup.ps1", "install.ps1"})
            self.assertEqual(found["Install Project AGY.bat"], runtime / "Install Project AGY.bat")


if __name__ == "__main__":
    unittest.main()
