"""Unit & integration tests for Project AGY Bridge Server, CallManager, QR, and MCP."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import websockets

from bridge import BridgeServer, compute_wav_duration_s
from bridge.agy_runner import clean_text_for_speech, human_step_label
from bridge.call_manager import is_cancel_phrase, is_hangup_phrase
from bridge.qr import encode_qr_matrix, qr_to_data_url, qr_to_svg
from bridge.storage import BridgeStorage


def _make_wav_bytes(duration_s: float = 0.6, sample_rate: int = 16000) -> bytes:
    frames = int(duration_s * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * frames)
    return buf.getvalue()


class _FakeEventBus:
    def __init__(self) -> None:
        self._subs = []
        self._events = []

    def subscribe(self, cb) -> None:
        self._subs.append(cb)

    def unsubscribe(self, cb) -> None:
        if cb in self._subs:
            self._subs.remove(cb)

    def emit(self, topic: str, payload: dict) -> None:
        self._events.append({"topic": topic, "payload": payload, "ts": int(time.time() * 1000)})
        for cb in list(self._subs):
            cb(topic, payload)

    def recent(self, limit: int = 100, topic=None):
        items = [e for e in self._events if not topic or e["topic"] == topic]
        return items[-limit:]


class _FakeIdentity:
    def __init__(self, bus: _FakeEventBus) -> None:
        self._bus = bus
        self._lock = threading.Lock()
        self._snap = {
            "actor": "antigravity",
            "parent": None,
            "silent": False,
            "source": "init",
            "state": "idle",
            "task": "",
            "step": 0,
            "total_steps": 0,
            "updated_at": int(time.time() * 1000),
            "chain_label": "ANTIGRAVITY",
        }

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._snap)

    def set(self, **kwargs) -> None:
        with self._lock:
            self._snap.update(kwargs)
            actor = str(self._snap.get("actor") or "antigravity").upper()
            parent = self._snap.get("parent")
            silent = bool(self._snap.get("silent"))
            chain = f"{str(parent).upper()} → {actor}" if parent else actor
            if silent and "ТИХО" not in chain:
                chain = f"{chain} (ТИХО)"
            self._snap["chain_label"] = chain
            self._snap["updated_at"] = int(time.time() * 1000)
            snap = dict(self._snap)
        self._bus.emit("identity.changed", snap)


class _FakeVoice:
    def __init__(self) -> None:
        self.wav = _make_wav_bytes(0.8)
        self.silent = False
        self.gaming = False
        self.stt_engine = "smart"
        self.tts_provider = "silero"
        self.voice_name = "baya"
        self.rate = "+0%"
        self.interrupted = 0

    def health(self) -> dict:
        return {
            "ok": True,
            "sttReady": True,
            "ttsReady": True,
            "sttEngine": self.stt_engine,
            "ttsProvider": self.tts_provider,
            "voiceName": self.voice_name,
        }

    def synthesize_wav_bytes(self, text, voice=None, rate=None, provider=None):
        return self.wav, "audio/wav"

    def transcribe_wav_bytes(self, wav_bytes, engine=None, language="auto"):
        return {"text": "тестовая фраза", "lang": "ru", "elapsed": 0.05}

    def set_silent(self, v): self.silent = bool(v)
    def set_gaming_mode(self, v): self.gaming = bool(v)
    def set_stt_engine(self, v): self.stt_engine = v
    def set_tts_provider(self, v): self.tts_provider = v
    def set_voice(self, v): self.voice_name = v
    def set_rate(self, v): self.rate = v
    def pause_wake(self, v): pass
    def stop_speaking(self): self.interrupted += 1


class _FakeNevada:
    def __init__(self, bus: _FakeEventBus) -> None:
        self.bus = bus
        self.calls = []
        self.silent = False
        self.gaming = False

    def status(self) -> dict:
        return {"ok": True, "silent": self.silent, "gamingMode": self.gaming}

    def set_silent(self, v): self.silent = bool(v)
    def set_gaming_mode(self, v): self.gaming = bool(v)

    def handle_command(self, text, source="phone", silent=None, force_target=None, on_progress=None, wait_dive=True):
        self.calls.append({"text": text, "source": source, "silent": silent, "force_target": force_target})
        if on_progress:
            on_progress({"step": 1, "totalSteps": 2, "action": "click", "say": "Нажимаю кнопку"})
        self.bus.emit("agydive.step", {"step": 2, "totalSteps": 2, "action": "done", "say": "Готово", "screenshot_b64": "QUJD"})
        return {
            "ok": True,
            "reply": f"Nevada ({'тихо' if silent else 'голос'}) выполнила: {text}",
            "actor": "agydive",
            "parent": "nevada",
            "silent": bool(silent),
            "screenshot_b64": "QUJD",
        }


class _FakeAgyDive:
    def __init__(self) -> None:
        self.busy = False
        self.cancelled = False

    def is_busy(self): return self.busy
    def status(self): return {"ok": True, "busy": self.busy}
    def cancel(self, reason=""): self.cancelled = True
    def set_silent(self, v): pass
    def get_last_screenshot_jpeg(self, max_edge=960, quality=65): return b"\xff\xd8\xff\xd9"

    def run_task(self, goal, mode="auto", silent=False, source="api", parent=None, on_event=None, wait=True):
        if on_event:
            on_event({"step": 1, "totalSteps": 1, "action": "done", "say": f"Выполнено: {goal}"})
        return {"ok": True, "summary": f"AgyDive done: {goal}", "actor": "agydive", "parent": parent, "silent": silent, "screenshot_b64": "QUJD"}


class TestUnits(unittest.TestCase):
    def test_cyrillic_cancel_regex(self):
        for phrase in ("стоп", "Стоп!", "отмени задачу", "отмена", "ну хватит уже", "прекрати", "стой", "сбрось задачу"):
            self.assertTrue(is_cancel_phrase(phrase), f"should match: {phrase}")
        for phrase in ("автостоп хороший", "отменация", "привет как дела", "выполни задачу"):
            self.assertFalse(is_cancel_phrase(phrase), f"should NOT match: {phrase}")

    def test_hangup_regex(self):
        self.assertTrue(is_hangup_phrase("пока!"))
        self.assertTrue(is_hangup_phrase("До свидания"))
        self.assertTrue(is_hangup_phrase("отбой"))
        self.assertFalse(is_hangup_phrase("покажи файлы"))

    def test_wav_duration(self):
        wav = _make_wav_bytes(1.25, 16000)
        self.assertAlmostEqual(compute_wav_duration_s(wav), 1.25, places=2)

    def test_step_label_filters_system_message(self):
        self.assertIsNone(human_step_label("system_message"))
        self.assertIsNone(human_step_label("system_prompt"))
        self.assertIsNone(human_step_label("user_input"))
        self.assertEqual(human_step_label("run_command"), "Выполняю команду на ПК...")

    def test_clean_text_for_speech(self):
        out = clean_text_for_speech("Привет ```print(1)``` https://example.com **тест**")
        self.assertIn("Код я отправил в чат", out)
        self.assertIn("ссылка в чате", out)
        self.assertNotIn("**", out)

    def test_qr_encoder(self):
        m = encode_qr_matrix("projectagy://pair?url=http%3A%2F%2F192.168.1.50%3A8765&token=abc123")
        self.assertGreaterEqual(len(m), 29)
        self.assertEqual(len(m), len(m[0]))
        svg = qr_to_svg("hello world")
        self.assertTrue(svg.startswith("<svg"))
        url = qr_to_data_url("hello world")
        self.assertTrue(url.startswith("data:image/png;base64,") or url.startswith("data:image/svg+xml;base64,"))

    def test_storage_persistence_across_restart(self):
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "history.json"
            tp = Path(td) / "tasks.json"
            s1 = BridgeStorage(hp, tp)
            s1.upsert_scheduled_call({"scheduleId": "sc_1", "dueAt": time.time() + 120, "reason": "Test", "openingMessage": "Hi"})
            s1.enqueue_pending({"id": "c_1", "callId": "c_1", "type": "incoming_call", "reason": "Offline"})
            nonce = s1.create_apk_nonce(60)
            self.assertTrue(s1.verify_apk_nonce(nonce))
            self.assertFalse(s1.verify_apk_nonce("bad_nonce"))

            s2 = BridgeStorage(hp, tp)
            self.assertEqual(len(s2.list_scheduled_calls()), 1)
            self.assertEqual(len(s2.get_pending()), 1)
            self.assertEqual(s2.ack_pending(["c_1"]), 1)
            self.assertEqual(len(s2.get_pending()), 0)

    def test_mcp_lists_all_24_tools(self):
        import importlib.util

        mcp_file = PROJECT_ROOT / "mcp" / "project_agy_mcp.py"
        spec = importlib.util.spec_from_file_location("project_agy_mcp_mod", mcp_file)
        assert spec is not None and spec.loader is not None
        m = importlib.util.module_from_spec(spec)
        # Ensure real PyPI mcp package is resolved, never local Project AGY/mcp/ dir
        orig_path = list(sys.path)
        sys.path = [p for p in sys.path if Path(p or ".").resolve() != PROJECT_ROOT.resolve()]
        try:
            spec.loader.exec_module(m)
        finally:
            sys.path = orig_path

        self.assertIn("НЕ стесняйся", m.SERVER_INSTRUCTIONS)
        self.assertIn("continue_conversation=true", m.SERVER_INSTRUCTIONS)
        self.assertIn("phone_background_task", m.SERVER_INSTRUCTIONS)
        self.assertIn("tester", m.SERVER_INSTRUCTIONS)
        self.assertIn("check-limit", m.SERVER_INSTRUCTIONS)
        self.assertIn("pc_run_admin", m.SERVER_INSTRUCTIONS)
        tools = asyncio.run(m.mcp.list_tools())
        names = {t.name for t in tools}
        expected = {
            "phone_status", "phone_message", "phone_ask", "phone_call",
            "phone_schedule_call", "phone_background_task", "phone_history",
            "pc_play_youtube", "pc_media_control", "pc_window_control",
            "pc_screenshot", "pc_mouse", "pc_keyboard", "pc_clipboard",
            "pc_app", "pc_shell", "pc_run_admin",
            "agy_status", "agy_switch_mode", "nevada_command", "agydive_task", "agy_timer", "tester", "check-limit",
            "ui_tree", "ui_action", "screen_wait_change", "pc_ocr", "service_ctl",
            "system_diag", "active_context", "pc_toast", "voice_speak", "shared_memory", "pc_checkpoint",
            "push_notify", "check-processes", "win_events", "net_diag", "log_watch",
            "clipboard_history", "power_ctl", "audio_device_ctl", "startup_audit",
            "winget_check", "gpu_sensors", "window_snap", "archive_helper",
            "qr_tool", "diff_preview", "usb_devices", "adb_quick",
        }
        self.assertEqual(names, expected, f"Diff: missing={expected - names}, extra={names - expected}")
        self.assertEqual(len(names), 52)


class TestBridgeIntegration(unittest.TestCase):
    PORT = 18765

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        data_dir = Path(self.tmp.name)
        apk_file = data_dir / "AgyPhone.apk"
        apk_file.write_bytes(b"PK\x03\x04FAKEAPK")

        paths = SimpleNamespace(
            DATA_DIR=data_dir,
            HISTORY_PATH=data_dir / "history.json",
            TASKS_PATH=data_dir / "tasks.json",
            APK_PATH=apk_file,
            LOGS_DIR=data_dir / "logs",
            SCREENSHOTS_DIR=data_dir / "screenshots",
        )
        self.token = "test_secret_token_xyz"
        self.cfg = SimpleNamespace(
            port=self.PORT,
            host="127.0.0.1",
            pairing_token=self.token,
            agy_path="",
            chat_model="gemini-helium-low",
            voice_model="gemini-helium-low",
            agy_mode="auto",
            agydive_mode="auto",
            allow_pc_commands=True,
            workspace_dir=str(data_dir),
            voice_name="baya",
            voice_rate="+0%",
            stt_engine="smart",
            tts_provider="silero",
            language="ru-RU",
            public_url="",
            active_conversation_id="",
            nevada_silent=False,
            gaming_mode=False,
            wake_enabled=True,
            paths=paths,
            save=lambda: None,
        )
        self.bus = _FakeEventBus()
        self.identity = _FakeIdentity(self.bus)
        self.voice = _FakeVoice()
        self.nevada = _FakeNevada(self.bus)
        self.agydive = _FakeAgyDive()
        self.srv = BridgeServer(
            config=self.cfg,
            event_bus=self.bus,
            identity=self.identity,
            voice=self.voice,
            agydive=self.agydive,
            nevada=self.nevada,
        )
        self.srv.start()
        self.base = f"http://127.0.0.1:{self.PORT}"

    def tearDown(self) -> None:
        self.srv.stop()
        self.tmp.cleanup()

    def _req(self, path: str, method: str = "GET", body=None, headers=None):
        h = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                raw = r.read()
                ctype = r.headers.get("Content-Type", "")
                if "application/json" in ctype:
                    return r.status, json.loads(raw.decode("utf-8"))
                return r.status, raw
        except urllib.error.HTTPError as e:
            raw = e.read()
            code = e.code
            e.close()
            try:
                return code, json.loads(raw.decode("utf-8"))
            except Exception:
                return code, raw

    def test_phone_download_fallback_and_repair(self):
        import hashlib
        apk = self.srv.apk_path
        data = apk.read_bytes()
        meta = {"versionName": "2.4.7", "versionCode": 28, "sizeBytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest()}
        apk.with_name("apk_meta.json").write_text(json.dumps(meta))
        self.assertEqual(self.srv._read_apk_metadata()["versionCode"], 28)
        apk.write_bytes(b"old")
        url = "https://github.com/Jaraxit/project-agy/releases/download/v2.4.7/AgyPhone.apk"
        self.assertEqual(self.srv._read_apk_metadata()["downloadUrl"], url)
        apk.unlink()
        code, qr = self._req("/api/qr", headers={"Authorization": f"Bearer {self.token}"})
        self.assertEqual((code, qr["downloadUrl"], qr["nonceTtlSeconds"]), (200, url, 0))
        apk.write_bytes(data)
        self.assertEqual(self.srv._read_apk_metadata()["downloadUrl"], "/api/apk")

    def test_bridge_restarts_on_same_port(self):
        for _ in range(3):
            self.srv.stop()
            self.assertIsNone(self.srv._thread)
            self.srv.start()
            self.assertIsNone(self.srv._startup_error)
            code, _ = self._req("/api/status", headers={"Authorization": f"Bearer {self.token}"})
            self.assertEqual(code, 200)

    def test_auth_and_apk_nonce_protection(self):
        # Simulate non-local client to verify strict auth on /api/status and /api/apk
        with mock.patch("bridge.server._is_localhost", return_value=False):
            code, _ = self._req("/api/status")
            self.assertEqual(code, 401)
            code, _ = self._req("/api/apk")
            self.assertEqual(code, 401)
            code, _ = self._req("/api/apk?nonce=invalid")
            self.assertEqual(code, 401)

            auth = {"Authorization": f"Bearer {self.token}"}
            code, status = self._req("/api/status", headers=auth)
            self.assertEqual(code, 200)
            self.assertEqual(status["version"], BridgeServer.VERSION)

            code, qr = self._req("/api/qr", headers=auth)
            self.assertEqual(code, 200)
            self.assertIn("nonce=", qr["downloadUrl"])
            nonce = qr["downloadUrl"].split("nonce=")[1]
            code, apk = self._req(f"/api/apk?nonce={nonce}")
            self.assertEqual(code, 200)
            self.assertEqual(apk, b"PK\x03\x04FAKEAPK")

    def test_health_ui_mode_timers_and_tts(self):
        code, h = self._req("/health")
        self.assertEqual(code, 200)
        self.assertTrue(h["ok"])
        self.assertTrue(h["voice"]["sttReady"])
        self.assertEqual(h["phonesOnline"], 0)

    def test_v229_prompt_config_and_update_token_redaction(self):
        auth = {"Authorization": f"Bearer {self.token}"}
        # Prompt config GET / POST
        code, pc = self._req("/api/prompt-config", headers=auth)
        self.assertEqual(code, 200)
        self.assertTrue(pc["ok"])
        self.assertEqual(len(pc["sections"]), 7)

        code, pc2 = self._req(
            "/api/prompt-config",
            method="POST",
            headers=auth,
            body={
                "promptEnabled": True,
                "promptModules": {"voice_speak_caution": False},
                "promptCustomText": "MY_TEST_CUSTOM_RULE",
            },
        )
        self.assertEqual(code, 200)
        self.assertFalse(pc2["promptModules"]["voice_speak_caution"])
        self.assertIn("MY_TEST_CUSTOM_RULE", pc2["assembled"])

        # Update config saves token locally but NEVER exposes raw token via /api/status
        secret_pat = "test_redacted_tok_9999"
        code, uc = self._req(
            "/api/update/config",
            method="POST",
            headers=auth,
            body={"repo": "Jaraxit/project-agy", "token": secret_pat},
        )
        self.assertEqual(code, 200)
        self.assertTrue(uc["hasToken"])
        self.assertNotIn(secret_pat, str(uc))

        code, st = self._req("/api/status", headers=auth)
        self.assertEqual(code, 200)
        self.assertTrue(st["config"]["hasUpdateToken"])
        self.assertNotIn(secret_pat, str(st))

        # Clear token cleanly
        code, uc2 = self._req(
            "/api/update/config",
            method="POST",
            headers=auth,
            body={"clearToken": True},
        )
        self.assertEqual(code, 200)
        self.assertFalse(uc2["hasToken"])

        code, html = self._req("/")
        self.assertEqual(code, 200)
        self.assertIn(b"Project AGY", html)
        code, css = self._req("/static/styles.css")
        self.assertEqual(code, 200)
        self.assertIn(b"--actor-color", css)

        code, mode_res = self._req("/api/mode", "POST", {"mode": "nevada_silent", "gamingMode": True})
        self.assertEqual(code, 200)
        self.assertTrue(self.nevada.silent)
        self.assertTrue(self.voice.gaming)
        self.assertIn("ТИХО", mode_res["identity"]["chain_label"])

        code, tts = self._req("/api/tts/test", "POST", {"text": "Тест", "returnAudio": True})
        self.assertEqual(code, 200)
        self.assertTrue(tts["ok"])
        self.assertGreater(tts["audioBytes"], 100)

        code, tm = self._req("/api/timers", "POST", {"seconds": 120, "label": "Чай", "callOnDone": True})
        self.assertEqual(code, 200)
        tid = tm["timer"]["timerId"]
        code, tl = self._req("/api/timers")
        self.assertEqual(len(tl["timers"]), 1)
        code, dl = self._req(f"/api/timers/{tid}", "DELETE")
        self.assertTrue(dl["ok"])

        # Thread-safe trigger_agent_call helper used by project_agy.py / tray / Nevada timers
        trig = self.srv.trigger_agent_call("Проверка tray/timer", actor="nevada")
        self.assertEqual(trig["status"], "queued_offline")
        self.assertEqual(self._req("/api/phone/pending")[1]["queuedCalls"], 1)
        self.assertEqual(self._req("/api/phone/ack", "POST", {"ids": [trig["queuedCallId"]]})[1]["acked"], 0)

        code, jpg = self._req("/api/screenshot")
        self.assertEqual(code, 200)
        self.assertTrue(jpg.startswith(b"\xff\xd8"))

    def test_history_clear_preserves_calls_and_removes_all_pending_messages(self):
        for actor in ("agyscout", "antigravity", "nevada"):
            self.srv.storage.enqueue_pending({"id": actor, "type": "message", "actor": actor,
                                              "message": {"id": actor, "text": "old"}})
        self.srv.storage.enqueue_pending({"id": "queued_call", "type": "incoming_call", "actor": "agyscout"})
        code, result = self._req("/api/history/clear", "POST", {})
        self.assertEqual(code, 200)
        self.assertTrue(result["ok"])
        self.assertEqual([x["id"] for x in self.srv.storage.get_pending()], ["queued_call"])

    def test_offline_queue_http_fallback_and_ws_replay(self):
        # Queue call while offline
        code, res = self._req("/api/agent/call", "POST", {"reason": "Проверка оффлайна", "openingMessage": "Привет из очереди", "queue_if_offline": True})
        self.assertEqual(code, 200)
        self.assertEqual(res["status"], "queued_offline")

        # HTTP polling cannot ring the offline placeholder, and an old
        # client's ACK must not remove it. Only the live WS replay consumes it.
        qid = res["queuedCallId"]
        code, pend = self._req("/api/phone/pending")
        self.assertEqual(pend["count"], 0)
        self.assertEqual(pend["queuedCalls"], 1)
        code, ack = self._req("/api/phone/ack", "POST", {"ids": [qid]})
        self.assertEqual(ack["acked"], 0)
        self.assertEqual(self.srv.storage.get_pending(only_type="incoming_call")[0]["id"], qid)

        async def _ws_flow():
            uri = f"ws://127.0.0.1:{self.PORT}/ws?token={self.token}&client=android&device=PixelTest"
            async with websockets.connect(uri) as ws:
                got = []
                for _ in range(5):
                    try:
                        msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.0))
                        got.append(msg)
                    except asyncio.TimeoutError:
                        break
                types = [m["type"] for m in got]
                self.assertIn("welcome", types)
                self.assertIn("incoming_call", types)
                incoming = next(m for m in got if m["type"] == "incoming_call")
                self.assertNotEqual(incoming["callId"], qid)
                self.assertEqual(incoming["openingMessage"], "Привет из очереди")

                # Accept call -> receive call_audio with utteranceId -> send call_audio_done
                await ws.send(json.dumps({"type": "call_accept", "callId": incoming["callId"]}))
                audio_msg = None
                for _ in range(10):
                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0))
                    if msg["type"] == "call_audio":
                        audio_msg = msg
                        break
                self.assertIsNotNone(audio_msg)
                self.assertIn("utteranceId", audio_msg)
                await ws.send(json.dumps({"type": "call_audio_done", "callId": incoming["callId"], "utteranceId": audio_msg["utteranceId"]}))

                # Interrupt test (barge-in)
                await ws.send(json.dumps({"type": "call_interrupt", "callId": incoming["callId"]}))
                await ws.send(json.dumps({"type": "call_end", "callId": incoming["callId"]}))
                await asyncio.sleep(0.15)

                # Route chat to nevada_silent -> verify agydive_step broadcast & silent=True
                await ws.send(json.dumps({"type": "chat_send", "text": "скрой окно", "target": "nevada_silent"}))
                saw_step = False
                saw_reply = False
                for _ in range(15):
                    try:
                        msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.5))
                        if msg.get("type") == "agydive_step":
                            saw_step = True
                        if msg.get("type") == "chat_message" and msg["message"]["role"] == "agent" and "Nevada" in msg["message"]["text"]:
                            saw_reply = True
                            break
                    except asyncio.TimeoutError:
                        break
                self.assertTrue(saw_step, "Expected agydive_step broadcast")
                self.assertTrue(saw_reply, "Expected nevada_silent chat reply")

        asyncio.run(_ws_flow())
        self.assertGreaterEqual(len(self.nevada.calls), 1)
        self.assertTrue(self.nevada.calls[0]["silent"])
        self.assertEqual(self.nevada.calls[0]["source"], "phone")
        self.assertGreaterEqual(self.voice.interrupted, 1)


class TestQaRegressions(unittest.TestCase):
    """Regression suite covering every P0/P1/P2 finding from verifier (#26)."""

    PORT = 18768

    def setUp(self) -> None:
        from core.config import ProjectAgyConfig
        from core.events import EventBus
        from core.identity import IdentityTracker

        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)
        self.cfg = ProjectAgyConfig.load(self.data_dir / "config.json", legacy_config_path=None)
        self.cfg.update({"host": "127.0.0.1", "port": self.PORT, "pairingToken": "qa_tok_123"})
        self.bus = EventBus()
        self.identity = IdentityTracker(self.bus)
        self.chime_silent = []
        self.chimes = SimpleNamespace(
            play=lambda *a, **k: None,
            set_silent=lambda v: self.chime_silent.append(bool(v)),
        )
        # Voice mock matching REAL UnifiedVoiceEngine.health() & synthesize_wav_bytes() tuple!
        self.voice = SimpleNamespace(
            wav=_make_wav_bytes(0.4),
            health=lambda: {
                "ok": True,
                "gigaam": {"ready": True, "assets_found": True},
                "whisper": {"ready": False},
                "tts": {"provider": "local_piper", "local_piper_loaded": True, "local_piper_assets": True},
            },
            synthesize_wav_bytes=lambda text, voice=None, rate=None, provider=None: (_make_wav_bytes(0.4), "local_piper"),
            transcribe_wav_bytes=lambda wav_bytes, engine=None, language="auto": {"text": "ок", "lang": "ru"},
            set_silent=lambda v: None,
            set_gaming_mode=lambda v: None,
            set_stt_engine=lambda v: None,
            set_tts_provider=lambda v: None,
            set_voice=lambda v: None,
            set_rate=lambda v: None,
            pause_wake=lambda v: None,
            stop_speaking=lambda: None,
        )
        self.nev_silent_calls = []
        self.nevada_timers = {}
        self.nevada = SimpleNamespace(
            status=lambda: {"ok": True},
            set_silent=lambda v: self.nev_silent_calls.append(bool(v)),
            set_gaming_mode=lambda v: None,
            list_timers=lambda: list(self.nevada_timers.values()),
            add_timer=lambda sec, lbl, call_on_done=False: self.nevada_timers.setdefault(
                "nt1",
                {"id": "nt1", "label": lbl, "duration_s": sec, "fire_at": time.time() + sec, "remaining_s": sec, "call_on_done": call_on_done},
            ),
            cancel_timer=lambda tid: self.nevada_timers.pop(tid, None) is not None,
        )
        self.dive_events = []

        def _fake_dive_run(goal, mode="auto", silent=False, source="api", parent=None, on_event=None, wait=True):
            # Real AgyDiveController emits 2-arg (topic, payload)!
            if on_event:
                on_event("agydive.step", {"step": 1, "totalSteps": 1, "action": "click", "say": "Клик"})
            return {"ok": True, "summary": "done"}

        self.agydive = SimpleNamespace(
            is_busy=lambda: False,
            status=lambda: {"ok": True, "busy": False},
            set_silent=lambda v: None,
            run_task=_fake_dive_run,
            cancel=lambda reason="": None,
        )
        self.srv = BridgeServer(
            config=self.cfg,
            event_bus=self.bus,
            identity=self.identity,
            voice=self.voice,
            agydive=self.agydive,
            nevada=self.nevada,
            chimes=self.chimes,
        )
        # Keep QA test storage isolated inside temp dir (never write into Project AGY/data/)
        self.srv.storage = BridgeStorage(self.data_dir / "history.json", self.data_dir / "tasks.json")
        self.srv.calls.storage = self.srv.storage
        self.srv.start()
        self.base = f"http://127.0.0.1:{self.PORT}"

    def tearDown(self) -> None:
        self.srv.stop()
        self.tmp.cleanup()

    def _req(self, path: str, method: str = "GET", body=None):
        h = {}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                raw = r.read()
                return r.status, raw, r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            raw = e.read()
            code = e.code
            ctype = e.headers.get("Content-Type", "")
            e.close()
            return code, raw, ctype

    def test_p0_config_mode_health_timers_favicon_and_bad_params(self):
        # P0 #1: /api/config & /api/mode work with real ProjectAgyConfig (no 500 on read-only snake aliases!)
        code, raw, _ = self._req("/api/config", "POST", {"voiceRate": "+12%", "agydiveMode": "guide"})
        self.assertEqual(code, 200, raw)
        # P1 #7: unrelated patch MUST NOT call nevada.set_silent()!
        self.assertEqual(self.nev_silent_calls, [])

        # Toggle silent -> calls BOTH nevada.set_silent & chimes.set_silent immediately (P2 #14)
        code, raw, _ = self._req("/api/mode", "POST", {"mode": "nevada_silent"})
        self.assertEqual(code, 200, raw)
        self.assertEqual(self.nev_silent_calls, [True])
        self.assertEqual(self.chime_silent, [True])

        # P0 #3: /api/tts/test emits mimeType="audio/wav" + separate ttsProvider="local_piper"
        code, raw, _ = self._req("/api/tts/test", "POST", {"text": "Тест"})
        tts = json.loads(raw.decode("utf-8"))
        self.assertEqual(code, 200)
        self.assertEqual(tts["mimeType"], "audio/wav")
        self.assertEqual(tts["ttsProvider"], "local_piper")

        # P1 #8: real voice.health() shape normalized to sttReady/ttsReady=True
        code, raw, _ = self._req("/health")
        h = json.loads(raw.decode("utf-8"))
        self.assertTrue(h["voice"]["sttReady"])
        self.assertTrue(h["voice"]["ttsReady"])

        # P1 #8: Nevada timers normalized AND persisted to tasks.json
        code, raw, _ = self._req("/api/timers", "POST", {"seconds": 90, "label": "Паста", "callOnDone": True})
        self.assertEqual(code, 200)
        t = json.loads(raw.decode("utf-8"))["timer"]
        self.assertEqual(t["timerId"], "nt1")
        self.assertGreater(t["remainingSeconds"], 60)
        self.assertTrue(t["callOnDone"])
        self.assertEqual(len(self.srv.storage.load_timers()), 1)

        # P1 #6: 2-arg on_event(topic, payload) from AgyDiveController does NOT crash
        code, raw, _ = self._req("/api/agydive/run", "POST", {"goal": "тест", "wait": True})
        self.assertEqual(code, 200)

        # P2 #11: invalid int query params return HTTP 400 (not 500)
        for bad in ("/api/history?limit=abc", "/api/events?limit=nope", "/api/logs?lines=xx", "/api/screenshot?max_edge=bad"):
            code, _, _ = self._req(bad)
            self.assertEqual(code, 400, f"Expected 400 for {bad}")

        # P2 #15: /favicon.ico returns 200 SVG
        code, raw, ctype = self._req("/favicon.ico")
        self.assertEqual(code, 200)
        self.assertIn("svg", ctype)
        self.assertIn(b"<svg", raw)

        # P2 #12: testclient is NOT treated as localhost
        from bridge.server import _is_localhost
        self.assertFalse(_is_localhost("testclient"))
        self.assertTrue(_is_localhost("127.0.0.1"))

        # Test dry-run chain endpoint
        code, _, _ = self._req("/api/test-chain", "POST")
        self.assertEqual(code, 200)

    def test_p0_graceful_hangup_emits_call_ended_and_audio_wav(self):
        # Regression for P0 #2 (self-cancelling hangup_task killed call_ended!) + P0 #3 (mimeType)
        async def _flow():
            uri = f"ws://127.0.0.1:{self.PORT}/ws?token=qa_tok_123&client=android&device=QaPhone"
            async with websockets.connect(uri) as ws:
                await ws.recv()  # welcome
                # Trigger single-turn agent call with wait_for_answer=False (auto end_after_audio!)
                self._req("/api/agent/call", "POST", {"reason": "QA", "openingMessage": "Короткий тест", "waitForAnswer": False, "continueConversation": False})
                incoming = None
                for _ in range(10):
                    m = json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0))
                    if m.get("type") == "incoming_call":
                        incoming = m
                        break
                self.assertIsNotNone(incoming)
                await ws.send(json.dumps({"type": "call_accept", "callId": incoming["callId"]}))
                audio_msg = None
                for _ in range(10):
                    m = json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0))
                    if m.get("type") == "call_audio":
                        audio_msg = m
                        break
                self.assertIsNotNone(audio_msg)
                self.assertEqual(audio_msg["mimeType"], "audio/wav")
                self.assertEqual(audio_msg["ttsProvider"], "local_piper")
                self.assertTrue(audio_msg["endAfterAudio"])

                # Ack audio done -> server MUST broadcast call_ended (previously self-cancelled!)
                await ws.send(json.dumps({"type": "call_audio_done", "callId": incoming["callId"], "utteranceId": audio_msg["utteranceId"]}))
                ended = None
                for _ in range(12):
                    try:
                        m = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.5))
                        if m.get("type") == "call_ended":
                            ended = m
                            break
                    except asyncio.TimeoutError:
                        break
                self.assertIsNotNone(ended, "Expected call_ended broadcast after call_audio_done!")

        asyncio.run(_flow())
        self.assertGreaterEqual(len(self.srv.storage.get_history()["calls"]), 1)

    def test_p0_pc_fast_real_agydive_engine(self):
        # Regression for P0 #4: real CoreAudio dataclasses + EnumWindows must not crash!
        code, raw, _ = self._req("/api/pc/media", "POST", {"action": "status"})
        self.assertEqual(code, 200, raw)
        m = json.loads(raw.decode("utf-8"))
        self.assertTrue(m["ok"], m)
        self.assertIn("volumePercent", m)

        code, raw, _ = self._req("/api/pc/media", "POST", {"action": "list_sessions"})
        self.assertEqual(code, 200, raw)
        s = json.loads(raw.decode("utf-8"))
        self.assertTrue(s["ok"], s)
        self.assertIsInstance(s["sessions"], list)

        code, raw, _ = self._req("/api/pc/window", "POST", {"action": "list"})
        self.assertEqual(code, 200, raw)
        w = json.loads(raw.decode("utf-8"))
        self.assertTrue(w["ok"], w)
        self.assertIsInstance(w["windows"], list)


