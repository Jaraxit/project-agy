<div align="center">

<img src="docs/assets/icon-default.png" width="92" alt="Project AGY logo" />

# Project AGY / AGYstorm

**Modular Windows AI Ecosystem — Voice & Silent Assistant, Visual Screen Agent, Android Bridge, Live Diff Console, and Optional Read-Only Monitor**

**English | [Русский](README.ru.md)**

[![Version](https://img.shields.io/badge/version-v2.4.7.3-E61C1D?style=for-the-badge)](https://github.com/Jaraxit/project-agy/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-22C55E?style=for-the-badge)](LICENSE)
[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=for-the-badge&logo=windows)](docs/INSTALL.md)
[![Python](https://img.shields.io/badge/Python-3.10%E2%80%933.13-3776AB?style=for-the-badge&logo=python&logoColor=white)](docs/INSTALL.md)
[![TinyASR](https://img.shields.io/badge/STT-TinyASR%2038MB%20Default-7A14FF?style=for-the-badge)](https://github.com/dkaraush/tinyasr)
[![MCP Tools](https://img.shields.io/badge/MCP-52%20Tools-F59E0B?style=for-the-badge)](#modularity)
[![Android APK](https://img.shields.io/badge/AgyPhone-APK%202.4.7-3DDC84?style=for-the-badge&logo=android&logoColor=white)](https://github.com/Jaraxit/project-agy/releases)
[![CI](https://github.com/Jaraxit/project-agy/actions/workflows/ci.yml/badge.svg?style=for-the-badge)](https://github.com/Jaraxit/project-agy/actions/workflows/ci.yml)

[Quick Start](#quick-install) · [For Everyday Users](#for-everyday-users) · [Modularity](#modularity) · [Auto-Update](#auto-update) · [Benchmarks](#benchmarks) · [For Engineers](#for-engineers--developers) · **[Русская версия](README.ru.md)**

</div>

---

> [!IMPORTANT]
> **Privacy & Opt-In (`AgyScout`):** **`AgyScout` is OFF by default** (`agyScout: false`), left **unchecked** in the installer, and can be **completely disabled** at any time. Its optional periodic screen screenshots are **also OFF by default** (`scoutScreenshotsEnabled: false`) and can be toggled independently. Delegation requires approval by default. An optional [idle setting](agy/SCOUT.md) preauthorizes Antigravity for new long tasks after five minutes without input. Keyboard or mouse activity interrupts the run.

---

## For Everyday Users

**Project AGY** turns your Windows PC into a fast, modular AI workstation you can talk to, watch, and control from your desk or your phone:

- **Talk to your PC (`Nevada` / `AgyQuickTask`):** Say a wake word in Russian, English, or Ukrainian — or type quietly in the floating bar — to launch apps, control media, check system status, or delegate tasks. Runs **100% offline** with **TinyASR (~38 MB)** by default.
- **Let AI use your screen (`AgyDive`):** Ask it to click through dialogs, change Windows/app settings, verify UI layouts, or guide you step-by-step with a smooth glowing overlay cursor and ring highlights.
- **Stay reachable on Android (`AgyPhone`):** Get real voice calls, quick notification replies, task updates, and AI quota checks right on your phone while away from your PC.
- **Watch agents code live (`AgyConsole`):** A crisp phosphor terminal matrix inside Antigravity showing diffs, thoughts, commands, background task progress bars, and Swarm boards in real time.
- **Optional read-only watchdog (`AgyScout`, OFF by default):** If you explicitly enable it, it watches logs/errors/GitHub issues in read-only mode and asks before touching anything.

### Real Everyday Use Cases

| Scenario | What Project AGY Does |
| :--- | :--- |
| **"Build this project and call me when it's done"** | Runs the task in background and calls your **AgyPhone** when ready (or queues if offline). |
| **Hands-free PC control while gaming or away** | Offline **TinyASR** wake word responds in ~60 ms with zero GPU load (`58.7 MB` RAM). |
| **Boring multi-step GUI settings / installer clicks** | **AgyDive** reads UI Automation trees first, clicks accurately, and highlights every action visually. |
| **Old or low-RAM laptop (no dedicated GPU)** | Switch to **Project AGYstorm** — CPU-only edition with reduced effects and Piper TTS. |
| **Checking if a UI change actually looks right** | Built-in `tester` mode drives the live app silently and verifies screenshots. |

### How Project AGY Compares to Well-Known Analogs

| Tool | Screen Control | Offline Voice | Mobile Calls / Bridge | Modularity | Cost & Quota Economy |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Project AGY (`v2.4.7`)** | **Yes** (`AgyDive`) | **Yes** (`TinyASR` 38 MB) | **Yes** (`AgyPhone` APK) | **5 modules + 52 MCP** | **Free OSS · ultra-low Gemini quota** |
| **Siri / Alexa / Alice** | No | Cloud-heavy | Limited | Closed | Subscription / ecosystem lock-in |
| **AutoHotkey / Power Automate** | Scripted only | No | No | Scripts | Free / enterprise license |
| **AnyDesk / Remote Desktop** | Manual only | No | Screen stream only | Single tool | Free personal / paid commercial |
| **Whisper Desktop** | No | Yes (heavy GPU/RAM) | No | STT only | Free OSS |

> [!TIP]
> **How did AgyDive perform on Benchmark V2?**
> AgyDive 2.4.7 completed all 20 tasks in each of three runs. Its best time was **44.92 s** and its median was **52.72 s**. The single SkyDive reference run took **47.42 s**. [See the stage timings](docs/agydive-benchmark-v2.json).

---

## Quick Install

No manual AI prompts required. Choose whichever method you prefer:

### Option A — One-Line PowerShell Console Installer

```powershell
irm https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1 | iex
```

Automatically checks/installs Python `3.10–3.13` via `winget`, downloads the latest release, sets up `.venv`, grabs **TinyASR (~38 MB)** + TTS voice, registers the **52-tool MCP server** (backing up existing config), installs `AgyConsole`, keeps **`AgyScout` OFF by default**, and creates Desktop & Start Menu shortcuts.

### Option B — Native Windows GUI Setup Wizard (Zero Python Required)

Download the [Windows ZIP](https://github.com/Jaraxit/project-agy/releases/download/v2.4.7.3/Project-AGY-Windows-2.4.7.3.zip), extract it to a separate folder and double-click **`Install Project AGY.bat`**. The package includes both editions and the signed APK.

**Already on 2.4.7?** Stop AGY, extract the refreshed ZIP separately and run the new installer against your existing folder. Select the same edition. Settings and models are preserved. Automatic updates skip matching versions.

| English Setup Wizard | Русский мастер установки |
| :---: | :---: |
| ![Project AGY GUI Setup Wizard EN](docs/assets/installer-gui-en.png) | ![Project AGY GUI Setup Wizard RU](docs/assets/installer-gui-ru.png) |

See [`docs/INSTALL.md`](docs/INSTALL.md) for all CLI flags (`-Edition agystorm`, `-InstallDir`, `-Modules`, `-NoModels`, `-Silent`, `-Uninstall`).

### Connect Antigravity CLI (`agy.exe`)

AI agent features (`AgyDive`, `AgyScout`, and `AgyHub` / `AgyPhone` chat) connect to **Antigravity CLI** (`agy.exe`). Offline voice wake/commands (`Nevada` + `TinyASR`) work independently, but to enable the full ecosystem:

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

---

## Auto-Update

Project AGY includes a **real, self-contained auto-updater** — no manual re-cloning or asking an agent to patch files:

- **One-Click in AgyHub:** AgyHub checks GitHub releases automatically (throttled every 6 h). When a new version drops, a subtle banner appears — click **Update & Restart**. It safely downloads the release, verifies SHA-256 when provided, preserves `data/` and `models/`, syncs `AgyConsole` UI files, updates `pip` packages if `requirements*.txt` changed, restarts the daemon cleanly, and reloads your browser automatically.
- **Standalone BAT / CLI:** Double-click **`Update Project AGY.bat`** or run:
  ```powershell
  python project_agy.py --check-update
  python project_agy.py --update
  ```

---

## Modularity

Everything in Project AGY is designed to be turned on, turned off, or swapped independently:

| English (`Modules` Tab — 4/5 Default, `AgyScout` OFF) | Русский (вкладка «Модули» — 4/5, `AgyScout` ВЫКЛ) |
| :---: | :---: |
| ![AgyHub Modules EN](docs/assets/agyhub-modules-en.png) | ![AgyHub Modules RU](docs/assets/agyhub-modules-ru.png) |

1. **5 Independent Modules:**
   - `AgyQuickTask / Nevada` — offline wake word, voice & silent quick-command HUD.
   - `AgyDive` — visual desktop agent, 60 FPS overlay, and silent `tester` runner.
   - `AgyPhone` — Android companion APK (`2.4.7`), calls, push replies, quota panel.
   - `AgyConsole` — realtime Antigravity sidecar matrix (diffs, thoughts, Swarm board, background task progress bars).
   - `AgyScout` — **OPTIONAL & OFF by default** (`agyScout: false`, `scoutScreenshotsEnabled: false`). Read-only monitoring with optional delegation.
2. **52 Individually Toggleable MCP Tools** grouped by `PHONE`, `PC`, `CORE`, `POWER`, and `DIAG` — disable any single tool right in AgyHub.
3. **7 Modular System Prompt Sections** for Antigravity — toggle, customize, preview, and sync directly to `GEMINI.md`.
4. **Hot-Swappable AI & Speech Engines:**
   - **STT:** `TinyASR` (`en-ru-uk`, ~38 MB, default) · `GigaAM v3` · `Whisper large-v3 / turbo`
   - **TTS:** `Silero v5` · `Piper` (CPU local) · `Edge TTS` · `SAPI`
   - **LLM:** Gemini ACP (multiple effort levels) · optional local OpenAI-compatible endpoints
5. **2 Editions:** **Project AGY** (`#E61C1D` obsidian/red, GPU/CPU adaptive) and **Project AGYstorm** (`#7A14FF` violet, CPU-only low-RAM profile).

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

### AgyScout (Optional Read-Only Monitor — OFF by Default)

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
