<div align="center">

<img src="docs/assets/icon-default.png" width="92" alt="Project AGY logo" />

# Project AGY

**Extend Google Antigravity with desktop control, voice commands and an Android companion.**

**English | [Русский](README.ru.md)**

[![Version](https://img.shields.io/badge/version-v2.4.7.3-E61C1D?style=for-the-badge)](https://github.com/Jaraxit/project-agy/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-22C55E?style=for-the-badge)](LICENSE)
[![MCP Tools](https://img.shields.io/badge/MCP-52%20Tools-F59E0B?style=for-the-badge)](#modularity)
[![CI](https://github.com/Jaraxit/project-agy/actions/workflows/ci.yml/badge.svg?style=for-the-badge)](https://github.com/Jaraxit/project-agy/actions/workflows/ci.yml)

[What Project AGY adds to Antigravity](#what-project-agy-adds-to-antigravity) · [Compare modules](#compare-modules) · [Quick Start](#quick-install) · [Modularity](#modularity) · [Auto-Update](#auto-update) · [Benchmarks](#benchmarks) · [For Engineers](#for-engineers--developers) · **[Русская версия](README.ru.md)**

</div>

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-jaraxit-project-agy-1183be98/badge.svg)](https://www.tensorblock.co/mcp/servers/github-jaraxit-project-agy-1183be98)

## What Project AGY adds to Antigravity

**Project AGY** connects Antigravity CLI (`agy.exe`) to your desktop and phone. Antigravity handles the task. You choose which tools the agent can use and how you want to interact with it.

For example, after changing a settings screen, ask Antigravity to check the running app:

> Open Settings, switch to dark mode, then reopen Settings. Check that the theme was saved and the labels are still readable. Send me the result on my phone.

**AgyDive** can click through the app and inspect the result on screen. **AgyConsole** shows the code changes as they happen. With **AgyPhone** connected, you can reply from an Android notification.

| What you want to do | Module |
| --- | --- |
| Test a UI change in a running app using the mouse and keyboard | **AgyDive** |
| Give Antigravity a voice command or type a quick request without switching windows | **AgyQuickTask / Nevada** |
| Receive task updates, answer calls and reply from Android | **AgyPhone** |
| Follow diffs and background tasks inside Antigravity | **AgyConsole** |
| Track a GitHub issue or keep a long task going across restarts | **AgyScout** |

Start with **AgyDive** if you only need UI testing. In **AgyHub**, you can choose modules, enable individual MCP tools and edit the instructions Antigravity receives.

> [!NOTE]
> **AgyScout** and periodic screenshots are off by default. Scout asks before delegating work to Antigravity unless you [opt in to idle delegation](agy/SCOUT.md) for new long tasks. This mode waits for five minutes without input and interrupts the run when you return.

## Quick Install

**Requirements:** Windows 10 or 11 and an Antigravity account for agent features. Choose Project AGY or the lighter CPU-only AGYstorm edition during setup.

### Connect Antigravity CLI (`agy.exe`)

The agent features use **Antigravity CLI**. If you already use it, run `agy models` to check your setup and skip to the installer. Local wake word detection and speech recognition work independently.

1. **Install Antigravity CLI** (PowerShell):
   ```powershell
   irm https://antigravity.google/cli/install.ps1 | iex
   ```
2. **Sign in to your account:**
   ```powershell
   agy login
   ```
3. **Verify the connection & available models:**
   ```powershell
   agy models
   ```
4. **Path detection (automatic):** Project AGY looks for `agy` / `agy.exe` on `PATH` and in `%LOCALAPPDATA%\agy\bin\agy.exe`. If you installed it elsewhere, set `agyPath` in `data/config.json` or the `PROJECT_AGY_AGY_PATH` environment variable.

> Restart your terminal or Project AGY after installing `agy.exe` so the updated `PATH` is picked up.

### Install Project AGY

Choose one of the two installers below.

#### Option A — One-Line PowerShell Console Installer

```powershell
irm https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1 | iex
```

Automatically checks/installs Python `3.10–3.13` via `winget`, downloads the latest release, sets up `.venv`, grabs **TinyASR (~38 MB)** + TTS voice, registers the **52-tool MCP server** (backing up existing config), installs `AgyConsole`, keeps **`AgyScout` OFF by default**, and creates Desktop & Start Menu shortcuts.

#### Option B — Windows setup wizard

Download the [Windows ZIP](https://github.com/Jaraxit/project-agy/releases/download/v2.4.7.3/Project-AGY-Windows-2.4.7.3.zip), extract it to a separate folder and double-click **`Install Project AGY.bat`**. The package includes both editions and the signed APK.

| English Setup Wizard | Русский мастер установки |
| :---: | :---: |
| ![Project AGY GUI Setup Wizard EN](docs/assets/installer-gui-en.png) | ![Project AGY GUI Setup Wizard RU](docs/assets/installer-gui-ru.png) |

See [`docs/INSTALL.md`](docs/INSTALL.md) for all CLI flags (`-Edition agystorm`, `-InstallDir`, `-Modules`, `-NoModels`, `-Silent`, `-Uninstall`).

---

## Auto-Update

Update Project AGY from AgyHub or the command line.

- **One-Click in AgyHub:** AgyHub checks GitHub releases automatically (throttled every 6 h). When a new version drops, a subtle banner appears — click **Update & Restart**. It safely downloads the release, verifies SHA-256 when provided, preserves `data/` and `models/`, syncs `AgyConsole` UI files, updates `pip` packages if `requirements*.txt` changed, restarts the daemon cleanly, and reloads your browser automatically.
- **Standalone BAT / CLI:** Double-click **`Update Project AGY.bat`** or run:
  ```powershell
  python project_agy.py --check-update
  python project_agy.py --update
  ```

---

## Modularity

Open **AgyHub → Modules** to choose what Antigravity can use. The default installation enables four of the five modules.

| English (`Modules` Tab — 4/5 Default, `AgyScout` OFF) | Русский (вкладка «Модули» — 4/5, `AgyScout` ВЫКЛ) |
| :---: | :---: |
| ![AgyHub Modules EN](docs/assets/agyhub-modules-en.png) | ![AgyHub Modules RU](docs/assets/agyhub-modules-ru.png) |

1. **52 Individually Toggleable MCP Tools** grouped by `PHONE`, `PC`, `CORE`, `POWER`, and `DIAG` — disable any single tool right in AgyHub.
2. **7 Modular System Prompt Sections** for Antigravity — toggle, customize, preview, and sync directly to `GEMINI.md`.
3. **Hot-Swappable AI & Speech Engines:**
   - **STT:** `TinyASR` (`en-ru-uk`, ~38 MB, default) · `GigaAM v3` · `Whisper large-v3 / turbo`
   - **TTS:** `Silero v5` · `Piper` (CPU local) · `Edge TTS` · `SAPI`
   - **LLM:** Gemini ACP (multiple effort levels) · optional local OpenAI-compatible endpoints
4. **2 Editions:** **Project AGY** (`#E61C1D` obsidian/red, GPU/CPU adaptive) and **Project AGYstorm** (`#7A14FF` violet, CPU-only low-RAM profile).

---

## Compare modules

### AgyScout · Ongoing tasks

Where should the work continue after you close the chat?

| Assistant | Where it runs | Example |
| --- | --- | --- |
| **AgyScout** | On your Windows PC alongside Antigravity CLI | Track a GitHub issue across restarts. For a new long task, you can let Scout hand work to Antigravity after five minutes without keyboard or mouse input. |
| [Grok Bot](https://grok.com/help/products-and-models/what-is-grok-bot) | Persistent cloud computer | Start a routine on a schedule or when an event arrives from GitHub, Slack or Gmail. The bot asks before risky steps. |
| [OpenAI Dots](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot) | A dedicated cloud computer, with optional access to your computer through the ChatGPT desktop app | Give your dot a project goal and let it work between conversations using connected apps and saved context. |

AgyScout needs your PC running. If you want it to work while you step away, [idle delegation](agy/SCOUT.md) is a separate opt-in. Returning to the keyboard or mouse interrupts the run.

### AgyPhone · Reaching Antigravity from your phone

| Client | Connects to | What you can do away from your desk |
| --- | --- | --- |
| **AgyPhone** | Android → Project AGY on your PC | Ask the agent to call when a build finishes, reply from a notification or check your remaining quota. The APK is included with Project AGY. |
| [Antigravity Remote Control](https://antigravity.google/docs/remote-control/?tab=mobile) | Android, iOS, iPadOS or browser → local Antigravity App and CLI sessions | Continue an existing session from another device using the same workspace and tools. |
| [ZeroG](https://apps.apple.com/bb/app/zerog-remote-for-antigravity/id6763589468) | iPhone → Antigravity IDE | Chat, attach files, approve requests and optionally run terminal commands. Free download with a paid Pro upgrade. |

If you just want to continue a CLI session on your phone, start with Google’s Remote Control. AgyPhone is useful when you want the agent to reach you, for example when it needs an answer to continue.

### AgyDive · Desktop control

| Agent | Where you start | Example |
| --- | --- | --- |
| **AgyDive** | Antigravity via Project AGY | After a code change, use the built-in `tester` mode to operate the running app and check the result on screen. |
| [OpenAI Skydive](https://deploymentsafety.openai.com/gpt-6-1-terra/skydive) | ChatGPT | Describe a desktop task by voice or keyboard and let the agent operate the computer. |

In our [20-task GUI benchmark](#benchmarks), both agents completed every task. AgyDive 2.4.7 finished in **44.92**, **52.72** and **54.73 seconds**. The single Skydive run took **47.42 seconds**, between AgyDive’s best time and its median. One reference run cannot establish which is typically faster.

---

## Visual Tour

### AgyHub Control Panel (EN / RU)

| English | Русский |
| :---: | :---: |
| ![AgyHub Overview EN](docs/assets/agyhub-en.png) | ![AgyHub Overview RU](docs/assets/agyhub-ru.png) |

### AgyDive Overlay & AgyConsole Live Matrix (`v2.4.7`)

| AgyDive (`v2.4.7` HUD Badge) | AgyConsole (`v2.4.7` HUD Badge) |
| :---: | :---: |
| ![AgyDive Overlay v2.4.7.3](docs/assets/demo-agydive.png) | ![AgyConsole Matrix v2.4.7.3](docs/assets/demo-agyconsole.png) |

### AgyScout (off by default)

| English | Русский |
| :---: | :---: |
| ![AgyScout EN](docs/assets/agyscout-en.png) | ![AgyScout RU](docs/assets/agyscout-ru.png) |

### Animated Demos

| AgyQuickTask | AgyDive | AgyPhone |
| :---: | :---: | :---: |
| ![AgyQuickTask Demo](docs/assets/demo-agyquicktask.gif) | ![AgyDive Demo](docs/assets/demo-agydive.gif) | ![AgyPhone Demo](docs/assets/demo-agyphone.gif) |

---

## Benchmarks

### 1. Speech Recognition (STT): TinyASR vs GigaAM v3 vs Whisper large-v3

Empirical 18-clip 16 kHz evaluation (`10 RU Piper`, `4 EN SAPI`, `2 noisy 12 dB`, `2 silence/white noise`):

| Engine | Model Load | RSS Δ (RAM) | Avg Latency | RU CER | EN WER | Noisy (12 dB) WER | Hallucinations |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| **`TinyASR en-ru-uk` (Default, CPU 4t)** | **`270 ms`** | **`58.7 MB`** | **`59.6 ms`** | **`6.7%`** | **`8.3%`** | **`0.0%`** | **`0 / 2`** |
| `GigaAM v3 int8` (CPU 4t) | `1478 ms` | `271.4 MB` | `129.9 ms` | `10.8%` | `39.9%` | `52.4%` | `0 / 2` |
| `Whisper large-v3` (CUDA, auto) | `6508 ms` | `654.9 MB` | `1183.4 ms` | `11.0%` | `4.2%` | `0.0%` | `1 / 2` |

### 2. Visual Screen Agent: AgyDive vs OpenAI Skydive

| Benchmark | System / Build | Score | Time | Notes |
| :--- | :--- | :---: | ---: | :--- |
| **Benchmark v1** (30 tasks) | `AgyDive v2.4.0` | `30 / 30` | `303.52 s` | Baseline |
| **Benchmark v1** (30 tasks) | `AgyDive v2.4.4` (`P12_clean`) | `30 / 30` | `153.31 s` | `-49.5%` faster than `v2.4.0` |
| **Benchmark v1** (30 tasks) | `AgyDive v2.4.5.2` | `30 / 30` | `143.70 s` | `-52.6%` faster than `v2.4.0` |
| **Benchmark v1** (30 tasks) | `OpenAI Skydive` (reference) | `30 / 30` | `93.50 s`  | Reference run |
| **Benchmark v2** (20 GUI tasks) | `AgyDive v2.4.5.2` (baseline) | `20 / 20` | `81.74 s` | `28` steps, `0` errors |
| **Benchmark v2** (20 GUI tasks) | **`AgyDive v2.4.6.1`** (previous release) | **`20 / 20`** | **`94.46 s`** | `28` steps, `1` stall, `avgLLM 3229 ms`, `0` errors |
| **Benchmark v2** (20 GUI tasks) | **OpenAI Skydive** | 20 / 20 | **47.42 s** | One reference run |
| **Benchmark v2** (20 GUI tasks) | AgyDive 2.4.7 preview | 20 / 20 | **44.27 s** | Best of three, 15 steps, median 54.03 s |
| **Benchmark v2** (20 GUI tasks) | **AgyDive 2.4.7** | 20 / 20 | **44.92 s** | Best of three, 15 steps, median 52.72 s |

> Times use the page timer from start to completion. The 2.4.7 runs used Gemini Helium Low, 960×540 frames at JPEG quality 52 and session rotation after five frames. The 44.27 s result came from the earlier `gui-v2f` preview. Timing depends on model latency and action selection. [See all measurements](docs/agydive-benchmark-v2.json).

---

## For Engineers & Developers

<details>
<summary><strong>Click to expand Architecture Diagram & Deep Technical Breakdown</strong></summary>

### Architecture

```mermaid
flowchart LR
    U["User (Voice / HUD / Browser / Android)"] --> V["Voice Engine (tinyasr.dll + Silero VAD v5 + TTS)"]
    U --> H["AgyHub (HTTP/WS + CSRF/CSWSH Guards)"]
    U --> P["AgyPhone (Kotlin/Compose APK, 1.95 MB)"]
    V --> D["Single-Process Daemon (project_agy.py)"]
    H --> D
    P -->|"LAN / Cloudflare Tunnel"| H
    D --> N["Nevada / AgyQuickTask"]
    D --> AD["AgyDive (DXGI + SendInput + Warm STA UIA + 60fps Overlay)"]
    D --> SC["AgyScout (Optional, OFF by default, 35 read-only tools)"]
    AG["Antigravity IDE"] <-->|"stdio JSON-RPC (52 tools)"| M["MCP Server (project_agy_mcp.py)"]
    M --> H
    AG -->|"transcripts / tasks"| AC["AgyConsole (Node.js sidecar matrix)"]
```

### Under the Hood

- **Unified Single-Process Daemon (`agy/project_agy.py`):** Acquires Windows named mutex `Local\ProjectAGY_SingleInstance_v1` *before* importing ML/GUI libraries. Per-Monitor V2 DPI aware, UTF-8 safe under `pythonw.exe`, graceful `--wait-pid` restart loop shared by tray & auto-updater.
- **Native Rust Speech Pipeline (`agy/voice/`):**
  - `agy/voice/bin/tinyasr.dll` (`1.13 MB`, zero-dependency Rust `cdylib` compiled unmodified from `dkaraush/tinyasr` with `--release --features c-api`, `TINYASR_VERSION=10`).
  - INT4 Zipformer (`en-ru-uk.tzf`, 31.9 MB) + `tinylid.bin` + separate `models/tinyasr/silero_vad_v5.onnx` (v5/v6, leaving v4 intact for `sherpa_onnx`).
  - Thread-safe `ctypes` wrapper (`tinyasr_stt.py`), fuzzy RU/EN wake-word matcher (`wake.py`) with glued-word splitting, barge-in interruption, and cached Silero v5 / Piper / Edge TTS.
- **AgyDive Computer-Use Engine (`agy/agydive/`):**
  - Persistent ACP `--stdio` client with safety gating and dynamic prompt builder.
  - **Capture:** DXGI Desktop Duplication with fallback, Per-Monitor V2 DPI scaling, adaptive JPEG framing.
  - **Input & UIA:** Win32 `SendInput` + warm persistent PowerShell STA UI Automation worker (reads exact control trees before falling back to vision coordinates).
  - **Overlay (`agydive/overlay/`):** 60 FPS Win32 layered click-through windows (`renderer.py` + `win32_layered.py` + `hud_window.py`) using Pillow + NumPy cached glass backdrops and dynamic hit regions with version badge (`v2.4.7`).
- **Bridge, Security & Self-Updater (`agy/bridge/`, `agy/core/updater.py`):**
  - Starlette/Uvicorn HTTP + WebSockets with per-session Bearer tokens, Origin/CSRF/CSWSH checks, rate limiting, and optional Cloudflare Tunnel.
  - **Self-Updater:** SHA-256 verification, symlink/ADS/reserved-name/path-traversal/zip-bomb rejection, `data/` and `models/` protection, atomic file replace with automatic rollback, `AgyConsole` sidecar sync, `requirements*.txt` SHA-256 diff + optional `pip install`, and graceful detached restart.
  - **AgyScout (`bridge/scout_reader.py`):** 35 strictly read-only inspection tools (SSRF guard, secret redaction, SQLite `?mode=ro`, Registry `KEY_READ`).
- **52-Tool MCP Server (`agy/mcp/project_agy_mcp.py`):** Exposes phone, PC, UI Automation, OCR, diagnostics, checkpoint, shared memory, `tester`, and `check-limit` tools over stdio JSON-RPC.
- **AgyPhone Android (`android/`):** Kotlin + Jetpack Compose + `TYPE_APPLICATION_OVERLAY` + `ForegroundService`, R8-minified APK (~`1.95 MB`), live Antigravity quota display, bilingual RU/EN UI.
- **AgyConsole (`agy-console/`):** Node.js plugin matrix watching Antigravity transcripts & background task logs in real time with typewriter diffs, Swarm board ticker, progress bars, and `v2.4.7` HUD badge.

### Repository Layout

```text
project-agy/
├── install.ps1                    # 1-line PowerShell console installer (v2.4.7.3)
├── Install Project AGY.bat        # 1-click launcher for WPF GUI Setup Wizard
├── installer/ProjectAGY-Setup.ps1 # Native Windows WPF Setup Wizard (EN/RU)
├── agy/                           # Core Python runtime (daemon, bridge, voice, agydive, nevada, mcp)
│   ├── Update Project AGY.bat     # Standalone self-updater launcher
│   ├── project_agy.py             # Single-process entrypoint (--update, --check-update, --edition)
│   ├── core/                      # config, identity, events, tray, updater, models_downloader
│   ├── voice/                     # TinyASR DLL + ctypes wrapper, wake, TTS
│   ├── agydive/                   # ACP agent, DXGI/input engine, 60fps Win32 overlay
│   ├── bridge/                    # HTTP/WS server, AgyHub web UI, AgyScout read-only reader
│   ├── mcp/                       # 52-tool MCP stdio server
│   └── desktop-hub/               # Optional Electron wrapper (dynamic version badge)
├── agy-console/                   # Antigravity sidecar diff/Swarm matrix plugin
├── android/                       # AgyPhone Kotlin/Compose Android app
├── docs/                          # INSTALL.md & bilingual screenshots/GIFs
├── .github/                       # CI workflow, Issue & PR templates
├── CODE_OF_CONDUCT.md
├── CONTRIBUTING.md
├── SECURITY.md
├── THIRD_PARTY_NOTICES.md
└── CHANGELOG.md
```

### Running Tests Locally

```powershell
$env:PYTHONPATH = "agy"
python -m compileall -q agy
python -m unittest voice.test_tinyasr agydive.agent.test_agent agydive.overlay.test_overlay core.test_core bridge.test_bridge bridge.test_scout nevada.test_nevada
```

</details>

---

## Community, Security & Licenses

- **Install Guide:** [`docs/INSTALL.md`](docs/INSTALL.md)
- **Changelog:** [`CHANGELOG.md`](CHANGELOG.md)
- **Contributing:** [`CONTRIBUTING.md`](CONTRIBUTING.md) · **Code of Conduct:** [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)
- **Security Policy:** [`SECURITY.md`](SECURITY.md)
- **Third-Party Notices:** [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) (`TinyASR` Apache-2.0, `Silero VAD` MIT, `sherpa-onnx` Apache-2.0, `Piper` MIT, etc.)
- **License:** [MIT License](LICENSE)

---

**Русская документация:** полная версия README на русском языке находится в [`README.ru.md`](README.ru.md).
