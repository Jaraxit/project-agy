# Installing & Updating Project AGY (`v2.4.7.3`)

Project AGY provides **two official Windows installers** (zero manual Antigravity prompt required) plus a **built-in self-updater**.

## Option 1: One-Line Console Installer (Recommended for PowerShell)

```powershell
irm https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1 | iex
```

What it does automatically:
1. Detects Python `3.10–3.13` (or installs Python `3.12` via `winget` if missing).
2. Downloads the Windows release ZIP and checks its SHA-256 against GitHub metadata. Older releases can use the source archive of the requested tag. Resolution errors stop setup.
3. Installs into `%LOCALAPPDATA%\Project AGY` (preserving existing `data/` and `models/` on upgrades).
4. Creates `.venv` and installs dependencies (`requirements.txt` or CPU-only `requirements-storm.txt`).
5. Downloads **TinyASR (`en-ru-uk`, ~38 MB)** + selected TTS voice (`Silero v5` or `Piper`).
6. Bootstraps `data/config.json` with **`agyScout: false`** (OFF by default) and **`sttEngine: "tinyasr"`**.
7. Installs the `AgyConsole` sidecar plugin and safely registers the **52-tool MCP server** (backing up existing `mcp_config.json` to `.bak`).
8. Creates Desktop & Start Menu shortcuts (`Project AGY`, `AgyHub`, `Update Project AGY`, `Stop Project AGY`).

### Installer CLI Flags

| Flag | Default | Description |
| :--- | :--- | :--- |
| `-Edition agy\|agystorm` | `agy` | Choose full adaptive build or CPU-only laptop edition |
| `-InstallDir <path>` | `%LOCALAPPDATA%\Project AGY` | Custom installation directory |
| `-Modules <list>` | `default` | `default` (4 core modules, **AgyScout OFF**), `all` (all 5), or comma list |
| `-Models <list>` | `tinyasr,silero` | Speech models (`tinyasr`, `silero`, `piper`, `none`) |
| `-NoModels` | off | Skip downloading speech models |
| `-NoMcp` | off | Skip Antigravity MCP registration |
| `-NoShortcuts` | off | Skip Desktop & Start Menu shortcuts |
| `-Autostart` | off | Add Startup folder shortcut |
| `-Gui` | off | Launch the native WPF GUI Setup Wizard |
| `-Version` | `latest` | Release tag such as `v2.4.7.3`, or explicitly `main` for development |
| `-Silent` | off | Non-interactive headless install |
| `-Uninstall` | off | Remove unchanged files from the installation manifest and matching shortcuts |

Examples:
```powershell
# Launch native GUI installer directly from PowerShell
.\install.ps1 -Gui

# Silent CPU-only AGYstorm install with zero optional AgyScout
.\install.ps1 -Edition agystorm -Silent

# Custom location, skip speech models for later download in AgyHub
.\install.ps1 -InstallDir "D:\AI\Project AGY" -NoModels -Silent

# Uninstall
.\install.ps1 -Uninstall
```

## Repair and removal

Extract the ZIP to a separate folder. Stop Project AGY and run the **new** installer, selecting your existing location and edition. This also repairs earlier 2.4.7.2 installations and creates an installation manifest for older copies. Never use an older uninstall script. The automatic updater only selects higher versions.

Setup records file paths and SHA-256 hashes in `.agy-install.json`. The wizard asks before removal. CLI removal with `-Silent` skips the question but still requires a matching manifest. Modified files, personal data, models, the Python environment and external plugin registrations are retained. The installer refuses a different installation directory or a redirected path.

Exit code 2 means the program was installed with missing downloads. Retry failed speech models in AgyHub Settings. If the local APK is absent or outdated, the phone download QR points to the official GitHub release. Exit code 1 indicates an installation error.

## Option 2: Native Windows GUI Setup Wizard

Download the [Windows ZIP](https://github.com/Jaraxit/project-agy/releases/download/v2.4.7.3/Project-AGY-Windows-2.4.7.3.zip), extract it and double-click **`Install Project AGY.bat`** (runs `installer/ProjectAGY-Setup.ps1` — pure PowerShell 5.1 + WPF, **zero Python required**).

- Live **EN | RU** language switcher
- Edition cards (**Project AGY** `#E61C1D` vs **Project AGYstorm** `#7A14FF`)
- Browse folder picker
- Checkboxes for all 5 modules (**AgyScout unchecked by default**)
- Checkboxes for TinyASR (~38 MB), TTS voice, MCP registration, shortcuts, and Windows autostart
- Live progress bar and scrolling install log

## Built-In Auto-Updater

- **From AgyHub UI:** AgyHub checks GitHub releases automatically (throttled every 6 h). When a new version is available, click **Update & Restart** in the banner or in `System → Updates (GitHub)`. It downloads the archive, verifies SHA-256 when provided, preserves `data/` and `models/`, syncs `AgyConsole` UI files, runs `pip install` if `requirements*.txt` changed, and restarts the daemon automatically — then reloads your browser tab.
- **From Desktop / CLI:** Double-click **`Update Project AGY.bat`** or run:
  ```powershell
  python project_agy.py --check-update
  python project_agy.py --update
  ```

> **Privacy note:** `AgyScout` is **OFF by default** (`agyScout: false`) and its periodic screen screenshots are **OFF by default** (`scoutScreenshotsEnabled: false`). Both can be toggled off completely in AgyHub or left unchecked during installation.
