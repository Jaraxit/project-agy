# Project AGY — Python Runtime (`v2.4.7.3`)

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-jaraxit-project-agy-1183be98/badge.svg)](https://www.tensorblock.co/mcp/servers/github-jaraxit-project-agy-1183be98)

Unified single-process Windows daemon combining **Nevada / AgyQuickTask** (offline TinyASR voice & silent commands), **AgyDive** (visual screen agent & 60 FPS Win32 overlay), **AgyPhone** bridge (HTTP/WS + Cloudflare Tunnel), **AgyScout** (optional read-only monitor — **OFF by default**), and the **52-tool MCP server**.

## Quick Install & Auto-Update

- **One-line PowerShell installer:** `irm https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1 | iex`
- **GUI Setup Wizard:** run `Install Project AGY.bat` (zero Python prerequisite)
- **Self-Update:** click **Update & Restart** inside AgyHub, double-click `Update Project AGY.bat`, or run:
  ```powershell
  python project_agy.py --check-update
  python project_agy.py --update
  ```

See [`../docs/INSTALL.md`](../docs/INSTALL.md) for full installer flags and edition details.

## Privacy Note (`AgyScout`)

`AgyScout` is **OFF by default** (`agyScout: false`) and can be completely disabled. Periodic screen screenshots are **also OFF by default** (`scoutScreenshotsEnabled: false`) and controlled independently.

## Default Speech Stack

- **STT & Wake Engine:** `tinyasr` (`en-ru-uk`, INT4 Zipformer, ~38 MB, Apache-2.0, `tinyasr.dll` bundled in `voice/bin/`).
- **Alternatives:** `gigaam` (v3 int8), `whisper` (`large-v3` / `turbo`).
- **TTS:** `silero` (v5_ru), `local_piper` (`AGYstorm` default), `edge`, `sapi`.

## Running & Testing

```powershell
# Launch daemon
.\Start Project AGY.bat          # or Start Project AGYstorm.bat (CPU-only)

# Self-check (no daemon start)
python project_agy.py --check-only
python project_agy.py --selftest

# Unit tests
python -m unittest voice.test_tinyasr agydive.agent.test_agent agydive.overlay.test_overlay core.test_core bridge.test_bridge bridge.test_scout nevada.test_nevada
```
