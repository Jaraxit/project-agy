# AgyDive Agent (`agent/`)

Orchestration layer wiring `engine/`, `overlay/`, and `voice/` with persistent **`agy acp --stdio`** (`gemini-helium-low`, inline base64 JPEG in ONE turn) and optional BYO-key `google-genai` direct Gemini Flash streaming.

## Modules

| File | Role |
| --- | --- |
| `events.py` | Frozen event dataclasses matching `docs/architecture.md` §5.3 + thread-safe `EventBus` |
| `config.py` | Typed `AppConfig` loader (defaults + JSON + safe env vars + CLI overrides) |
| `dsl.py` | Forgiving incremental line-streaming DSL parser (`SAY` token streaming, markdown fences, Russian Unicode, `0..1000` norm / pixel -> physical screen coords) |
| `safety.py` | `SafetyGate` for `GUIDE`/`ACTION`/`AUTO`/`PAUSE`, dangerous hotkey & command denylist, context checks, bounds validation, emergency stop |
| `acp_client.py` | Persistent `agy acp --stdio` JSON-RPC 2.0 client (`mcpServers: []`, inline JPEG, `session/set_model`, `session/cancel`, 30-turn / 12-image silent rotation, auto-restart, secret redaction) |
| `gemini_direct.py` | Optional `GEMINI_API_KEY` / `GOOGLE_API_KEY` direct streaming client (`google-genai`, zero errors when unconfigured) |
| `orchestrator.py` | `AgyDiveApp` main reactive loop (parallel warm-up, speculative pre-capture on speech start, live Russian bubble streaming, multi-step `ZOOM`/escalation, instant physical-mouse override pause, Win32 global hotkey) |
| `test_agent.py` | Comprehensive unit + mock-backend E2E test suite |

## Quick Tests

```powershell
python -m unittest agydive.agent.test_agent -v
python run.py --selftest
python run.py --mode guide --live-test "Покажи где панель задач"
```
