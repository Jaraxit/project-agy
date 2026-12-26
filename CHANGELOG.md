# Changelog

All notable changes to **Project AGY**, **Project AGYstorm**, and **AgyPhone**.

## [2.1.3] - 2026-12-26

### Added
- **Customizable Assistant Name (`assistantName`, default `"Nevada"`):**
  - Hot-swap wake word name from the Control Center or `AgyPhone` without restarting (Russian case declensions, fuzzy single-word matching, Whisper `hotwords` update, dynamic tray/badge labels).
  - Automatic ACP session reset (`request_session_reset()`) on name change plus explicit prompt rule so the LLM immediately adopts the new name and stops referring to itself as `Nevada`.
  - Dynamic assistant name in `whoami`, `status`, `CALL_PHONE` fallback, bare wake, and `AgyDive` exit checks.
- **Full `RU / EN` Localization:**
  - Control Center (`http://127.0.0.1:8765/`) header toggle (`RU | EN`) persisted in `localStorage` and `data/config.json` (`uiLanguage`).
  - `AgyPhone 2.1.3` (`versionCode=12`) complete in-app `RU / EN` switcher (`Strings.kt`, persisted in `PrefsStore`).
- **GitHub README Assets:** Clean, privacy-safe Control Center screenshots (EN / RU), launcher icon previews, and a Third-Party Licenses & Commercial Use matrix (`Silero v5_ru` CC BY-NC 4.0, `GigaAM v3` MIT, `Piper Irina` Unknown, `edge-tts` ToS, `Antigravity` BYOA).

### Changed
- **Renamed `Nevada Silent` → `AgyQuickTask`** across the Control Center, identity chain labels (`PHONE → AGYQUICKTASK → AGYDIVE`), tray menu, AgyDive overlay, MCP tool descriptions, and `AgyPhone` (`Nevada` is now solely the default customizable voice assistant name).
- **Decluttered Control Center (`http://127.0.0.1:8765/`):** Removed redundant header controls/debug buttons, streamlined to 3 mode cards (`Antigravity`, `AgyQuickTask`, `AgyDive`) and 5 crisp tabs (`Overview`, `Settings`, `Phone`, `AgyDive`, `System`), fixed duplicate `loadLogs()`, and unified `AgyDive` red accent (`#E61C1D`).
- **Simplified `AgyPhone 2.1.3`:** Removed the non-silent `Nevada` mode option; kept 3 clean modes (`Antigravity`, `AgyQuickTask`, `AgyDive`) without the "silent" suffix and without mutating the PC's global speaker toggle.

## [2.1.1] - 2026-12-26

### Added
- **Project AGYstorm** (`agystorm/`) — lightweight CPU-only edition tuned for low-spec PCs (Intel Core i5-2500K, GTX 560 1 GB, 12 GB DDR3):
  - `GigaAM v3 int8` ONNX STT (`0 MB VRAM`, `3` CPU threads, denoiser disabled by default).
  - Offline female **`Piper Irina`** (`ru_RU-irina-medium`, `~84 ms` warm on CPU).
  - **`gemini-helium-low` only** — all `xhigh` escalation paths completely stripped.
  - Reduced-effects UI (no blur/animations), `20 FPS` overlay, `640×360` turbo / `960px` dense frames, `#7A14FF` purple accent.
- **Unified `AgyPhone 2.1.1` (`versionCode=10`)**: theme switcher (`AGY` / `AGYstorm`), 3 launcher icons (`Default`, `Fancy`, `AGYstorm`), updated voice selector (`Silero v5` + `Piper Irina`).
- **Offline `Silero TTS v5_ru` (`baya`)** as default voice in `Project AGY` (`48 kHz`, `~350 ms` warm CPU).
- **Lossless optimizations backported to `Project AGY`**: legacy/low-VRAM CUDA guard, `ProjectAgyConfig` propagation into `AgyDiveController`, and explicit `disableXhigh` support.
- **Earlier v2.x additions**: Win32 `window_control`, `wake`/`done`/`restart 1.3×` dial-up cues, quiet simple commands, AgyDive `WATCH` mode, Screen Commentator, Personal STT Vocabulary, MP4/GIF timelapses, `check-limit` `15%` rule, `tester`, `pc_run_admin` (**24 MCP tools**), and updated `Pulse Console`.