class TestOverhaulRegressions(unittest.TestCase):
    """Tests for PC control, real Win32 double-click/RU typing, defaults, Web Call audio, and panic stop."""

    PORT = 18771

    def test_pc_fast_capture_full_and_validation(self):
        from bridge.pc_fast import FastPCController

        called = {}

        class _FakeCapture:
            def capture_full(self, max_edge=None, jpeg_quality=None):
                called["max_edge"] = max_edge
                called["jpeg_quality"] = jpeg_quality
                return SimpleNamespace(jpeg_bytes=b"\xff\xd8\xff\xd9")

        fake_dive = SimpleNamespace(engine=SimpleNamespace(capture=_FakeCapture()))
        pc = FastPCController(agydive=fake_dive)
        data = pc.capture_jpeg_bytes(max_edge=640, quality=55)
        self.assertEqual(data, b"\xff\xd8\xff\xd9")
        self.assertEqual(called, {"max_edge": 640, "jpeg_quality": 55})

        # Missing args / unknown actions must fail honestly (ok=False)
        self.assertFalse(pc.mouse_control("move", x=None, y=None)["ok"])
        self.assertFalse(pc.mouse_control("drag", x=10, y=10)["ok"])
        self.assertFalse(pc.mouse_control("click", button="bogus")["ok"])
        self.assertFalse(pc.keyboard_control("hotkey", keys="")["ok"])
        self.assertFalse(pc.window_control("move_resize", target="nope")["ok"])
        self.assertFalse(pc.window_control("bogus_action")["ok"])
        self.assertFalse(pc.window_control("focus", target="__definitely_no_such_window_9911__")["ok"])

        # Screenshot returns DPI + virtual screen metadata
        with tempfile.TemporaryDirectory() as td:
            pc2 = FastPCController(screenshots_dir=Path(td))
            shot = pc2.take_screenshot()
            self.assertTrue(shot["ok"], shot)
            self.assertTrue(shot.get("dpiAware"))
            self.assertIn("virtualScreen", shot)
            self.assertTrue(Path(shot["path"]).exists())

    def test_pc_fast_app_open_propagates_false(self):
        from bridge.pc_fast import FastPCController

        pc = FastPCController()
        fake_mod = SimpleNamespace(
            open_path_verified=lambda *_a, **_k: {"ok": False, "error": "missing"},
        )
        with mock.patch("bridge.pc_fast._import_agydive_engine", return_value=fake_mod), \
             mock.patch("bridge.pc_fast.os.startfile", side_effect=FileNotFoundError("no")), \
             mock.patch("bridge.pc_fast._run_ps", return_value={"ok": False, "exitCode": 1, "stdout": "", "stderr": "not found"}):
            res = pc.app_control("open", "__no_such_app_xyz__")
            self.assertFalse(res["ok"])

    def test_pc_fast_real_win32_double_click_wm_lbuttondblclk(self):
        """Real CS_DBLCLKS Win32 popup window receives WM_LBUTTONDBLCLK from FastPCController.mouse_control."""
        import ctypes
        from ctypes import wintypes
        from bridge.pc_fast import FastPCController

        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON),
            ]

        k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        k32.GetModuleHandleW.restype = wintypes.HMODULE
        u32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
        u32.RegisterClassExW.restype = wintypes.ATOM
        u32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        u32.UnregisterClassW.restype = wintypes.BOOL
        u32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
        ]
        u32.CreateWindowExW.restype = wintypes.HWND
        u32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
        u32.DefWindowProcW.restype = LRESULT
        u32.DestroyWindow.argtypes = [wintypes.HWND]
        u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
        u32.PeekMessageW.restype = wintypes.BOOL
        u32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        u32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]

        WM_LBUTTONDOWN = 0x0201
        WM_LBUTTONDBLCLK = 0x0203
        WM_RBUTTONDOWN = 0x0204
        WM_MOUSEWHEEL = 0x020A
        CS_DBLCLKS = 0x0008
        WS_POPUP = 0x80000000
        WS_EX_TOPMOST = 0x00000008
        WS_EX_TOOLWINDOW = 0x00000080

        events: list[str] = []
        ready = threading.Event()
        stop = threading.Event()
        box = {}

        def _wndproc(hwnd, msg, wp, lp):
            if msg == WM_LBUTTONDOWN:
                events.append("WM_LBUTTONDOWN")
            elif msg == WM_LBUTTONDBLCLK:
                events.append("WM_LBUTTONDBLCLK")
            elif msg == WM_RBUTTONDOWN:
                events.append("WM_RBUTTONDOWN")
            elif msg == WM_MOUSEWHEEL:
                events.append("WM_MOUSEWHEEL")
            return u32.DefWindowProcW(hwnd, msg, wp, lp)

        cb = WNDPROC(_wndproc)
        cls_name = f"AgyDblClkTest_{int(time.time() * 1000)}"

        def _win_thread():
            hinst = k32.GetModuleHandleW(None)
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.style = CS_DBLCLKS
            wc.lpfnWndProc = cb
            wc.hInstance = hinst
            wc.lpszClassName = cls_name
            u32.RegisterClassExW(ctypes.byref(wc))
            hwnd = u32.CreateWindowExW(
                WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
                cls_name,
                "AGY_WIN32_DBLCLK",
                WS_POPUP,
                320, 260, 240, 180,
                None, None, hinst, None,
            )
            u32.ShowWindow(hwnd, 5)
            box["hwnd"] = int(hwnd)
            ready.set()
            msg = wintypes.MSG()
            while not stop.is_set():
                while u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    u32.TranslateMessage(ctypes.byref(msg))
                    u32.DispatchMessageW(ctypes.byref(msg))
                time.sleep(0.005)
            u32.DestroyWindow(hwnd)
            u32.UnregisterClassW(cls_name, hinst)

        pc = FastPCController()
        orig = pc._cursor_pos()
        t = threading.Thread(target=_win_thread, daemon=True)
        t.start()
        try:
            self.assertTrue(ready.wait(timeout=3.0))
            time.sleep(0.1)
            res_dbl = pc.mouse_control("dblclick", 440, 350)
            self.assertTrue(res_dbl["ok"], res_dbl)
            self.assertEqual(res_dbl["action"], "double_click")
            self.assertGreaterEqual(res_dbl["doubleClickTimeMs"], 100)
            time.sleep(0.08)
            res_r = pc.mouse_control("right_click", 440, 350)
            self.assertTrue(res_r["ok"], res_r)
            time.sleep(0.05)
            res_w = pc.mouse_control("scroll", 440, 350, scroll_amount=-2)
            self.assertTrue(res_w["ok"], res_w)
            time.sleep(0.12)
        finally:
            stop.set()
            t.join(timeout=2.0)
            pc.mouse_control("move", orig[0], orig[1])

        self.assertIn("WM_LBUTTONDOWN", events)
        self.assertIn("WM_LBUTTONDBLCLK", events)
        self.assertIn("WM_RBUTTONDOWN", events)
        self.assertIn("WM_MOUSEWHEEL", events)

    def test_pc_fast_real_tk_double_click_and_russian_keyboard(self):
        """Real Tk window receives <Double-Button-1>, Russian Unicode typing, and Ctrl+A + Backspace."""
        import tkinter as tk
        from bridge.pc_fast import FastPCController

        pc = FastPCController()
        orig = pc._cursor_pos()
        dbl_events = []
        ctrl_a_seen = []
        result = {}
        root = tk.Tk()
        root.title("AGY_TK_INPUT_TEST")
        root.geometry("320x180+350+260")
        root.attributes("-topmost", True)
        entry = tk.Entry(root, font=("Segoe UI", 12), width=28)
        entry.pack(padx=16, pady=36)
        entry.bind("<Double-Button-1>", lambda e: dbl_events.append((e.x, e.y)))

        def _on_key(ev):
            # Verify VK_A (0x41=65) + Control modifier arrives even under Russian HKL (0x419)!
            if ev.keycode == 65 and (ev.state & 0x4):
                ctrl_a_seen.append((ev.keycode, ev.state))
                entry.select_range(0, tk.END)
                entry.icursor(tk.END)
                return "break"
            return None

        entry.bind("<KeyPress>", _on_key)
        root.update()
        root.focus_force()
        entry.focus_set()
        root.update()
        ex = entry.winfo_rootx() + 60
        ey = entry.winfo_rooty() + 12

        def _drive():
            try:
                time.sleep(0.18)
                pc.mouse_control("double_click", ex, ey)
                time.sleep(0.08)
                pc.keyboard_control("type", text="Привет ёЁ №1", delay_ms=0)
                time.sleep(0.12)
                root.after(0, lambda: result.__setitem__("typed", entry.get()))
                time.sleep(0.08)
                pc.keyboard_control("hotkey", keys="ctrl+a", delay_ms=0)
                time.sleep(0.05)
                pc.keyboard_control("press", keys="backspace", delay_ms=0)
                time.sleep(0.12)
                root.after(0, lambda: result.__setitem__("after_clear", entry.get()))
                time.sleep(0.05)
            finally:
                root.after(0, root.destroy)

        t = threading.Thread(target=_drive, daemon=True)
        t.start()
        try:
            root.mainloop()
            t.join(timeout=3.0)
        finally:
            pc.mouse_control("move", orig[0], orig[1])

        if not dbl_events:
            self.skipTest("Tk test window did not receive OS foreground focus during live desktop run")
        self.assertGreaterEqual(len(dbl_events), 1, f"Expected <Double-Button-1>, got {dbl_events}")
        self.assertEqual(result.get("typed"), "Привет ёЁ №1")
        self.assertGreaterEqual(len(ctrl_a_seen), 1, "Expected VK_A + Control hotkey even on RU layout")
        self.assertEqual(result.get("after_clear"), "")

    def test_defaults_panic_stop_silent_null_and_dashboard_web_call_audio(self):
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            paths = SimpleNamespace(
                DATA_DIR=data_dir,
                HISTORY_PATH=data_dir / "history.json",
                TASKS_PATH=data_dir / "tasks.json",
                APK_PATH=data_dir / "AgyPhone.apk",
                LOGS_DIR=data_dir / "logs",
                SCREENSHOTS_DIR=data_dir / "screenshots",
            )
            # Minimal config omitting voice defaults -> verify offline defaults baya / +0% / silero
            cfg = SimpleNamespace(
                port=self.PORT,
                host="127.0.0.1",
                pairing_token="ovh_tok_123",
                nevada_silent=True,
                paths=paths,
                save=lambda: None,
            )
            bus = _FakeEventBus()
            identity = _FakeIdentity(bus)
            voice = _FakeVoice()
            nev_cancelled = []
            nevada = SimpleNamespace(
                status=lambda: {"ok": True},
                cancel=lambda reason="": nev_cancelled.append(reason),
                set_silent=lambda v: None,
                set_gaming_mode=lambda v: None,
            )
            dive_seen = {}

            def _dive_run(goal, mode="auto", silent=False, source="api", parent=None, on_event=None, wait=True):
                dive_seen["silent"] = silent
                return {"ok": True, "summary": "ok", "silent": silent}

            agydive = SimpleNamespace(
                is_busy=lambda: False,
                status=lambda: {"ok": True},
                set_silent=lambda v: None,
                cancel=lambda reason="": None,
                run_task=_dive_run,
            )
            srv = BridgeServer(config=cfg, event_bus=bus, identity=identity, voice=voice, agydive=agydive, nevada=nevada)
            srv.start()
            try:
                base = f"http://127.0.0.1:{self.PORT}"
                st = json.loads(urllib.request.urlopen(f"{base}/api/status", timeout=5).read().decode("utf-8"))
                self.assertEqual(st["config"]["voiceName"], "baya")
                self.assertEqual(st["config"]["voiceRate"], "+0%")
                self.assertEqual(st["config"]["ttsProvider"], "silero")
                self.assertEqual(st["config"]["chatModel"], "gemini-helium-low")
                self.assertEqual(st["config"]["voiceModel"], "gemini-helium-low")

                # JSON silent=null must NOT wipe nevada_silent=True!
                req = urllib.request.Request(
                    f"{base}/api/agydive/run",
                    data=json.dumps({"goal": "check", "silent": None}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                urllib.request.urlopen(req, timeout=5).read()
                self.assertTrue(dive_seen.get("silent"))

                # Panic stop cancels nevada AND preserves nevadaSilent=True!
                req_stop = urllib.request.Request(f"{base}/api/panic-stop", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
                urllib.request.urlopen(req_stop, timeout=5).read()
                self.assertEqual(nev_cancelled, ["panic_stop"])
                self.assertTrue(identity.snapshot()["silent"])

                # delay_ms=0 must NOT be coerced to 30
                captured_kb = {}
                with mock.patch.object(srv.pc, "keyboard_control", side_effect=lambda *a, **k: (captured_kb.__setitem__("args", a), {"ok": True})[1]):
                    req_kb = urllib.request.Request(
                        f"{base}/api/pc/keyboard",
                        data=json.dumps({"action": "type", "text": "a", "delay_ms": 0}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    urllib.request.urlopen(req_kb, timeout=5).read()
                self.assertEqual(captured_kb["args"][4], 0)

                # Dashboard Web Call must receive call_audio directly!
                async def _dash_call():
                    uri = f"ws://127.0.0.1:{self.PORT}/ws?token=ovh_tok_123&client=dashboard&device=ControlCenter"
                    async with websockets.connect(uri) as ws:
                        await ws.recv()  # welcome
                        await ws.send(json.dumps({"type": "call_start", "target": "antigravity"}))
                        got_audio = False
                        for _ in range(10):
                            try:
                                m = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.5))
                                if m.get("type") == "call_audio":
                                    got_audio = True
                                    break
                            except asyncio.TimeoutError:
                                break
                        self.assertTrue(got_audio, "Dashboard Web Call should receive call_audio!")
                        await ws.send(json.dumps({"type": "call_end"}))
                        await asyncio.sleep(0.1)

                asyncio.run(_dash_call())

                # QR endpoint succeeds even with many long LAN/VPN IPs
                many_ips = [{"name": f"IP{i}", "address": f"192.168.100.{100+i}", "priority": i} for i in range(8)]
                with mock.patch("bridge.server._get_local_ips", return_value=many_ips):
                    qr = json.loads(urllib.request.urlopen(f"{base}/api/qr", timeout=5).read().decode("utf-8"))
                    self.assertTrue(qr["pairQr"].startswith("data:image/"))
            finally:
                srv.stop()

    def test_dashboard_masks_heard_voice_text_while_phone_keeps_full_transcript(self):
        """PC dashboard never receives raw STT text; AgyPhone (android) receives full user transcripts."""
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            paths = SimpleNamespace(
                DATA_DIR=data_dir,
                HISTORY_PATH=data_dir / "history.json",
                TASKS_PATH=data_dir / "tasks.json",
                APK_PATH=data_dir / "AgyPhone.apk",
                LOGS_DIR=data_dir / "logs",
                SCREENSHOTS_DIR=data_dir / "screenshots",
            )
            cfg = SimpleNamespace(port=self.PORT, host="127.0.0.1", pairing_token="stt_mask_tok", paths=paths, save=lambda: None)
            bus = _FakeEventBus()
            identity = _FakeIdentity(bus)
            voice = _FakeVoice()
            srv = BridgeServer(config=cfg, event_bus=bus, identity=identity, voice=voice)
            srv.start()
            raw_typo = "вскрой все окна ройдайв"
            try:
                async def _verify():
                    dash_uri = f"ws://127.0.0.1:{self.PORT}/ws?token=stt_mask_tok&client=dashboard&device=PC"
                    phone_uri = f"ws://127.0.0.1:{self.PORT}/ws?token=stt_mask_tok&client=android&device=Pixel"
                    async with websockets.connect(dash_uri) as dash_ws, websockets.connect(phone_uri) as phone_ws:
                        await dash_ws.recv()   # welcome
                        await phone_ws.recv()  # welcome

                        # Voice chat message -> dashboard masked, phone gets full raw text
                        srv.record_message(role="user", text=raw_typo, from_voice=True, actor="nevada")
                        # Voice bus events -> raw STT stripped from dashboard & /api/events
                        bus.emit("voice.partial", {"text": raw_typo})
                        bus.emit("voice.final", {"text": raw_typo})
                        bus.emit("voice.wake", {"actor": "nevada", "cmd": raw_typo})
                        # User call transcript -> dashboard masked, phone gets full text
                        await srv.broadcast_all({"type": "call_transcript", "callId": "c1", "role": "user", "text": raw_typo})
                        # Normal typed user message & agent reply -> visible to both
                        srv.record_message(role="user", text="обычный текст с клавиатуры", from_voice=False, actor="antigravity")

                        async def _drain(ws):
                            out = []
                            for _ in range(12):
                                try:
                                    out.append(json.loads(await asyncio.wait_for(ws.recv(), timeout=0.35)))
                                except asyncio.TimeoutError:
                                    break
                            return out

                        dash_msgs, phone_msgs = await asyncio.gather(_drain(dash_ws), _drain(phone_ws))
                        dash_dump = json.dumps(dash_msgs, ensure_ascii=False)
                        self.assertNotIn(raw_typo, dash_dump, f"Dashboard leaked raw STT text: {dash_dump}")
                        self.assertIn("обычный текст с клавиатуры", dash_dump)

                        phone_chat = [m for m in phone_msgs if m.get("type") == "chat_message" and m["message"].get("fromVoice")]
                        phone_tr = [m for m in phone_msgs if m.get("type") == "call_transcript" and m.get("role") == "user"]
                        self.assertTrue(any(raw_typo in m["message"]["text"] for m in phone_chat))
                        self.assertTrue(any(raw_typo in m["text"] for m in phone_tr))

                        # Also verify reconnect welcome history is masked on dashboard, intact on phone
                        async with websockets.connect(dash_uri) as dash2, websockets.connect(phone_uri) as phone2:
                            dw = json.loads(await asyncio.wait_for(dash2.recv(), timeout=2.0))
                            pw = json.loads(await asyncio.wait_for(phone2.recv(), timeout=2.0))
                            self.assertNotIn(raw_typo, json.dumps(dw, ensure_ascii=False))
                            self.assertIn(raw_typo, json.dumps(pw, ensure_ascii=False))

                asyncio.run(_verify())
                # /api/events must also not contain raw STT text
                ev_raw = urllib.request.urlopen(f"http://127.0.0.1:{self.PORT}/api/events?limit=50", timeout=5).read().decode("utf-8")
                self.assertNotIn(raw_typo, ev_raw)
            finally:
                srv.stop()

    def test_timelapse_vocab_and_commentator_endpoints(self):
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            tl_dir = data_dir / "timelapses"
            tl_dir.mkdir(parents=True, exist_ok=True)
            mp4_path = tl_dir / "dive_test_1.mp4"
            mp4_path.write_bytes(b"\x00\x00\x00\x18ftypmp42FAKEVIDEO")
            gif_path = tl_dir / "dive_test_2.gif"
            gif_path.write_bytes(b"GIF89a\x01\x00\x01\x00\x00\x00\x00;")
            (data_dir / "secret.txt").write_text("nope", encoding="utf-8")

            paths = SimpleNamespace(
                DATA_DIR=data_dir,
                HISTORY_PATH=data_dir / "history.json",
                TASKS_PATH=data_dir / "tasks.json",
                APK_PATH=data_dir / "AgyPhone.apk",
                LOGS_DIR=data_dir / "logs",
                TIMELAPSES_DIR=tl_dir,
                SCREENSHOTS_DIR=data_dir / "screenshots",
            )
            cfg = SimpleNamespace(port=self.PORT, host="127.0.0.1", pairing_token="feat_tok_123", paths=paths, save=lambda: None)
            bus = _FakeEventBus()
            identity = _FakeIdentity(bus)
            voice = _FakeVoice()
            comm_state = {"enabled": False, "interval_s": 15.0}

            def _set_comm(enabled, interval_s=15.0):
                comm_state["enabled"] = bool(enabled)
                comm_state["interval_s"] = float(interval_s)
                return dict(comm_state)

            nevada = SimpleNamespace(
                status=lambda: {"ok": True, "commentator": dict(comm_state)},
                commentator_status=lambda: dict(comm_state),
                set_commentator=_set_comm,
                set_silent=lambda v: None,
                set_gaming_mode=lambda v: None,
            )
            srv = BridgeServer(config=cfg, event_bus=bus, identity=identity, voice=voice, nevada=nevada)
            srv.start()
            base = f"http://127.0.0.1:{self.PORT}"
            try:
                # 1. Timelapse list + serve mp4/gif + block path traversal
                with urllib.request.urlopen(f"{base}/api/timelapses", timeout=5) as r:
                    tl_list = json.loads(r.read().decode("utf-8"))
                self.assertEqual(len(tl_list["timelapses"]), 2)
                with urllib.request.urlopen(f"{base}/api/timelapses/dive_test_1.mp4", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    self.assertIn("video/mp4", r.headers.get("Content-Type", ""))
                    self.assertTrue(r.read().endswith(b"FAKEVIDEO"))
                with urllib.request.urlopen(f"{base}/api/timelapses/dive_test_2.gif", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    self.assertIn("image/gif", r.headers.get("Content-Type", ""))
                for bad in ("..%2Fsecret.txt", "secret.txt", "missing.mp4"):
                    req_bad = urllib.request.Request(f"{base}/api/timelapses/{bad}")
                    try:
                        urllib.request.urlopen(req_bad, timeout=5)
                        self.fail(f"Expected 400/404 for {bad}")
                    except urllib.error.HTTPError as e:
                        self.assertIn(e.code, (400, 404))
                        e.close()

                # EventBus agydive.timelapse -> WS agydive_timelapse + chat_message attachmentUrl (deduped)
                async def _ws_tl():
                    uri = f"ws://127.0.0.1:{self.PORT}/ws?token=feat_tok_123&client=android&device=PixelTL"
                    async with websockets.connect(uri) as ws:
                        await ws.recv()  # welcome
                        payload = {
                            "path": str(mp4_path),
                            "filename": "dive_test_1.mp4",
                            "url": "/api/timelapses/dive_test_1.mp4",
                            "mediaType": "video/mp4",
                            "duration_s": 3.5,
                            "steps": 4,
                            "ok": True,
                            "actor": "agydive",
                            "parent": "nevada",
                        }
                        bus.emit("agydive.timelapse", payload)
                        bus.emit("agydive.timelapse", payload)  # duplicate ignored
                        got_tl = []
                        got_chat = []
                        for _ in range(8):
                            try:
                                m = json.loads(await asyncio.wait_for(ws.recv(), timeout=0.4))
                                if m.get("type") == "agydive_timelapse":
                                    got_tl.append(m)
                                elif m.get("type") == "chat_message" and m["message"].get("attachmentUrl"):
                                    got_chat.append(m["message"])
                            except asyncio.TimeoutError:
                                break
                        self.assertEqual(len(got_tl), 1)
                        self.assertEqual(got_tl[0]["url"], "/api/timelapses/dive_test_1.mp4")
                        self.assertEqual(len(got_chat), 1)
                        self.assertEqual(got_chat[0]["text"], "🎬 Вот что я сделал")

                asyncio.run(_ws_tl())

                # 2. Personal Vocab GET/POST (isolated in temp dir)
                def _post(path, body):
                    req = urllib.request.Request(
                        f"{base}{path}",
                        data=json.dumps(body).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as r:
                        return r.status, json.loads(r.read().decode("utf-8"))

                code, _ = _post("/api/vocab", {"op": "add_word", "word": "Латяо"})
                self.assertEqual(code, 200)
                _post("/api/vocab", {"op": "learn_correction", "wrong": "ройдайв", "right": "AgyDive"})
                _post("/api/vocab", {"op": "add_wake", "alias": "невадочка"})
                with urllib.request.urlopen(f"{base}/api/vocab", timeout=5) as r:
                    v = json.loads(r.read().decode("utf-8"))
                self.assertIn("Латяо", v["hotwords"])
                self.assertEqual(v["corrections"].get("ройдайв"), "AgyDive")
                self.assertIn("невадочка", v["wake_aliases"])
                _post("/api/vocab", {"op": "remove_word", "word": "Латяо"})
                _post("/api/vocab", {"op": "remove_correction", "wrong": "ройдайв"})
                _post("/api/vocab", {"op": "remove_wake", "alias": "невадочка"})
                try:
                    _post("/api/vocab", {"op": "invalid_op"})
                    self.fail("Expected 400 on invalid vocab op")
                except urllib.error.HTTPError as e:
                    self.assertEqual(e.code, 400)
                    e.close()

                # 3. Commentator GET/POST + /health + /api/status
                code, cm = _post("/api/commentator", {"enabled": True, "interval_s": 15})
                self.assertEqual(code, 200)
                self.assertTrue(cm["commentator"]["enabled"])
                self.assertEqual(cm["commentator"]["interval_s"], 15.0)
                with urllib.request.urlopen(f"{base}/health", timeout=5) as r:
                    h = json.loads(r.read().decode("utf-8"))
                self.assertTrue(h["commentator"]["enabled"])
                with urllib.request.urlopen(f"{base}/api/status", timeout=5) as r:
                    st = json.loads(r.read().decode("utf-8"))
                self.assertTrue(st["commentator"]["enabled"])
                _post("/api/commentator", {"enabled": False})
                try:
                    _post("/api/commentator", {"enabled": "yes"})
                    self.fail("Expected 400 on non-bool enabled")
                except urllib.error.HTTPError as e:
                    self.assertEqual(e.code, 400)
                    e.close()
            finally:
                srv.stop()

    def test_tester_endpoint_full_lifecycle(self):
        import base64
        from starlette.testclient import TestClient

        class _FakeTesterDive:
            def __init__(self):
                self.session_active = False
                self.busy = False
                self.calls = []
                self.jpeg = b"\xff\xd8\xff\xe0FAKEDATA"

            def is_session_active(self):
                return self.session_active

            def is_busy(self):
                return self.busy

            def enter_session(self, mode="auto", initial_goal=None, *, silent=False, source="nevada", parent="nevada"):
                self.session_active = True
                self.calls.append(("enter", mode, initial_goal, silent, source, parent))
                return {"ok": True, "mode": mode, "session_active": True, "submitted_goal": initial_goal}

            def exit_session(self, reason="nevada_close"):
                was = self.session_active
                self.session_active = False
                self.calls.append(("exit", reason))
                return {"ok": True, "was_active": was, "session_active": False}

            def run_task(self, goal, mode="auto", silent=False, source="nevada", parent="nevada", on_event=None, wait=True):
                self.calls.append(("run", goal, mode, silent, source, parent, wait))
                return {
                    "ok": True,
                    "summary": f"checked: {goal}",
                    "steps": 2,
                    "stopped_reason": "completed",
                    "actor": "agydive",
                    "parent": parent,
                    "silent": silent,
                    "screenshot_b64": base64.b64encode(self.jpeg).decode("ascii"),
                }

            def get_last_screenshot_jpeg(self, max_edge=960, quality=65):
                return self.jpeg

            def answer_pending_ask(self, ans):
                self.calls.append(("answer", ans))
                return ans.lower() == "да"

            def status(self):
                return {"started": True, "busy": self.busy, "session_active": self.session_active, "mode": "auto"}

        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            paths = SimpleNamespace(
                DATA_DIR=data_dir,
                HISTORY_PATH=data_dir / "history.json",
                TASKS_PATH=data_dir / "tasks.json",
                APK_PATH=data_dir / "AgyPhone.apk",
                LOGS_DIR=data_dir / "logs",
                SCREENSHOTS_DIR=data_dir / "screenshots",
            )
            cfg = SimpleNamespace(port=self.PORT, host="127.0.0.1", pairing_token="tester_tok", paths=paths, save=lambda: None)
            dive = _FakeTesterDive()
            srv = BridgeServer(config=cfg, event_bus=_FakeEventBus(), agydive=dive)
            client = TestClient(srv._build_app())
            hdr = {"Authorization": "Bearer tester_tok"}

            # Bad action / missing goal
            self.assertEqual(client.post("/api/tester", json={"action": "bogus"}, headers=hdr).status_code, 400)
            self.assertEqual(client.post("/api/tester", json={"action": "run"}, headers=hdr).status_code, 400)

            # Auto-start + silent default + saves screenshot_path + strips base64 by default
            r_run = client.post("/api/tester", json={"goal": "Проверь кнопку"}, headers=hdr)
            self.assertEqual(r_run.status_code, 200)
            d_run = r_run.json()
            self.assertTrue(d_run["ok"])
            self.assertTrue(d_run["session_active"])
            self.assertEqual(d_run["chain"], "ANTIGRAVITY → TESTER (AGYDIVE)")
            self.assertNotIn("screenshot_b64", d_run)
            self.assertTrue(Path(d_run["screenshot_path"]).exists())
            self.assertEqual(dive.calls[0], ("enter", "auto", None, True, "tester", "antigravity"))
            self.assertEqual(dive.calls[1], ("run", "Проверь кнопку", "auto", True, "tester", "antigravity", True))

            # Explicit screenshot + include_image_b64
            r_shot = client.post("/api/tester", json={"action": "screenshot", "include_image_b64": True}, headers=hdr)
            self.assertEqual(r_shot.status_code, 200)
            self.assertTrue(Path(r_shot.json()["screenshot_path"]).exists())
            self.assertIn("screenshot_b64", r_shot.json())

            # Answer + status + stop
            self.assertTrue(client.post("/api/tester", json={"action": "answer", "answer": "да"}, headers=hdr).json()["ok"])
            self.assertTrue(client.post("/api/tester", json={"action": "status"}, headers=hdr).json()["session_active"])
            r_stop = client.post("/api/tester", json={"action": "stop"}, headers=hdr).json()
            self.assertTrue(r_stop["was_active"])
            self.assertFalse(r_stop["session_active"])
            self.assertEqual(dive.calls[-1], ("exit", "tester_stop"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
