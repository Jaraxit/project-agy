# Changelog

All notable changes to **Project AGY**, **Project AGYstorm**, and **AgyPhone**.

## [2.1.1] - 2026-12-26

### Added
- **Project AGYstorm** (`agystorm/`) — lightweight CPU-only edition tuned for low-spec PCs (e.g., Intel Core i5-2500K, GTX 560 1 GB, 12 GB DDR3):
  - `GigaAM v3 int8` ONNX STT (`0 MB VRAM`, `3` CPU threads, denoiser disabled by default).
  - Offline female **`Piper Irina`** (`ru_RU-irina-medium`, `~84 ms` warm on CPU).
  - **`gemini-helium-low` only** — all `xhigh` escalation paths completely stripped.
  - Reduced-effects UI (no blur/animations), `20 FPS` overlay, `640×360` turbo / `960px` dense frames, `#7A14FF` purple accent.
- **Unified `AgyPhone 2.1.1` (`versionCode=10`)** (`android/`):
  - Shared APK for both `Project AGY` and `Project AGYstorm`.
  - In-app theme switcher (`AGY` black/red vs `AGYstorm` black/red/`#7A14FF`).
  - 3 launcher icons (`Default`, `Fancy`, `AGYstorm`).
  - Updated voice selector (`Silero v5 Baya/Kseniya/Xenia`, `Piper Irina`, `Piper Dmitri`, legacy Edge options).
- **Offline `Silero TTS v5_ru` (`baya`)** as default voice in `Project AGY` (`48 kHz`, `~350 ms` warm CPU), replacing unreliable Edge Read Aloud timeouts.
- **Lossless optimizations backported to `Project AGY`**:
  - Legacy/low-VRAM CUDA guard (`<3.5 GB VRAM` or `CC < 6.0` skips doomed CUDA attempts).
  - Fixed `ProjectAgyConfig` propagation into `AgyDiveController`.
  - Explicit `disableXhigh` support across Nevada, Commentator, and AgyDive.
- **Earlier v2.x additions**:
  - Instant Win32 `window_control` route (with tray/launch fallback & Whisper mishearing normalization).
  - Audio cues overhaul (`wake` = former `tripleN`, `done` = reversed `wake`, `restart` = `1.3×` dial-up).
  - Quiet mode for simple successful commands (reversed-wake chime only).
  - Persistent AgyDive `WATCH` mode for multi-stage games/quests.
  - Screen Commentator, Personal STT Vocabulary, and Session Timelapses (MP4/GIF).
  - `check-limit` `15%` per-action monitoring rule (auto-stops in `minimal <5%`).
  - `tester` (silent live-UI QA) and `pc_run_admin` (official Windows UAC elevation) — **24 MCP tools total**.
  - Updated `Pulse Console` sidecar plugin (`pulse-console/`).

### Changed
- Stronger Black (`#050507`) + Signal Red (`#E61C1D`) accent across `Project AGY` web panel, AgyDive overlay, and Android app (`#7A14FF` purple in `Project AGYstorm`).
