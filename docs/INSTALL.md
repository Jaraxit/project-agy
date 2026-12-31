# Installing & Updating Project AGY (`v2.4.6.1`)

Project AGY provides **two official Windows installers** (zero manual Antigravity prompt required) plus a **built-in self-updater**.

## Option 1: One-Line Console Installer (Recommended for PowerShell)

```powershell
irm https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1 | iex
```

What it does automatically:
1. Detects Python `3.10–3.13` (or installs Python `3.12` via `winget` if missing).
2. Downloads the latest GitHub release archive (`main` fallback if API unavailable).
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
| `-Silent` | off | Non-interactive headless install |
| `-Uninstall` | off | Remove shortcuts and optionally delete install folder |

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

## Option 2: Native Windows GUI Setup Wizard

Double-click **`Install Project AGY.bat`** (runs `installer/ProjectAGY-Setup.ps1` — pure PowerShell 5.1 + WPF, **zero Python required**).

- Live **EN | RU** language switcher
- Edition cards (**Project AGY** `#E61C1D` vs **Project AGYstorm** `#7A14FF`)
- Browse folder picker
- Checkboxes for all 5 modules (**AgyScout unchecked by default**)
- Checkboxes for TinyASR (~38 MB), TTS voice, MCP registration, shortcuts, and Windows autostart
- Live progress bar and scrolling install log

## Built-In Auto-Updater (Zero Reinstall Needed)

- **From AgyHub UI:** AgyHub checks GitHub releases automatically (throttled every 6 h). When a new version is available, click **Update & Restart** in the banner or in `System → Updates (GitHub)`. It downloads the archive, verifies SHA-256 when provided, preserves `data/` and `models/`, syncs `AgyConsole` UI files, runs `pip install` if `requirements*.txt` changed, and restarts the daemon automatically — then reloads your browser tab.
- **From Desktop / CLI:** Double-click **`Update Project AGY.bat`** or run:
  ```powershell
  python project_agy.py --check-update
  python project_agy.py --update
  ```

> **Privacy note:** `AgyScout` is **OFF by default** (`agyScout: false`) and its periodic screen screenshots are **OFF by default** (`scoutScreenshotsEnabled: false`). Both can be toggled off completely in AgyHub or left unchecked during installation.
