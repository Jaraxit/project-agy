# Project AGY & Project AGYstorm

<p align="center">
  <strong><a href="#english">English</a></strong>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <strong><a href="#russian">Русский</a></strong>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="LICENSE">MIT License</a>
</p>

---

<a name="english"></a>
# English

> **Unofficial open-source project.** Not affiliated with or endorsed by Google or OpenAI.

**Jump to:** [AgyHub](#en-agyhub) · [AgyScout](#en-agyscout) · [Gemini Web](#en-geminiweb) · [AgyPhone](#en-agyphone) · [AgyQuickTask](#en-agyquicktask) · [AgyDive](#en-agydive) · [AgyConsole](#en-agyconsole) · [AGY vs AGYstorm](#en-compare) · [52 MCP Tools](#en-mcp) · [Repository Layout](#en-layout) · [Quick Start](#en-quickstart) · [Licenses](#en-licenses)

**Project AGY** unifies a customizable local voice assistant (default name **`Nevada`**), a silent PC task mode (**`AgyQuickTask`**), a visual computer-use agent (**`AgyDive`**), an optional read-only background monitor (**`AgyScout`**), a bidirectional Android phone bridge (**`AgyPhone 2.4.0`**, `versionCode=27`), the **`AgyHub`** modular web console (`http://127.0.0.1:8765/`), an optional real-time diff and subagent/swarm console (**`AgyConsole`**), an optional **`Gemini Web`** composer integration (MIT, off by default), and a **52-tool MCP server** for **`Antigravity`** inside one Windows codebase.

**Project AGYstorm** is the built-in lightweight **CPU-only low-spec** edition (`--edition agystorm`, target profile: *Intel Core i5-2500K, GTX 560 1 GB, 12 GB DDR3, Windows 10*).

<p align="center">
  <img src="docs/assets/agyhub-en.png" alt="AgyHub English Overview" width="88%" />
</p>

> *All screenshots and animated GIF demos are captured inside isolated sandbox environments with zero real personal data.*

---

> **Project AGY v2.4.1** · Faster, steadier **AgyDive** universal engine (**−19.5% in-game / −23.8% wall time** vs clean `v2.4.0` in back-to-back A/B: `244.22 s` vs `303.52 s` on 30 checks, `3` vs `8` stalls, `60` vs `71` steps), instant `TYPECHK` (`minimal=True`, `41–48 ms`, zero double-typing), UIA DOM fast-bail + request-ID cooldown, `CLICK_TEXT` / `SCROLL_TO` macros (UIA + warm WinRT OCR), `;`-chained DSL support, capped `WATCH`/`DONE` loops (`14.59 s` post-win tail vs `62.75 s`), fast ACP session rotation on timeout, updated `gemini_direct.py` (`thinking_level="low"`), and safe mocked unit tests. *(AgyPhone remains `2.4.0`, `versionCode=27` — unchanged.)* Full details in [CHANGELOG.md](CHANGELOG.md) and [Release Notes](https://github.com/Jaraxit/project-agy/releases/tag/v2.4.1).

<a name="en-geminiweb"></a>
## Gemini Web (Optional · MIT)

<p align="center">
  <img src="docs/assets/gemini-web-composer.png" alt="Gemini Web inside Vanilla Antigravity Composer" width="88%" />
</p>

Enable **AgyHub → Modules → Gemini Web** (off by default) to use the embedded [Antigravity-gemini-but-website](https://github.com/Vumb-VibeCoder/Antigravity-gemini-but-website) integration (MIT License by `Vumb-VibeCoder`) directly inside Antigravity's composer **without forcing any custom theme or wallpaper** (pure **Vanilla Antigravity UI** by default).

- Loads automatically via standard Antigravity launch with `tailscale-bridge` (`127.0.0.1:8788`).
- Safe composer pill placement across English and Russian toolbars (`Turbo` / `Турбо`, outside the white `[data-testid="voice-live-pill"]` capsule when the input is empty).
- English `PreInvocation` history sync hook (`sync_context_hook.mjs`), browser status/error messages (`gemini_browser.mjs`), and `@mention` descriptions (`server.mjs`).
- Setup guide & credits: [agy/integrations/gemini-web/README.md](agy/integrations/gemini-web/README.md) · [THIRD_PARTY_NOTICES.md](agy/integrations/gemini-web/THIRD_PARTY_NOTICES.md).

<a name="en-agyhub"></a>
## AgyHub

<p align="center">
  <img src="docs/assets/agyhub-modules.png" alt="AgyHub Modules and 52 MCP Tools" width="88%" />
</p>

Unified modular web console running locally at **`http://127.0.0.1:8765/`** (formerly `Control Center`).
- **Live Hub Overview:** 4-card KPI strip (`AgyPhone`, `Modules 5/6`, `MCP Tools 52/52`, `Queue · Timers`), active mode cards (`Antigravity`, `AgyQuickTask`, `AgyDive`), chat with clear-history button, live activity feed, toast notifications, and language switcher.
- **Modular Subsystems, System Prompt, and Per-Tool MCP Toggles:** toggle all **6 modules** (**`AgyDive`**, **`AgyPhone`**, **`AgyQuickTask`**, **`AgyConsole`**, **`AgyScout`**, and optional **`Gemini Web`** — off by default), any of the **52 MCP tools** (`PHONE`, `PC`, `CORE`, `POWER`, `EXTENDED`), and **7 modular Antigravity system prompt sections** (per-section editable text, custom rules, live preview, and marker-safe `GEMINI.md` sync). Settings persist in `data/config.json`, apply immediately in the MCP gate, and sync in real time to **`AgyPhone`**.
- **Desktop App, Auto-Updater, and Auto Gaming Mode:** lightweight Electron desktop shell (`desktop-hub/` with Edge/Chrome `--app=` fallback and Desktop shortcut script), GitHub Releases / Git auto-updater (public repos or private Collaborator access via `gh` login or local PAT, preserving `data/` and `models/`), and zero-dependency Win32 **Auto Gaming Mode** (>60% non-AGY CPU load with hysteresis). Hardened with localhost CSRF/CSWSH protection, `CheckpointManager` traversal guards, `sameOrigin` Android Bearer auth, and Python 3.12+ compatibility.
- **Themes and Remote Access:** obsidian-black and red `#E61C1D` (**AGY**) or purple `#7A14FF` (**AGYstorm**), reduced-effects mode, on-demand speech model downloader, and 1-click **Cloudflare Tunnel**.

---

<a name="en-agyscout"></a>
## AgyScout

<p align="center">
  <img src="docs/assets/agyscout-en.png" alt="AgyScout Background Monitor, Approvals, and Activity Log" width="88%" />
</p>

Enable **AgyHub → Modules → AgyScout** to show the optional read-only background monitor and its dedicated chat on both the hub and paired **AgyPhone**. Run AGY on the PC to keep monitoring while the hub window is closed. Select **Long task** or send `/task Watch issue #12 and tell me when it closes`. Use `/tasks` and `/stop ID` from either client. Turning the module off pauses work; clearing chat history cancels it.

- **35 strictly read-only inspection tools (`bridge/scout_reader.py`):** filesystem with secret redaction, archives, diff, logs, Registry `KEY_READ`, processes, services, scheduled tasks, Event Log, GPU/power/audio/USB/network, windows, UI tree, OCR, clipboard, env vars, `git`/`github`/`web` with SSRF protection, SQLite `?mode=ro`, read-only ADB, memory, connectors, and `agy_state`. **Not a CCleaner clone** — ignores routine caches, `Downloads`, and RAM/CPU noise unless critically broken or explicitly asked.
- **Opt-in periodic screenshots:** `scoutScreenshotsEnabled: false` by default, local Windows WinRT OCR, error detection, sensitive-window skip, rolling 8 local JPEGs.
- **Approval-gated delegation & tuning:** every edit or delegation to **Antigravity** requires explicit inline approval (`Approve` / `Decline` or `/approve ID` / `/reject ID`). Replies route back to **AgyScout** first. Tune **Message activity** and **Monitoring power** independently right inside the tab; toggle everything else under **AgyHub → Settings → AgyScout Settings**. The chat opens at the newest bottom messages with a floating jump-to-pending-approval arrow.
- **Independent model routing:** **Settings → Agent models** reads `agy models` and lets you configure QuickTask, Dive, Scout, retry/deep passes, and Antigravity chat/calls independently. Scout starts on `Helium Low` and can request a deeper pass once per hour (`AGYstorm` disables escalation and `XHigh`). [Scope and limits](agy/SCOUT.md)

<a name="en-agyphone"></a>
## AgyPhone

<p align="center">
  <img src="docs/assets/demo-agyphone.gif" alt="AgyPhone Animated Demo" width="88%" />
</p>
<p align="center">
  <img src="docs/assets/icon-default.png" alt="Default Icon" width="60" />
  &nbsp;&nbsp;&nbsp;
  <img src="docs/assets/icon-fancy.png" alt="Fancy Icon" width="60" />
  &nbsp;&nbsp;&nbsp;
  <img src="docs/assets/icon-storm.png" alt="AGYstorm Icon" width="60" />
</p>

Unified Kotlin and Jetpack Compose Android companion (**`AgyPhone 2.4.0`**, `versionCode=27`) shared by both **AGY** and **AGYstorm**.
- **Antigravity Limits card (`GET /api/limits`):** live quota view in **Settings** showing `Gemini 5h`, `Gemini Weekly`, `Claude/GPT 5h`, and `Claude/GPT Weekly` remaining percentages, color-coded progress bars, reset countdowns, active strategy (`quality` / `economy` / `minimal`), and a manual Refresh button.
- **Multi-image attachments & built-in timelapse player:** attach up to **6 photos** per chat message (zero-permission `PickMultipleVisualMedia`, compressed JPEG, served via authenticated `/api/uploads/{filename}` and passed straight to `Antigravity` / `AgyDive` / `Nevada`), plus a cached in-app **10s MP4 timelapse player** with inline seekbar/play-pause controls and `FileProvider` external sharing (no LAN network errors).
- **Modular sync with `AgyHub`:** disabling **`AgyDive`**, **`AgyQuickTask`**, or **`AgyPhone`** in **`AgyHub → Modules`** hides the matching mode buttons and messages in real time and pauses incoming calls when `AgyPhone` is off.
- **1-tap Clear History icon:** top-bar `DeleteSweep` icon clears chat messages and call records on both phone and PC after confirmation.
- **Full-screen incoming AI calls:** native `TYPE_APPLICATION_OVERLAY` full-screen incoming call screen on unlocked Android 14–16 (once **Display over other apps** is unlocked via *App Info → ⋮ → Allow restricted settings*), `CallStyle` heads-up banner without silent suppression, lock-screen wakeup via `fullScreenIntent`, and an automatic urgent chat message on declined or missed calls.
- **4 chat modes, 2 languages, 9 offline voices:** `Antigravity`, `AgyQuickTask`, `AgyDive` and `AgyScout`, English and Russian UI switcher, 9 female and male offline voices, and live custom assistant name sync.
- **1-click in-app APK updater:** checks `GET /api/apk/info`, downloads via `FileProvider`, verifies `SHA-256`, and works over LAN, VPN, or **Cloudflare Tunnel**.
- **Themes and Icons:** `AGY` (`#E61C1D`) or `AGYstorm` (`#7A14FF`) with 3 launcher icons (`Default`, `Fancy`, `AGYstorm`).

<details>
<summary>Static preview</summary>
<p align="center"><img src="docs/assets/demo-agyphone.png" alt="AgyPhone Preview" width="82%" /></p>
</details>

---

<a name="en-agyquicktask"></a>
## AgyQuickTask

<p align="center">
  <img src="docs/assets/demo-agyquicktask.gif" alt="AgyQuickTask Animated Demo" width="88%" />
</p>

Fast local voice assistant and zero-speaker quiet PC task mode (formerly `Nevada Silent`; **`Nevada`** is now only the default customizable wake name).
- **Hot-renameable identity:** change the assistant name on the fly — updates wake-word declension matching, Whisper `hotwords`, tray labels, badges, and resets the ACP session immediately.
- **Fast wake reaction (`~340 ms`):** `wake_end_silence_ms = 340.0` with full `950 ms` pause tolerance once listening.
- **Silent PC pipeline:** executes PowerShell and Win32 actions, media control, window placement, and timers with **0 dB speaker output**, delegating visual steps cleanly to **`AgyDive`** (`PHONE → AGYQUICKTASK → AGYDIVE`).
- **9 offline voices:** `Silero TTS v5` (`baya`, `kseniya`, `xenia`, `aidar`, `eugene`) plus `Piper` (`ru_RU-irina-medium`, `ru_RU-dmitri-medium`, `en_US-amy-medium`, `en_US-ryan-medium`) with automatic English routing and gender-neutral phrasing.

<details>
<summary>Static preview</summary>
<p align="center"><img src="docs/assets/demo-agyquicktask.png" alt="AgyQuickTask Preview" width="82%" /></p>
</details>

---

<a name="en-agydive"></a>
## AgyDive

<p align="center">
  <img src="docs/assets/demo-agydive.gif" alt="AgyDive Animated Demo" width="88%" />
</p>

Visual desktop Computer Use agent inspired by OpenAI Skydive, integrated directly into the same process with a transparent click-through overlay.
- **Hidden when idle:** zero permanent overlay clutter — appears only while executing visual tasks (or silently during Antigravity QA via the **`tester`** MCP tool).
- **Rich visual feedback:** themed cursor (`#E61C1D` red in AGY, `#7A14FF` purple in AGYstorm), click ripples, thought bubbles, compact floating HUD with live actor chain and step latency, plus smooth **10s** baseline H.264 MP4 and GIF session timelapses (up to 120 frames, before-to-after final capture, and smart recall when asked to send the latest timelapse).
- **`WATCH` mode:** stays active across multi-stage tasks, games, and loading screens without exiting prematurely.
- **Fast model routing:** defaults to `gemini-helium-low` (`Low`-only with zero `xhigh` in **AGYstorm**, optional `xhigh` escalation in full **AGY**).

<details>
<summary>Static preview</summary>
<p align="center"><img src="docs/assets/demo-agydive.png" alt="AgyDive Preview" width="82%" /></p>
</details>

---

<a name="en-agyconsole"></a>
## AgyConsole

<p align="center">
  <img src="docs/assets/demo-agyconsole.gif" alt="AgyConsole Animated Demo" width="90%" />
</p>

Optional read-only sidecar terminal UI plugin for **Antigravity** (formerly `Pulse Console`) streaming live code diffs, shell commands, model thoughts, file reads, waits, and multi-agent activity.
- **Color-coded live streams:** filterable by `ALL`, `±DIFF`, `$CMD`, `THK` (violet thoughts), `RD` (cyan file reads), and `WAIT` (electric-blue timers, renders, and downloads staying visible in `ACT` mode).
- **Velocity telemetry:** live `+` and `-` diffs, exit codes, `L/s` and estimated `t/s` throughput, and a real-time sparkline.
- **Up to 12-pane Swarm matrix:** `AUTO`, `ACT`, `SOLO`, `12×`, and `ALL` layouts with a scrolling **SWARM BOARD** `@mention` ticker.
- **Themes and standalone mode:** CRT palettes (`PHOS`, `AMBR`, `CYBR`, `HOST`), optional scanlines and SFX, and built-in **`DEMO`** mode (shown above with zero real logs). Runs in the IDE side pane or on a second monitor via `node standalone.mjs --port 7799`.

<details>
<summary>Static preview</summary>
<p align="center"><img src="docs/assets/demo-agyconsole.png" alt="AgyConsole Preview" width="85%" /></p>
</details>

---

<a name="en-compare"></a>
## AGY vs AGYstorm

Both editions run from the **same unified `agy/` codebase** (`Start Project AGY.vbs` vs `Start Project AGYstorm.vbs --edition agystorm`).

| Feature | Project AGY | Project AGYstorm |
|---|---|---|
| Target hardware | Modern PC with RTX GPU (CUDA) | Weak PC or old GPU (i5-2500K, GTX 560 1 GB, CPU-only) |
| STT engine | `GigaAM v3 int8` wake + `Whisper large-v3` (`cuda`, `float16`) rescue and commands | `GigaAM v3 int8` ONNX only (`0 MB VRAM`, `3` CPU threads) |
| Denoiser and VAD | `Silero VAD` + `GTCRN` denoiser | `Silero VAD` (`0.6 MB`), denoiser off by default |
| Offline TTS | **Silero TTS v5** (`baya`, `kseniya`, `xenia`, `aidar`, `eugene`) + **Piper** (`irina`, `dmitri`, `amy`, `ryan`) | **Piper Irina (`ru_RU-irina-medium`)**, `22 kHz` offline CPU (`~84 ms` warm) |
| Model routing | `gemini-helium-low` with fallback `gemini-helium-xhigh` | **`gemini-helium-low` only** (`xhigh` completely disabled) |
| Overlay and capture | Red `#E61C1D`, `60 FPS`, `800×450` or `1280×720` dense | Purple `#7A14FF`, `20 FPS`, `640×360` turbo or `960px` dense, no blur |
| Shared mobile app | **AgyPhone 2.4.0** (`code 27`, Antigravity Limits, multi-photo, 10s timelapse player, modular sync) | **AgyPhone 2.4.0** (same APK) |

---

<a name="en-mcp"></a>
## All 52 MCP Tools (`agy/mcp/project_agy_mcp.py`)

Every single MCP tool exposed to the agent (toggleable individually inside **`AgyHub → Modules`**):

### Calls, Phone & User Communication (7)
| Tool | Who uses it | Description |
|---|---|---|
| `phone_status` | Antigravity | Check whether `AgyPhone` is online, queued tasks, and active calls. |
| `phone_message` | Antigravity | Send a short status, link, code, or report to `AgyPhone` chat. |
| `phone_ask` | Antigravity | Ask a non-urgent question with notification-shade reply. |
| `phone_call` | Antigravity | Initiate a real full-screen AI voice call (non-blocking `continue_conversation=true`, queues if offline). |
| `phone_schedule_call` | Antigravity | Schedule a phone call after a delay in seconds or minutes. |
| `phone_background_task` | Antigravity | Run a task in the background and call the user when finished. |
| `phone_history` | Antigravity | Read recent chat messages and voice call transcripts. |

### Direct PC Control & UAC Elevation (10)
| Tool | Who uses it | Description |
|---|---|---|
| `pc_play_youtube` | Antigravity, QuickTask | Search and play a video or track on YouTube. |
| `pc_media_control` | Antigravity, QuickTask | System volume, per-app mixer, mute, and media transport keys. |
| `pc_window_control` | Antigravity, QuickTask | List, focus, minimize, maximize, restore, close, move, and resize windows. |
| `pc_screenshot` | Antigravity, AgyDive | Capture a desktop screenshot (PNG plus cursor position). |
| `pc_mouse` | Antigravity, AgyDive | Move, click, double-click, triple-click, drag, and scroll. |
| `pc_keyboard` | Antigravity, AgyDive | Unicode typing (any keyboard layout), hotkeys, and key holds. |
| `pc_clipboard` | Antigravity, QuickTask | Get, set, or clear the Windows clipboard in UTF-8. |
| `pc_app` | Antigravity, QuickTask | Open apps, files, or URLs, list processes, and terminate a PID. |
| `pc_shell` | Antigravity, QuickTask | Run PowerShell in the interactive desktop session. |
| `pc_run_admin` | Antigravity | Run an elevated command through the official Windows UAC prompt (never bypasses UAC). |

### Orchestration, QA & Pacing (7)
| Tool | Who uses it | Description |
|---|---|---|
| `agy_status` | Antigravity | Full health snapshot: identity chain, voice, `AgyDive`, bridge, and timers. |
| `agy_switch_mode` | Antigravity | Switch active mode (`antigravity`, `agyquicktask`, or `agydive`) and silent state. |
| `nevada_command` | Antigravity | Delegate a quick system or voice task to `AgyQuickTask` (supports `silent=true`). |
| `agydive_task` | Antigravity | Delegate visual desktop automation (`auto` or `guide`) to `AgyDive`. |
| `agy_timer` | Antigravity, QuickTask | Set a timer with optional callback phone call on completion. |
| `tester` | Antigravity | Silent `AgyDive` QA mode for testing live GUIs and settings during development (`run`, `start`, `screenshot`, `answer`, `stop`). |
| `check-limit` | Antigravity | Official `agy usage --json` pacing (`quality >=10%`, `economy 5–9.9%`, `minimal <5%`, per-action check at `<=15%`). |

### Power Tools: UIA, OCR, Diagnostics, Memory & Rollback (11)
| Tool | Who uses it | Description |
|---|---|---|
| `ui_tree` | AgyDive, tester, Antigravity | Inspect the exact Windows UI Automation tree (names, types, toggle and value states, center coordinates) with **0 vision tokens**. |
| `ui_action` | AgyDive, tester, Antigravity | Exact UIA `click`, `toggle`, `set_value`, or `focus` by name or `AutomationId` with Win32 click fallback. |
| `screen_wait_change` | AgyDive, QuickTask | Locally block until screen or region pixels change (builds, renders, dialogs, games) with **0 LLM polling tokens**. |
| `pc_ocr` | AgyDive, QuickTask, Antigravity | Built-in Windows WinRT OCR (`ru` and `en-GB`) returning text and line bounding boxes with **0 LLM tokens**. |
| `service_ctl` | Antigravity, QuickTask | Detached launch outside Job Objects (`start_detached`), `stop`, `status`, `wait_health`, and `tail_log`. |
| `system_diag` | Antigravity, QuickTask | One-shot PC diagnostics: CPU%, RAM, GPU and VRAM, free disk space, top RAM processes, and listening TCP ports. |
| `active_context` | Antigravity, QuickTask, AgyDive | Structured context: active window title, PID and rect, clipboard preview, and 5 newest files in `Downloads`. |
| `pc_toast` | Antigravity, QuickTask | Silent native Windows 10 or 11 Toast notification (`0 dB`, no call or speaker interruption). |
| `voice_speak` | Antigravity | Speak a short phrase via the selected offline voice (`Silero v5` or `Piper`) — used sparingly when requested or essential. |
| `shared_memory` | All 3 agents | Persistent UTF-8 JSON memory (`set`, `get`, `search`, `list`, `delete`) shared by `Antigravity`, `AgyQuickTask`, and `AgyDive`. |
| `pc_checkpoint` | AgyDive, QuickTask, Antigravity | Save and restore clipboard text, visible window positions, and config file backups before risky edits. |

### Extended System, Diagnostics & Automation Tools (17)
| Tool | Who uses it | Description |
|---|---|---|
| `push_notify` | Antigravity, AgyScout | Send push notifications across PC toast, AgyHub Web Push, AgyPhone, Telegram, and Discord channels. |
| `check-processes` | Antigravity, QuickTask | Read-only process inspector: filter by name, PID, or TCP port owner, sort by RAM/CPU, detect hung and duplicate processes. |
| `win_events` | Antigravity, QuickTask | Read recent errors and warnings from Windows Event Log (`Application`, `System`, `Setup`). |
| `net_diag` | Antigravity, QuickTask | One-shot network diagnostics: local IPv4, gateways, VPN adapters, DNS, proxies, listening ports, and TCP probe. |
| `log_watch` | Antigravity, QuickTask | Tail a log file or wait locally for a substring/regex match (up to 120 s) without LLM polling. |
| `clipboard_history` | Antigravity, QuickTask | Local clipboard history (up to 20 entries, auto-skips tokens/passwords): `list`, `capture`, `get`, `restore`, `search`, `clear`. |
| `power_ctl` | Antigravity, QuickTask | Windows power plans, battery, monitors/Hz, brightness, and timed `keep_awake` without sleeping during builds/renders. |
| `audio_device_ctl` | Antigravity, QuickTask | List Windows audio devices and switch default output or microphone. |
| `startup_audit` | Antigravity, QuickTask | Audit `Run`, `Startup`, and `LogonTask` items with reversible `StartupApproved` enable/disable. |
| `winget_check` | Antigravity, QuickTask | Read-only list of outdated apps via `winget upgrade`. |
| `gpu_sensors` | Antigravity, QuickTask | GPU temperature, load, VRAM, fan, power draw, and top VRAM processes (`nvidia-smi` / WMI). |
| `window_snap` | Antigravity, QuickTask | Snap and move windows across monitors (`left`, `right`, `top`, `bottom`, `center`, `maximize`). |
| `archive_helper` | Antigravity, QuickTask | ZIP `create`/`extract` (with zip-slip protection) and `list` for ZIP/tar archives. |
| `qr_tool` | Antigravity, QuickTask | Generate QR PNG images (`bridge.qr`) or decode QR codes from Unicode image paths. |
| `diff_preview` | Antigravity, QuickTask | Compare two files (unified diff) or two directories (streaming SHA-256 summary). |
| `usb_devices` | Antigravity, QuickTask | Read-only list of connected USB, Bluetooth, camera, audio, and Android devices. |
| `adb_quick` | Antigravity, QuickTask | Fast Android ADB helper: `devices`, `info`, `screenshot`, `install` (APK), and `logcat` errors. |

---

<a name="en-layout"></a>
## Repository Layout

| Folder | Description |
|---|---|
| `agy/` | **Unified codebase** for both **Project AGY** and **Project AGYstorm** (`--edition agystorm`), `v2.4.1`, including `desktop-hub/` Electron shell, `integrations/gemini-web/`, and `INSTALL_WITH_ANTIGRAVITY.md`. |
| `android/` | Unified **AgyPhone 2.4.0** (`versionCode=27`) Kotlin and Jetpack Compose client. |
| `agy-console/` | Optional **AgyConsole** (formerly `Pulse Console`) sidecar UI plugin. |
| `docs/assets/` | Isolated sandbox screenshots, animated GIF demos, and launcher icon previews. |

> **Note:** ML model weights (`models/`), runtime data (`data/`), signing keys (`*.jks`, `keystore.properties`), prebuilt APKs, and release archives are excluded from Git. Signed `AgyPhone.apk` binaries are attached to [GitHub Releases](../../releases).

---

<a name="en-quickstart"></a>
## Quick Start

1. Windows 10 or 11 (64-bit), Python `3.11–3.15`, Git.
2. Install the official Antigravity CLI (`agy.exe`) and sign in:
   ```powershell
   powershell -ExecutionPolicy Bypass -Command "irm https://antigravity.google/cli/install.ps1 | iex"
   agy login
   ```
3. Install Python dependencies inside `agy/`:
   - Full edition: `pip install -r requirements.txt` (includes `torch`, `omegaconf`, `scipy` for Silero TTS v5)
   - Lite edition: `pip install -r requirements-storm.txt` (CPU-only, no `torch`, no CUDA)
4. Download speech models on demand from **`AgyHub` (`http://127.0.0.1:8765/`) → Settings → Speech Models** (`all_core` or `all_en`, keeping release archives around `13.6 MB`).
5. Launch via `Start Project AGY.vbs` or `Start Project AGYstorm.vbs` (`--edition agystorm`). For remote access outside home Wi-Fi, enable **Cloudflare Tunnel** inside the **Phone** tab.
6. Register `mcp/project_agy_mcp.py` in `%USERPROFILE%\.gemini\config\mcp_config.json` and restart Antigravity so all 52 MCP tools load.
7. *(Optional)* Run **`agy/INSTALL_WITH_ANTIGRAVITY.md`** inside Antigravity for an interactive guided install (asks edition, modules, speech models, autostart, `AgyHub` desktop shortcut, prompt sections, and GitHub updater).
8. *(Optional)* Launch **`AgyHub` Desktop** via `agy/desktop-hub/Launch AgyHub Desktop.bat` (or run `npm.cmd install` in `agy/desktop-hub/` for the full Electron window + tray).
9. *(Optional)* Build `AgyPhone` locally with JDK 17 or 21 and Gradle 9.2+: `cd android && gradle assembleRelease --no-daemon`.

---

<a name="en-licenses"></a>
## Third-Party Licenses & Commercial Use

This repository's own source code (`agy/`, `android/`, `agy-console/`) is licensed under the **[MIT License](LICENSE)**. External models, CLIs, and services carry their own separate licenses and Terms of Service:

| Component | License | Commercial Use Note |
|---|---|---|
| **Project AGY, AGYstorm, AgyPhone, AgyConsole source** | MIT | Permitted (own code). |
| **`GigaAM v3`** (STT) | MIT | Permitted. |
| **`Antigravity-gemini-but-website`** (`agy/integrations/gemini-web/`, optional) | MIT | Permitted with attribution (`Vumb-VibeCoder`, `THIRD_PARTY_NOTICES.md`). Off by default. |
| **`Google Antigravity` (`agy.exe`, ACP, MCP)** | Google Antigravity Terms | Permitted only with the **user's own account** over official interfaces (`agy acp --stdio`, `agy -p`, MCP). Do **not** redistribute `agy.exe`, extract OAuth tokens, proxy quotas, or resell accounts. |
| **`Silero TTS v5_ru`** (`v5_ru.pt`) | **CC BY-NC 4.0** | **Non-commercial only.** Do not bundle in paid or commercial products without a separate license from Silero. |
| **`Piper ru_RU-irina-medium`** | Engine: MIT, Model card: **`Unknown`** (RHVoice-derived) | Ambiguous for commercial use; consider permissive voices (`ru_RU-dmitri-medium` CC0, `ru_RU-natasha-medium` CC BY 4.0) or Windows SAPI. |

---
---

<a name="russian"></a>
# Русский

> **Неофициальный open-source проект.** Не связан с Google или OpenAI и не поддерживается ими.

**Перейти:** [AgyHub](#ru-agyhub) · [AgyScout](#ru-agyscout) · [Gemini Web](#ru-geminiweb) · [AgyPhone](#ru-agyphone) · [AgyQuickTask](#ru-agyquicktask) · [AgyDive](#ru-agydive) · [AgyConsole](#ru-agyconsole) · [AGY и AGYstorm](#ru-compare) · [52 MCP-инструмента](#ru-mcp) · [Структура репозитория](#ru-layout) · [Быстрый старт](#ru-quickstart) · [Лицензии](#ru-licenses)

**Project AGY** объединяет в одной кодовой базе для Windows настраиваемого локального голосового ассистента (имя по умолчанию **`Nevada`**), тихий режим задач на ПК (**`AgyQuickTask`**), визуального агента управления экраном (**`AgyDive`**), опционального фонового read-only наблюдателя (**`AgyScout`**), двусторонний Android-мост (**`AgyPhone 2.4.0`**, `versionCode=27`), модульную веб-панель **`AgyHub`** (`http://127.0.0.1:8765/`), опциональную консоль диффов, субагентов и роя (**`AgyConsole`**), опциональную интеграцию **`Gemini Web`** (MIT, по умолчанию выключена) и **MCP-сервер на 52 инструмента** для **`Antigravity`**.

**Project AGYstorm** — встроенная облегчённая **CPU-версия для слабых ПК** (`--edition agystorm`, целевой профиль: *Intel Core i5-2500K, GTX 560 1 ГБ, 12 ГБ DDR3, Windows 10*).

<p align="center">
  <img src="docs/assets/agyhub-ru.png" alt="AgyHub на русском" width="88%" />
</p>

> *Все скриншоты и GIF-демонстрации сняты в изолированных песочных окружениях без реальных пользовательских данных.*

---

> **Project AGY v2.4.1** · Ускоренный и стабильный универсальный движок **AgyDive** (**−19.5% игрового / −23.8% общего времени** против чистой `v2.4.0` в прямом A/B: `244.22 s` против `303.52 s` на 30 проверках, `3` вместо `8` зависаний, `60` вместо `71` шага), мгновенная проверка печати `TYPECHK` (`minimal=True`, `41–48 ms`, ноль двойного ввода), защита UIA от подвисаний на тяжёлых сайтах, макросы `CLICK_TEXT` / `SCROLL_TO` (UIA + кэшированный WinRT OCR), `;`-цепочки в DSL, жёсткие лимиты `WATCH`/`DONE` (хвост после победы `14.59 s` вместо `62.75 s`), быстрый `rotate_session()` при таймауте ACP, исправленный `gemini_direct.py` (`thinking_level="low"`) и безопасные юнит-тесты без запуска Настроек Windows. *(AgyPhone остался `2.4.0`, `versionCode=27` — APK не менялся.)* Подробности в [CHANGELOG.md](CHANGELOG.md) и [описании релиза](https://github.com/Jaraxit/project-agy/releases/tag/v2.4.1).

<a name="ru-geminiweb"></a>
## Gemini Web (Опционально · MIT)

<p align="center">
  <img src="docs/assets/gemini-web-composer.png" alt="Gemini Web в чистом ванильном поле ввода Antigravity" width="88%" />
</p>

Включите **AgyHub → Модули → Gemini Web** (по умолчанию выключен), чтобы использовать встроенную интеграцию [Antigravity-gemini-but-website](https://github.com/Vumb-VibeCoder/Antigravity-gemini-but-website) (лицензия MIT, автор `Vumb-VibeCoder`) прямо в поле ввода Antigravity **без принудительных тем и обоев** (по умолчанию чистый **Vanilla Antigravity UI**).

- Подгружается при обычном запуске Antigravity вместе с `tailscale-bridge` (`127.0.0.1:8788`).
- Корректное размещение кнопки в английском и русском интерфейсе (`Turbo` / `Турбо`, снаружи белой капсулы `[data-testid="voice-live-pill"]` при пустом поле ввода).
- Английские сообщения в хуке синхронизации истории `PreInvocation` (`sync_context_hook.mjs`), ошибках браузера (`gemini_browser.mjs`) и описаниях `@mention` (`server.mjs`).
- Подробности и настройка: [agy/integrations/gemini-web/README.md](agy/integrations/gemini-web/README.md) · [THIRD_PARTY_NOTICES.md](agy/integrations/gemini-web/THIRD_PARTY_NOTICES.md).

<a name="ru-agyhub"></a>
## AgyHub

<p align="center">
  <img src="docs/assets/agyhub-modules.png" alt="Вкладка Модули и 52 MCP-инструмента в AgyHub" width="88%" />
</p>

Единая модульная веб-панель управления на **`http://127.0.0.1:8765/`** (бывший `Control Center`).
- **Живой обзор:** 4 KPI-карточки (`AgyPhone`, `Модули 5/6`, `MCP-инструменты 52/52`, `Очередь · Таймеры`), карточки активных режимов (`Antigravity`, `AgyQuickTask`, `AgyDive`), чат с кнопкой очистки истории, лента активности, toast-уведомления и переключатель языка.
- **Модульность, системный промпт и MCP-фильтры:** выключай любой из **6 модулей** (**`AgyDive`**, **`AgyPhone`**, **`AgyQuickTask`**, **`AgyConsole`**, **`AgyScout`** и опциональный **`Gemini Web`** — выключен по умолчанию), любой из **52 MCP-инструментов** (`PHONE`, `PC`, `CORE`, `POWER`, `EXTENDED`) и **7 разделов системного промпта Antigravity** (редактируемый текст каждой части, свои правила, предпросмотр и безопасная синхронизация с `GEMINI.md`). Настройки сохраняются в `data/config.json`, сразу применяются MCP-фильтром и синхронизируются с **`AgyPhone`**.
- **Настольный `AgyHub`, авто-обновление и авто-игровой режим:** лёгкая Electron-обёртка (`desktop-hub/` с автоматическим откатом на Edge/Chrome `--app=` и скриптом ярлыка), авто-обновление из GitHub Releases / Git (public или приватный доступ Collaborator через `gh` / локальный PAT с защитой `data/` и `models/`), отключение комментатора по **`1× Wake Word`** и авто-переход в игровой режим при внешней нагрузке CPU **>60%** (без учёта самой AGY).
- **Темы и внешний доступ:** чёрно-красная `#E61C1D` (**AGY**) или фиолетовая `#7A14FF` (**AGYstorm**), облегчённая графика, докачка моделей речи по требованию и **Cloudflare Tunnel** в один клик.

---

<a name="ru-agyscout"></a>
## AgyScout

<p align="center">
  <img src="docs/assets/agyscout-ru.png" alt="AgyScout: чат, одобрение делегаций, настройки и лог действий" width="88%" />
</p>

Включите **AgyHub → Модули → AgyScout**, чтобы открыть опциональный фоновый read-only наблюдатель и его отдельный чат на ПК и в привязанном **AgyPhone**. Пока AGY запущен на ПК, окно AgyHub можно закрыть. Выберите «Долгая задача» или напишите `/task Следи за issue #12 и сообщи, когда её закроют`. Команды `/tasks` и `/stop ID` работают на обоих устройствах. Выключение модуля ставит работу на паузу, очистка истории отменяет задания.

- **35 строго read-only инструментов (`bridge/scout_reader.py`):** файлы с маскированием секретов, архивы, diff, логи, реестр `KEY_READ`, процессы, службы, задачи, Event Log, GPU/питание/звук/USB/сеть, окна, UI tree, OCR, буфер, env vars, `git`/`github`/`web` с SSRF-защитой, SQLite `?mode=ro`, read-only ADB, память, коннекторы, `agy_state`. **Не CCleaner** — игнорирует фоновый мусор, кэши, `Downloads` и RAM/CPU, если нет критической аварии и вы сами не спрашивали.
- **Опциональные скриншоты:** `scoutScreenshotsEnabled: false` по умолчанию, локальный Windows WinRT OCR, поиск ошибок, пропуск приватных окон, до 8 локальных кадров.
- **Подтверждение правок и гибкая настройка:** любые правки или передача задачи в **Antigravity** выполняются **только после явного разрешения пользователя** («Разрешить» / «Отклонить» или `/approve ID` / `/reject ID`), а ответы сначала возвращаются в **AgyScout**. Прямо во вкладке настраиваются **Активность сообщений** и **Мощность мониторинга**, остальные переключатели — в **AgyHub → Настройки → Настройки AgyScout**. Чат открывается на последних сообщениях со стрелочкой перехода к ближайшему запросу разрешения.
- **Независимый выбор моделей:** в **Настройках → Модели агентов** загружается `agy models` и настраиваются модели/effort отдельно для QuickTask, Dive, Scout, углублённых проходов, чата и звонков Antigravity. Scout начинает с `Helium Low` и может запросить углублённый проход раз в час (`AGYstorm` отключает эскалацию и `XHigh`). [Возможности и ограничения](agy/SCOUT.md)

<a name="ru-agyphone"></a>
## AgyPhone

<p align="center">
  <img src="docs/assets/demo-agyphone.gif" alt="Анимированная демонстрация AgyPhone" width="88%" />
</p>
<p align="center">
  <img src="docs/assets/icon-default.png" alt="Обычная иконка" width="60" />
  &nbsp;&nbsp;&nbsp;
  <img src="docs/assets/icon-fancy.png" alt="Иконка Fancy" width="60" />
  &nbsp;&nbsp;&nbsp;
  <img src="docs/assets/icon-storm.png" alt="Иконка AGYstorm" width="60" />
</p>

Единый Android-клиент на Kotlin и Jetpack Compose (**`AgyPhone 2.4.0`**, `versionCode=27`) для **AGY** и **AGYstorm**.
- **Карточка «Лимиты Antigravity» (`GET /api/limits`):** отображает в **Настройках** остаток квот `Gemini 5h`, `Gemini Weekly`, `Claude/GPT 5h` и `Claude/GPT Weekly` с цветными полосками прогресса, временем сброса, текущим режимом (`quality` / `economy` / `minimal`) и кнопкой «Обновить».
- **Несколько фото и встроенный плеер таймлапсов:** прикрепление до **6 фото** к одному сообщению (`PickMultipleVisualMedia` без лишних разрешений, сжатый JPEG, защищённый `/api/uploads/{filename}`, передача всех путей в `Antigravity` / `AgyDive` / `Nevada`), а также встроенный плеер **10-секундных** MP4-таймлапсов с локальным кэшем, ползунком перемотки внутри окна и открытием во внешнем плеере через `FileProvider` (без ошибки «Нет подключения к интернету»).
- **Синхронизация модулей с `AgyHub`:** выключение **`AgyDive`**, **`AgyQuickTask`** или **`AgyPhone`** во вкладке **`AgyHub → Модули`** мгновенно скрывает нужные кнопки и сообщения на телефоне, а при выключении `AgyPhone` ставит входящие звонки на паузу.
- **Кнопка очистки истории:** иконка корзины в верхней панели очищает все чаты и записи звонков на телефоне и ПК с подтверждением.
- **Полноэкранные входящие ИИ-звонки:** нативный полноэкранный оверлей `TYPE_APPLICATION_OVERLAY` поверх разблокированного Android 14–16 (после включения «Поверх других приложений» через *О приложении → ⋮ → Разрешить ограниченные настройки*), уведомление `CallStyle` с heads-up баннером, пробуждение заблокированного экрана через `fullScreenIntent` и обязательное срочное сообщение в чат при сбросе или пропуске вызова.
- **4 режима чата, 2 языка и 9 оффлайн-голосов:** `Antigravity`, `AgyQuickTask`, `AgyDive` и `AgyScout`, русский и английский интерфейс, 9 женских и мужских оффлайн-голосов и синхронизация пользовательского имени ассистента.
- **Обновление APK прямо из приложения:** проверка `GET /api/apk/info`, загрузка через `FileProvider`, проверка `SHA-256` и работа через локальную сеть, VPN или **Cloudflare Tunnel**.
- **Темы и иконки:** `AGY` (`#E61C1D`) или `AGYstorm` (`#7A14FF`) и 3 иконки приложения (`Default`, `Fancy`, `AGYstorm`).

<details>
<summary>Статичный скриншот</summary>
<p align="center"><img src="docs/assets/demo-agyphone.png" alt="Скриншот AgyPhone" width="82%" /></p>
</details>

---

<a name="ru-agyquicktask"></a>
## AgyQuickTask

<p align="center">
  <img src="docs/assets/demo-agyquicktask.gif" alt="Анимированная демонстрация AgyQuickTask" width="88%" />
</p>

Быстрый локальный голосовой ассистент и тихий режим задач на ПК без звука на колонках (бывший `Nevada Silent`; **`Nevada`** — теперь только настраиваемое имя по умолчанию).
- **Смена имени на лету:** при изменении имени автоматически обновляются падежи для распознавания wake word, `hotwords` Whisper, меню трея, бейджи и сбрасывается ACP-сессия.
- **Быстрый отклик (`~340 мс`):** параметр `wake_end_silence_ms = 340.0` при полном окне паузы `950 мс` для самих команд.
- **Тихий конвейер:** выполняет PowerShell- и Win32-команды, управление медиа, окнами и таймерами с **нулевой громкостью колонок**, а визуальные шаги передаёт в **`AgyDive`** (`PHONE → AGYQUICKTASK → AGYDIVE`).
- **9 оффлайн-голосов:** `Silero TTS v5` (`baya`, `kseniya`, `xenia`, `aidar`, `eugene`) и `Piper` (`ru_RU-irina-medium`, `ru_RU-dmitri-medium`, `en_US-amy-medium`, `en_US-ryan-medium`) с автоматической маршрутизацией английского текста и гендерно-нейтральными фразами.

<details>
<summary>Статичный скриншот</summary>
<p align="center"><img src="docs/assets/demo-agyquicktask.png" alt="Скриншот AgyQuickTask" width="82%" /></p>
</details>

---

<a name="ru-agydive"></a>
## AgyDive

<p align="center">
  <img src="docs/assets/demo-agydive.gif" alt="Анимированная демонстрация AgyDive" width="88%" />
</p>

Визуальный агент Computer Use (аналог OpenAI Skydive), встроенный в тот же процесс с прозрачным оверлеем, не перехватывающим клики.
- **Скрыт в простое:** не захламляет экран постоянно — появляется только во время визуальной задачи или тихого тестирования интерфейса через MCP-инструмент **`tester`**.
- **Наглядная обратная связь:** тематический курсор (`#E61C1D` красный в AGY, `#7A14FF` фиолетовый в AGYstorm), подсветка кликов, мысли, компактный HUD с цепочкой агентов и временем шага, плюс плавные **10-секундные** H.264 baseline MP4- и GIF-таймлапсы (до 120 кадров, досъёмка финального кадра «после» и мгновенный возврат последнего видео по запросу).
- **Режим `WATCH`:** не отключается раньше времени при многоэтапных задачах, загрузках и игровых квестах.
- **Быстрая маршрутизация моделей:** по умолчанию `gemini-helium-low` (строго `Low` без `xhigh` в **AGYstorm** и эскалация на `xhigh` при необходимости в полной версии **AGY**).

<details>
<summary>Статичный скриншот</summary>
<p align="center"><img src="docs/assets/demo-agydive.png" alt="Скриншот AgyDive" width="82%" /></p>
</details>

---

<a name="ru-agyconsole"></a>
## AgyConsole

<p align="center">
  <img src="docs/assets/demo-agyconsole.gif" alt="Анимированная демонстрация AgyConsole" width="90%" />
</p>

Опциональный read-only плагин-терминал (Sidecar) для **Antigravity** (бывший `Pulse Console`), показывающий в реальном времени диффы кода, команды, мысли модели, чтение файлов, ожидания и работу роя.
- **Цветовые потоки и фильтры:** `ALL`, `±DIFF`, `$CMD`, `THK` (фиолетовые мысли), `RD` (голубое чтение файлов) и `WAIT` (синие таймеры, рендеры и загрузки, остающиеся видимыми в режиме `ACT`).
- **Телеметрия скорости:** построчные `+` и `-` диффы, коды возврата, `L/s`, оценка `t/s` и живой спарклайн скорости.
- **Матрица роя до 12 консолей:** раскладки `AUTO`, `ACT`, `SOLO`, `12×` и `ALL` с бегущей строкой **SWARM BOARD** (`@mention`).
- **Темы и автономный режим:** CRT-палитры (`PHOS`, `AMBR`, `CYBR`, `HOST`), опциональные scanlines и SFX, встроенный режим **`DEMO`** (на GIF выше, без реальных логов). Работает в боковой панели IDE или на втором мониторе через `node standalone.mjs --port 7799`.

<details>
<summary>Статичный скриншот</summary>
<p align="center"><img src="docs/assets/demo-agyconsole.png" alt="Скриншот AgyConsole" width="85%" /></p>
</details>

---

<a name="ru-compare"></a>
## AGY и AGYstorm

Обе версии работают из **единой кодовой базы `agy/`** (`Start Project AGY.vbs` против `Start Project AGYstorm.vbs --edition agystorm`).

| Характеристика | Project AGY | Project AGYstorm |
|---|---|---|
| Целевое железо | Современный ПК с RTX GPU (CUDA) | Слабый ПК или старая видеокарта (i5-2500K, GTX 560 1 ГБ, CPU) |
| Движок STT | `GigaAM v3 int8` (wake) + `Whisper large-v3` (`cuda`, `float16`) для команд и спасения | Только `GigaAM v3 int8` ONNX (`0 МБ VRAM`, `3` потока CPU) |
| Шумоподавление и VAD | `Silero VAD` + шумоподавитель `GTCRN` | `Silero VAD` (`0.6 МБ`), шумоподавление выключено |
| Оффлайн-TTS | **Silero TTS v5** (`baya`, `kseniya`, `xenia`, `aidar`, `eugene`) + **Piper** (`irina`, `dmitri`, `amy`, `ryan`) | **Piper Irina (`ru_RU-irina-medium`)**, `22 кГц` CPU (`~84 мс` прогретой) |
| Маршрутизация моделей | `gemini-helium-low` с резервом `gemini-helium-xhigh` | **Только `gemini-helium-low`** (`xhigh` полностью отключён) |
| Оверлей и захват | Красный `#E61C1D`, `60 FPS`, `800×450` или `1280×720` | Фиолетовый `#7A14FF`, `20 FPS`, `640×360` или `960px`, без размытия |
| Общее приложение | **AgyPhone 2.4.0** (`code 27`, лимиты Antigravity, до 6 фото, плеер 10с таймлапсов, модули) | **AgyPhone 2.4.0** (тот же самый APK) |

---

<a name="ru-mcp"></a>
## Все 52 MCP-инструмента (`agy/mcp/project_agy_mcp.py`)

Каждый инструмент доступен агенту и отключается по отдельности во вкладке **`AgyHub → Модули`**:

### Звонки, телефон и связь с пользователем (7)
| Инструмент | Кто использует | Описание |
|---|---|---|
| `phone_status` | Antigravity | Проверка подключения `AgyPhone`, очереди задач и активного звонка. |
| `phone_message` | Antigravity | Отправка короткого статуса, ссылки, кода или отчёта в чат телефона. |
| `phone_ask` | Antigravity | Несрочный вопрос с быстрым ответом прямо из шторки уведомлений. |
| `phone_call` | Antigravity | Реальный полноэкранный ИИ-звонок (`continue_conversation=true`, ставится в очередь если оффлайн). |
| `phone_schedule_call` | Antigravity | Планирование звонка через заданное количество секунд или минут. |
| `phone_background_task` | Antigravity | Запуск задачи в фоне с автоматическим звонком по завершении. |
| `phone_history` | Antigravity | Чтение истории переписки и расшифровок голосовых звонков. |

### Прямое управление ПК и UAC (10)
| Инструмент | Кто использует | Описание |
|---|---|---|
| `pc_play_youtube` | Antigravity, QuickTask | Поиск и запуск видео или трека на YouTube. |
| `pc_media_control` | Antigravity, QuickTask | Системная громкость, микшер по приложениям, беззвучный режим и медиа-клавиши. |
| `pc_window_control` | Antigravity, QuickTask | Список окон, фокус, сворачивание, разворачивание, восстановление, закрытие и перемещение. |
| `pc_screenshot` | Antigravity, AgyDive | Реальный снимок экрана Windows (PNG и координаты курсора). |
| `pc_mouse` | Antigravity, AgyDive | Перемещение, клики, двойные и тройные клики, перетаскивание и прокрутка. |
| `pc_keyboard` | Antigravity, AgyDive | Юникод-ввод в любой раскладке, горячие клавиши и удержание кнопок. |
| `pc_clipboard` | Antigravity, QuickTask | Чтение, запись и очистка буфера обмена Windows в UTF-8. |
| `pc_app` | Antigravity, QuickTask | Запуск программ, файлов и ссылок, список процессов и завершение по PID. |
| `pc_shell` | Antigravity, QuickTask | Выполнение команд PowerShell в сессии рабочего стола. |
| `pc_run_admin` | Antigravity | Выполнение команды от имени администратора через штатный запрос Windows UAC (без обхода UAC). |

### Оркестрация, тестирование и контроль лимитов (7)
| Инструмент | Кто использует | Описание |
|---|---|---|
| `agy_status` | Antigravity | Полная сводка состояния: цепочка ролей, голос, `AgyDive`, сервер и таймеры. |
| `agy_switch_mode` | Antigravity | Переключение режима (`antigravity`, `agyquicktask`, `agydive`) и тихого статуса. |
| `nevada_command` | Antigravity | Делегирование быстрой системной или голосовой задачи в `AgyQuickTask` (поддерживает `silent=true`). |
| `agydive_task` | Antigravity | Делегирование визуальной автоматизации экрана (`auto` или `guide`) в `AgyDive`. |
| `agy_timer` | Antigravity, QuickTask | Таймер с уведомлением или звонком по окончании. |
| `tester` | Antigravity | Тихий режим `AgyDive` для проверки живого интерфейса и настроек во время разработки (`run`, `start`, `screenshot`, `answer`, `stop`). |
| `check-limit` | Antigravity | Официальная проверка `agy usage --json` (`quality >=10%`, `economy 5–9.9%`, `minimal <5%`, контроль после каждого действия при `<=15%`). |

### Расширенные инструменты: UIA, OCR, диагностика, память и откат (11)
| Инструмент | Кто использует | Описание |
|---|---|---|
| `ui_tree` | AgyDive, tester, Antigravity | Точное дерево элементов Windows UI Automation (названия, типы, состояния, координаты центров) без затрат vision-токенов. |
| `ui_action` | AgyDive, tester, Antigravity | Точные действия UIA (`click`, `toggle`, `set_value`, `focus`) по имени или `AutomationId` с резервом на клик Win32. |
| `screen_wait_change` | AgyDive, QuickTask | Локальное ожидание изменения пикселей экрана или области (сборки, рендеры, диалоги, игры) без опроса модели. |
| `pc_ocr` | AgyDive, QuickTask, Antigravity | Встроенный Windows WinRT OCR (`ru` и `en-GB`), возвращающий текст и рамки строк локально без нейросети. |
| `service_ctl` | Antigravity, QuickTask | Отвязанный запуск фоновых серверов (`start_detached`), `stop`, `status`, `wait_health` и `tail_log`. |
| `system_diag` | Antigravity, QuickTask | Быстрая сводка ПК: CPU%, RAM, GPU и VRAM, свободное место, топ процессов и открытые TCP-порты. |
| `active_context` | Antigravity, QuickTask, AgyDive | Структурированный контекст: активное окно, PID и позиция, превью буфера обмена и 5 последних файлов из `Downloads`. |
| `pc_toast` | Antigravity, QuickTask | Тихое системное Toast-уведомление Windows 10 и 11 (`0 дБ`, без звонка и озвучки). |
| `voice_speak` | Antigravity | Короткая озвучка выбранным оффлайн-голосом (`Silero v5` или `Piper`) — используется только когда это действительно нужно. |
| `shared_memory` | Все 3 агента | Общая постоянная память в UTF-8 JSON (`set`, `get`, `search`, `list`, `delete`) для `Antigravity`, `AgyQuickTask` и `AgyDive`. |
| `pc_checkpoint` | AgyDive, QuickTask, Antigravity | Точка отката текста буфера обмена, расположения окон и резервных копий конфигов перед рискованными правками. |

### Расширенные системные инструменты, диагностика и автоматизация (17)
| Инструмент | Кто использует | Описание |
|---|---|---|
| `push_notify` | Antigravity, AgyScout | Push-уведомления в PC toast, AgyHub Web Push, AgyPhone, Telegram и Discord. |
| `check-processes` | Antigravity, QuickTask | Read-only инспектор процессов: фильтр по имени, PID или владельцу TCP-порта, сортировка RAM/CPU, поиск зависших и дублей. |
| `win_events` | Antigravity, QuickTask | Свежие ошибки и предупреждения из Журнала событий Windows (`Application`, `System`, `Setup`). |
| `net_diag` | Antigravity, QuickTask | Диагностика сети: IPv4, шлюзы, VPN-адаптеры, DNS, прокси, порты и TCP-проверка. |
| `log_watch` | Antigravity, QuickTask | Хвост или локальное ожидание строки/regex в логе (до 120 с) без опроса со стороны модели. |
| `clipboard_history` | Antigravity, QuickTask | Локальная история буфера (до 20 записей, пропускает токены/пароли): `list`, `capture`, `get`, `restore`, `search`, `clear`. |
| `power_ctl` | Antigravity, QuickTask | Планы питания Windows, батарея, мониторы/Hz, яркость и `keep_awake` на время сборок/рендеров. |
| `audio_device_ctl` | Antigravity, QuickTask | Список устройств звука Windows и смена устройства вывода/микрофона по умолчанию. |
| `startup_audit` | Antigravity, QuickTask | Аудит автозагрузки (`Run`, `Startup`, `LogonTask`) и обратимое вкл/выкл через `StartupApproved`. |
| `winget_check` | Antigravity, QuickTask | Read-only список устаревших программ через `winget upgrade`. |
| `gpu_sensors` | Antigravity, QuickTask | Температура, загрузка, VRAM, кулер, питание GPU и топ VRAM-процессов (`nvidia-smi` / WMI). |
| `window_snap` | Antigravity, QuickTask | Раскладка и перенос окон между мониторами (`left`, `right`, `top`, `bottom`, `center`, `maximize`). |
| `archive_helper` | Antigravity, QuickTask | ZIP `create`/`extract` (с защитой от zip-slip) и `list` для архивов ZIP/tar. |
| `qr_tool` | Antigravity, QuickTask | Генерация QR в PNG (`bridge.qr`) и чтение QR с картинок (поддержка кириллических путей). |
| `diff_preview` | Antigravity, QuickTask | Сравнение двух файлов (unified diff) или двух папок (потоковая SHA-256 сводка). |
| `usb_devices` | Antigravity, QuickTask | Read-only список подключённых USB, Bluetooth, камер, аудио и Android-устройств. |
| `adb_quick` | Antigravity, QuickTask | Быстрый Android ADB-помощник: `devices`, `info`, `screenshot`, `install` (APK), `logcat`. |

---

<a name="ru-layout"></a>
## Структура репозитория

| Папка | Описание |
|---|---|
| `agy/` | **Единая кодовая база** для **Project AGY** и **Project AGYstorm** (`--edition agystorm`), `v2.4.1`, включая `desktop-hub/`, `integrations/gemini-web/` и `INSTALL_WITH_ANTIGRAVITY.md`. |
| `android/` | Единый клиент **AgyPhone 2.4.0** (`versionCode=27`) на Kotlin и Jetpack Compose. |
| `agy-console/` | Опциональный sidecar-плагин **AgyConsole** (бывший `Pulse Console`). |
| `docs/assets/` | Изолированные скриншоты, анимированные GIF-демонстрации и превью иконок. |

> **Примечание:** веса моделей (`models/`), рабочие данные (`data/`), ключи подписи (`*.jks`, `keystore.properties`), готовые APK и архивы релизов исключены из Git. Подписанные бинарники `AgyPhone.apk` прикреплены в [GitHub Releases](../../releases).

---

<a name="ru-quickstart"></a>
## Быстрый старт

1. Windows 10 или 11 (64-bit), Python `3.11–3.15`, Git.
2. Установи официальный CLI Antigravity (`agy.exe`) и выполни вход:
   ```powershell
   powershell -ExecutionPolicy Bypass -Command "irm https://antigravity.google/cli/install.ps1 | iex"
   agy login
   ```
3. Установи зависимости Python внутри папки `agy/`:
   - Полная версия: `pip install -r requirements.txt` (включает `torch`, `omegaconf`, `scipy` для Silero TTS v5)
   - Облегчённая версия: `pip install -r requirements-storm.txt` (только CPU, без `torch` и CUDA)
4. Докачай нужные модели речи прямо в **`AgyHub` (`http://127.0.0.1:8765/`) → Настройки → Модели речи** (`all_core` или `all_en`, благодаря чему архивы весят около `13.6 МБ`).
5. Запусти `Start Project AGY.vbs` или `Start Project AGYstorm.vbs` (`--edition agystorm`). Для доступа вне домашнего Wi-Fi включи **Cloudflare Tunnel** во вкладке **Телефон**.
6. Подключи `mcp/project_agy_mcp.py` в `%USERPROFILE%\.gemini\config\mcp_config.json` и перезапусти Antigravity, чтобы загрузились все 52 MCP-инструмента.
7. *(Необязательно)* Запусти **`agy/INSTALL_WITH_ANTIGRAVITY.md`** внутри Antigravity для интерактивной пошаговой установки.
8. *(Необязательно)* Запусти настольный **`AgyHub` Desktop** через `agy/desktop-hub/Launch AgyHub Desktop.bat`.
9. *(Необязательно)* Собери `AgyPhone` локально с JDK 17 или 21 и Gradle 9.2+: `cd android && gradle assembleRelease --no-daemon`.

---

<a name="ru-licenses"></a>
## Лицензии и коммерческое использование

Собственный исходный код репозитория (`agy/`, `android/`, `agy-console/`) распространяется по **[MIT License](LICENSE)**. Внешние модели, CLI и сервисы имеют собственные лицензии и условия использования:

| Компонент | Лицензия | Коммерческое использование |
|---|---|---|
| **Исходный код Project AGY, AGYstorm, AgyPhone, AgyConsole** | MIT | Разрешено (собственный код). |
| **`GigaAM v3`** (STT) | MIT | Разрешено. |
| **`Antigravity-gemini-but-website`** (`agy/integrations/gemini-web/`, опционально) | MIT | Разрешено с указанием авторства (`Vumb-VibeCoder`, `THIRD_PARTY_NOTICES.md`). По умолчанию выключен. |
| **`Google Antigravity` (`agy.exe`, ACP, MCP)** | Условия Google Antigravity | Только через **собственный аккаунт пользователя** и официальные интерфейсы (`agy acp --stdio`, `agy -p`, MCP). Нельзя перераспределять `agy.exe`, извлекать OAuth-токены, проксировать квоты или перепродавать аккаунты. |
| **`Silero TTS v5_ru`** (`v5_ru.pt`) | **CC BY-NC 4.0** | **Только некоммерческое.** Нельзя встраивать в платные продукты без отдельной лицензии Silero. |
| **`Piper ru_RU-irina-medium`** | Движок: MIT, карточка модели: **`Unknown`** (производная RHVoice) | Неоднозначный статус для коммерции; лучше выбрать свободные голоса (`ru_RU-dmitri-medium` CC0, `ru_RU-natasha-medium` CC BY 4.0) или Windows SAPI. |
