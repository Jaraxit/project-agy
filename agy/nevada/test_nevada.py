"""Thorough unit & integration tests for Project AGY's upgraded Nevada module."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from nevada import (
    ActionHistory,
    AntigravityDelegator,
    NevadaAcpClient,
    NevadaController,
    ScreenCommentator,
    check_command_safety,
    create_desktop_bridge,
    parse_llm_directive,
    parse_timer_command,
    real_desktop_path,
    route_intent,
)
from nevada.desktop_bridge import SHIM_EXE, ensure_shim_compiled


class _MockVoice:
    def __init__(self) -> None:
        self.spoken: list[tuple[str, str | None]] = []
        self.stopped = 0
        self.silent = False
        self.gaming = False

    def speak(self, text: str, actor: str | None = None) -> bool:
        self.spoken.append((text, actor))
        return True

    def stop_speaking(self) -> None:
        self.stopped += 1

    def set_silent(self, val: bool) -> None:
        self.silent = val

    def set_gaming_mode(self, val: bool) -> None:
        self.gaming = val


class _MockChimes:
    def __init__(self) -> None:
        self.played: list[tuple[str, bool]] = []

    def play(self, name: str, silent: bool = False) -> None:
        self.played.append((name, silent))


class _MockEventBus:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []

    def emit(self, topic: str, payload: dict) -> None:
        self.events.append((topic, payload))


class _MockIdentity:
    def __init__(self) -> None:
        self.history: list[dict] = []
        self._snap = {
            "actor": "nevada",
            "parent": None,
            "silent": False,
            "source": "voice",
            "state": "idle",
            "task": "",
        }

    def snapshot(self) -> dict:
        return dict(self._snap)

    def update(self, **kwargs) -> None:
        self._snap.update(kwargs)
        self.history.append(dict(self._snap))


class _MockOverlay:
    def __init__(self) -> None:
        self.bubbles: list[tuple[str, str]] = []

    def show_bubble(self, text: str, actor: str = "nevada", duration_s: float = 5.0) -> None:
        self.bubbles.append((text, actor))


class _MockAgyDive:
    def __init__(self, *, ok: bool = True, summary: str = "Кнопка нажата.", steps: list | None = None) -> None:
        self.calls: list[dict] = []
        self.cancelled = 0
        self.overlay = _MockOverlay()
        self.engine = None
        self._ok = ok
        self._summary = summary
        self._steps = steps or [{"step": 1, "action": "CLICK 100 200"}]

    def run_task(self, goal: str, mode: str = "auto", silent: bool = False, source: str = "nevada", parent: str | None = "nevada", on_event=None, wait: bool = True) -> dict:
        self.calls.append({"goal": goal, "mode": mode, "silent": silent, "source": source, "parent": parent, "wait": wait})
        if on_event is not None:
            on_event({"type": "agydive_step", "step": 1, "action": "CLICK 100 200", "say": "Нажимаю"})
        return {
            "ok": self._ok,
            "summary": self._summary,
            "steps": self._steps,
            "stopped_reason": "done",
            "actor": "agydive",
            "parent": parent,
            "silent": silent,
            "screenshot_b64": base64.b64encode(b"FAKEJPEG").decode("ascii"),
        }

    def cancel(self, reason: str = "user") -> None:
        self.cancelled += 1

    def get_last_screenshot_jpeg(self) -> bytes:
        return b"\xff\xd8\xff\xe0FAKE"


class _FakeAcp:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []
        self.needs_system_prompt = True
        self.is_alive = True
        self.model = "gemini-helium-low"

    def ask(self, prompt_text: str, system_prompt: str = "", abort_event=None, **kwargs):
        self.prompts.append(prompt_text)
        txt = self.responses.pop(0) if self.responses else "SILENT"
        from nevada.acp_client import AcpTurnResult

        return AcpTurnResult(text=txt, ttft_ms=10.0, total_ms=20.0, model=self.model, ok=True)

    def cancel(self) -> None:
        pass


class _FakeDelegator:
    def __init__(self, response: str = "Готово, проект обновлён.") -> None:
        self.tasks: list[str] = []
        self.response = response

    def run(self, task_text: str, on_progress=None, abort_event=None):
        self.tasks.append(task_text)
        if on_progress:
            on_progress("working")
        from nevada.acp_client import DelegationResult

        return DelegationResult(ok=True, response=self.response, conversation_id="conv-1", duration_ms=50.0)

    def cancel(self) -> None:
        pass


class TestRouterAndSafety(unittest.TestCase):
    def test_real_desktop_not_onedrive(self) -> None:
        desk = str(real_desktop_path())
        self.assertNotIn("OneDrive", desk)

    def test_mode_and_system_routes(self) -> None:
        self.assertEqual(route_intent("тихий режим").payload, "silent_on")
        self.assertEqual(route_intent("без звука").payload, "silent_on")
        self.assertEqual(route_intent("включи звук").payload, "silent_off")
        self.assertEqual(route_intent("игровой режим").payload, "gaming_on")
        self.assertEqual(route_intent("обычный режим").payload, "gaming_off")
        self.assertEqual(route_intent("стоп").kind, "stop")
        self.assertEqual(route_intent("хватит").kind, "stop")
        self.assertEqual(route_intent("статус").kind, "status")
        self.assertEqual(route_intent("кто активен").kind, "status")
        self.assertEqual(route_intent("позвони мне").kind, "phone_call")
        self.assertEqual(route_intent("скриншот").kind, "screenshot")
        self.assertEqual(route_intent("что в буфере").kind, "clipboard_read")
        self.assertEqual(route_intent("переведи буфер").kind, "clipboard_translate")
        self.assertEqual(route_intent("пинг").kind, "easter_egg")
        self.assertEqual(route_intent("доброе утро").payload, "briefing")
        self.assertEqual(route_intent("режим джарвиса").payload, "jarvis_on")

    def test_delegation_routes(self) -> None:
        self.assertEqual(route_intent("АгиДайв, нажми на кнопку Войти").kind, "dive")
        self.assertEqual(route_intent("покажи на экране где настройки").kind, "dive_guide")
        self.assertEqual(route_intent("проведи меня по настройкам звука").kind, "dive_guide")
        self.assertEqual(route_intent("кликни по иконке Chrome").kind, "dive")
        self.assertEqual(route_intent("перетащи окно направо").kind, "dive")
        self.assertEqual(route_intent("передай антигравити исправь тесты").kind, "antigravity")
        self.assertEqual(route_intent("открой проект Project AGY").kind, "antigravity")
        # Launching/focusing the Antigravity app must NOT invoke the coding delegator!
        self.assertEqual(route_intent("Запусти AGY, Antigravity, Windows, Windows.").kind, "llm")
        self.assertEqual(route_intent("Открой AntiGravity").kind, "llm")
        close_ag = route_intent("Закрой Антигравити")
        self.assertEqual(close_ag.kind, "window_control")
        self.assertEqual(close_ag.meta["action"], "close")
        self.assertEqual(close_ag.payload, "Antigravity")

    def test_agydive_fuzzy_enter_exit_and_mouse_routes(self) -> None:
        from nevada.router import is_bare_nevada_wake, is_exit_agydive_command, split_ps_and_say

        for phrase in (
            "включи AgyDive",
            "Включи Dive.",
            "Включи DAVE.",
            "Запусти Dive.",
            "ключи АgyDive.",
            "включи эйджи дайв",
            "включи аги дайв",
            "включи эджи дайв",
            "включи скайдайв",
            "активируй дайв",
        ):
            d = route_intent(phrase)
            self.assertEqual(d.kind, "mode", f"Failed enter: {phrase} -> {d}")
            self.assertEqual(d.payload, "agydive_on", f"Failed enter payload: {phrase} -> {d}")

        for phrase in (
            "выключи AgyDive",
            "Выключи режим Dive.",
            "Выключу режим Dive.",
            "Закрой Dive.",
            "Закрой AGY Dive.",
            "Закрой джедаев!",
            "Невада, закрой и дай.",
            "Ройдайв!",
            "Невада, закрой эйджи дайв",
            "выключи скайдайв",
        ):
            self.assertTrue(is_exit_agydive_command(phrase), f"Failed exit: {phrase}")
            d = route_intent(phrase)
            self.assertEqual(d.kind, "mode", f"Failed exit route: {phrase} -> {d}")
            self.assertEqual(d.payload, "agydive_off", f"Failed exit payload: {phrase} -> {d}")

        # Session-only exit phrases must NOT hijack normal Nevada commands outside a session
        self.assertFalse(is_exit_agydive_command("Невада, заканчивай."))
        self.assertTrue(is_exit_agydive_command("Невада, заканчивай.", in_session=True))
        self.assertTrue(is_bare_nevada_wake("Невада!"))
        self.assertFalse(is_bare_nevada_wake("Невада, открой блокнот"))

        # Ordinary Russian "дай" must NOT trigger AgyDive exit!
        self.assertFalse(is_exit_agydive_command("открой и дай мне ссылку"))
        self.assertNotEqual(route_intent("дай мне совет").kind, "mode")

        # Mouse / double click / cursor routes go to AgyDive
        for phrase in (
            "сделай двойной клик по иконке",
            "дважды кликни по файлу",
            "правый клик на рабочем столе",
            "поведи курсором в форме бесконечности три раза",
            "double click the icon",
        ):
            self.assertEqual(route_intent(phrase).kind, "dive", f"Failed mouse route: {phrase}")

        # Phone call strips channel words like "через Agyphone"
        call_d = route_intent("Позвони мне через Agyphone.")
        self.assertEqual(call_d.kind, "phone_call")
        self.assertEqual(call_d.payload, "Звонок по твоей команде.")
        call_d2 = route_intent("Позвони мне через Agyphone и скажи что сборка готова")
        self.assertEqual(call_d2.payload, "сборка готова")

        # RUN_PS inline `| SAY:` splitter prevents PowerShell pipe failure
        ps_cmd, say_txt = split_ps_and_say('Start-Process calc.exe | SAY: Открываю калькулятор')
        self.assertEqual(ps_cmd, "Start-Process calc.exe")
        self.assertEqual(say_txt, "Открываю калькулятор")

    def test_force_target_and_confirmation(self) -> None:
        self.assertEqual(route_intent("что угодно", force_target="agydive").kind, "dive")
        self.assertEqual(route_intent("что угодно", force_target="agydive_guide").kind, "dive_guide")
        self.assertEqual(route_intent("что угодно", force_target="antigravity").kind, "antigravity")
        self.assertEqual(route_intent("да", has_pending_confirm=True).kind, "confirm_yes")
        self.assertEqual(route_intent("нет", has_pending_confirm=True).kind, "confirm_no")

    def test_leadin_and_fast_path(self) -> None:
        d = route_intent("хорошо, открой калькулятор")
        self.assertEqual(d.kind, "fast_path")
        self.assertEqual(d.meta["fallback_exe"], "calc.exe")

    def test_timer_parsing(self) -> None:
        t1 = parse_timer_command("поставь таймер на 5 минут чай")
        self.assertIsNotNone(t1)
        assert t1 is not None
        self.assertEqual(t1["seconds"], 300)
        self.assertIn("чай", t1["label"].lower())
        self.assertFalse(t1["call_on_done"])

        t2 = parse_timer_command("напомни через 1 час 20 минут позвони мне")
        self.assertIsNotNone(t2)
        assert t2 is not None
        self.assertEqual(t2["seconds"], 4800)
        self.assertTrue(t2["call_on_done"])

        # Punctuated abbreviations and Russian fractional durations
        t3 = parse_timer_command("поставь таймер на 5 мин. кофе")
        self.assertIsNotNone(t3)
        assert t3 is not None
        self.assertEqual(t3["seconds"], 300)
        self.assertIn("кофе", t3["label"].lower())

        t4 = parse_timer_command("засеки полторы минуты")
        self.assertIsNotNone(t4)
        assert t4 is not None
        self.assertEqual(t4["seconds"], 90)

    def test_directive_parsing(self) -> None:
        self.assertEqual(parse_llm_directive("SILENT"), ("SILENT", ""))
        self.assertEqual(parse_llm_directive("SAY: Привет, мир!"), ("SAY", "Привет, мир!"))
        self.assertEqual(parse_llm_directive("RUN_PS: Start-Process calc.exe"), ("RUN_PS", "Start-Process calc.exe"))
        self.assertEqual(parse_llm_directive("QUERY_PS: Get-Date"), ("QUERY_PS", "Get-Date"))
        self.assertEqual(parse_llm_directive("DIVE: нажми OK"), ("DIVE", "нажми OK"))
        self.assertEqual(parse_llm_directive("DIVE_GUIDE: где меню"), ("DIVE_GUIDE", "где меню"))
        self.assertEqual(parse_llm_directive("ANTIGRAVITY: почини баг"), ("ANTIGRAVITY", "почини баг"))
        self.assertEqual(parse_llm_directive("CALL_PHONE: готово"), ("CALL_PHONE", "готово"))
        self.assertEqual(parse_llm_directive("```say: ok```"), ("SAY", "ok"))

    def test_safety_gate(self) -> None:
        self.assertTrue(check_command_safety('Start-Process "https://youtube.com"').allowed)
        self.assertTrue(check_command_safety('Stop-Process -Name Discord -Force').allowed)
        for bad in (
            "Stop-Computer -Force",
            "shutdown /s /t 0",
            "Format-Volume -DriveLetter C",
            "Remove-Item C:\\temp -Recurse -Force",
            "Stop-Process -Name explorer -Force",
            "Stop-Process -Name agy -Force",
        ):
            dec = check_command_safety(bad)
            self.assertFalse(dec.allowed, f"Should block: {bad}")
            self.assertTrue(dec.needs_confirm, f"Should require confirm: {bad}")


class TestDesktopBridgeSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self.bridge = create_desktop_bridge()

    def tearDown(self) -> None:
        self.bridge.stop()

    def _raw_send(self, payload: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", self.bridge.port), timeout=5.0) as s:
            s.sendall(payload)
            s.settimeout(10.0)
            chunks = []
            while True:
                try:
                    data = s.recv(4096)
                except (ConnectionResetError, BrokenPipeError):
                    break
                if not data:
                    break
                chunks.append(data)
            return b"".join(chunks)

    def test_ephemeral_port_not_47831(self) -> None:
        self.assertGreater(self.bridge.port, 0)
        self.assertNotEqual(self.bridge.port, 47831)
        self.assertGreaterEqual(len(self.bridge.token), 32)

    def test_rejects_missing_and_wrong_token(self) -> None:
        b64 = base64.b64encode(b"Write-Output 'PWNED'").decode("ascii")
        # Legacy Nevada v1 raw payload without token
        resp1 = self._raw_send(f"0\n{b64}\n".encode("utf-8"))
        self.assertEqual(resp1, b"")
        # Wrong token
        resp2 = self._raw_send(f"wrong-token\n{b64}\n".encode("utf-8"))
        self.assertEqual(resp2, b"")
        self.assertGreaterEqual(self.bridge.rejected_count, 2)
        self.assertEqual(self.bridge.executed_count, 0)

    def test_accepts_valid_token_utf8_and_shim(self) -> None:
        script = "Write-Output 'Привет Невада 42'; [Console]::Error.WriteLine('ошибка-тест')"
        b64 = base64.b64encode(script.encode("utf-8")).decode("ascii")
        raw = self._raw_send(f"{self.bridge.token}\n{b64}\n".encode("utf-8")).decode("utf-8")
        lines = raw.strip().splitlines()
        self.assertEqual(lines[0], "0")
        stdout = base64.b64decode(lines[1]).decode("utf-8")
        stderr = base64.b64decode(lines[2]).decode("utf-8")
        self.assertIn("Привет Невада 42", stdout)
        self.assertIn("ошибка-тест", stderr)

        shim = ensure_shim_compiled()
        self.assertIsNotNone(shim)
        assert shim is not None and SHIM_EXE.exists()
        env = self.bridge.env_for_subprocess()
        proc = subprocess.run(
            [str(shim), "-Command", "Write-Output 'Шим работает UTF-8'"],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15.0,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Шим работает UTF-8", proc.stdout)


class TestNevadaAcpClient(unittest.TestCase):
    def _write_fake_acp_script(self, tmpdir: str, mode: str) -> str:
        script = textwrap.dedent(
            f"""
            import json, os, sys, time
            mode = {mode!r}
            state_file = os.path.join({tmpdir!r}, f"state_{{mode}}.txt")
            count = 0
            if os.path.exists(state_file):
                count = int(open(state_file).read().strip() or "0")
            open(state_file, "w").write(str(count + 1))
            attempt_no = count + 1
            cur_model = None
            sid = f"sess-{{attempt_no}}"

            # Write >120KB to stderr immediately on start to prove stderr draining prevents deadlock!
            if mode == "stderr_flood":
                sys.stderr.write(("STDERR_LINE token=supersecret12345\\n") * 4000)
                sys.stderr.flush()

            for line in sys.stdin:
                line = line.strip()
                if not line:
                    continue
                msg = json.loads(line)
                mid = msg.get("id")
                method = msg.get("method")
                if method == "initialize":
                    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", "id": mid, "result": {{"agentCapabilities": {{}}}}}}) + "\\n")
                    sys.stdout.flush()
                elif method == "session/new":
                    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", "id": mid, "result": {{"sessionId": sid, "models": {{"availableModels": [{{"modelId": "m-primary"}}, {{"modelId": "m-fallback"}}]}}}}}}) + "\\n")
                    sys.stdout.flush()
                elif method == "session/set_model":
                    wanted = msg["params"]["modelId"]
                    if mode == "fallback_restore" and wanted == "m-primary" and attempt_no == 1:
                        # Fail first turn prompt, not set_model, so prompt retries fallback and restores primary
                        cur_model = wanted
                    else:
                        cur_model = wanted
                    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", "id": mid, "result": {{}}}}) + "\\n")
                    sys.stdout.flush()
                elif method == "session/prompt":
                    prompt_txt = msg["params"]["prompt"][0]["text"]
                    if mode == "eof_retry" and attempt_no == 1:
                        # Simulate Dec 5 live agy.exe self-update killing stdout mid-request!
                        sys.exit(2)
                    if mode == "timeout":
                        time.sleep(3.0)
                    if mode == "fallback_restore" and cur_model == "m-primary" and "FAIL_ONCE" in prompt_txt:
                        sys.stdout.write(json.dumps({{"jsonrpc": "2.0", "id": mid, "error": {{"code": -32000, "message": "temporary quota error"}}}}) + "\\n")
                        sys.stdout.flush()
                        continue
                    reply = f"SAY: ok model={{cur_model}} attempt={{attempt_no}} has_sys={{'SYSTEM_MARK' in prompt_txt}}"
                    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", "method": "session/update", "params": {{"update": {{"sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": reply}}}}}}}}) + "\\n")
                    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", "id": mid, "result": {{"stopReason": "end_turn"}}}}) + "\\n")
                    sys.stdout.flush()
                elif method == "session/close":
                    sys.stdout.write(json.dumps({{"jsonrpc": "2.0", "id": mid, "result": {{}}}}) + "\\n")
                    sys.stdout.flush()
            """
        )
        path = Path(tmpdir) / f"fake_acp_{mode}.py"
        path.write_text(script, encoding="utf-8")
        return str(path)

    def test_stderr_drain_no_deadlock_and_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script = self._write_fake_acp_script(td, "stderr_flood")
            client = NevadaAcpClient(
                command=[sys.executable, "-u", script],
                model="m-primary",
                fallback_model="m-fallback",
                cwd=td,
            )
            try:
                res = client.ask("hello", system_prompt="SYSTEM_MARK")
                self.assertTrue(res.ok, res.error)
                self.assertIn("has_sys=True", res.text)
                tail = " ".join(client.stderr_tail)
                self.assertIn("<REDACTED>", tail)
                self.assertNotIn("supersecret12345", tail)
            finally:
                client.close()

    def test_eof_live_update_retries_and_reinjects_system_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script = self._write_fake_acp_script(td, "eof_retry")
            client = NevadaAcpClient(
                command=[sys.executable, "-u", script],
                model="m-primary",
                fallback_model="m-fallback",
                cwd=td,
                eof_retry_delay_s=0.05,
            )
            try:
                res = client.ask("Сколько будет 2+2", system_prompt="SYSTEM_MARK")
                self.assertTrue(res.ok, res.error)
                self.assertTrue(res.restarted)
                self.assertIn("attempt=2", res.text)
                self.assertIn("has_sys=True", res.text)
                self.assertGreaterEqual(client.restart_count, 1)
            finally:
                client.close()

    def test_timeout_returns_clean_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script = self._write_fake_acp_script(td, "timeout")
            client = NevadaAcpClient(
                command=[sys.executable, "-u", script],
                model="m-primary",
                fallback_model="m-fallback",
                cwd=td,
                default_timeout_s=0.3,
                eof_retry_delay_s=0.01,
            )
            try:
                t0 = time.perf_counter()
                res = client.ask("slow")
                elapsed = time.perf_counter() - t0
                self.assertFalse(res.ok)
                self.assertIn("timed out", (res.error or "").lower())
                self.assertLess(elapsed, 8.0)
            finally:
                client.close()

    def test_fallback_model_auto_restores_and_rotates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script = self._write_fake_acp_script(td, "fallback_restore")
            client = NevadaAcpClient(
                command=[sys.executable, "-u", script],
                model="m-primary",
                fallback_model="m-fallback",
                cwd=td,
                rotate_every_turns=2,
            )
            try:
                r1 = client.ask("FAIL_ONCE", system_prompt="SYSTEM_MARK")
                self.assertTrue(r1.ok, r1.error)
                self.assertFalse(r1.rotated)
                self.assertIn("model=m-fallback", r1.text)
                self.assertIn("has_sys=True", r1.text)
                self.assertEqual(client.current_model, "m-primary")

                r2 = client.ask("second turn", system_prompt="SYSTEM_MARK")
                self.assertTrue(r2.ok, r2.error)
                self.assertFalse(r2.rotated)
                self.assertIn("has_sys=False", r2.text)

                r3 = client.ask("third turn rotates", system_prompt="SYSTEM_MARK")
                self.assertTrue(r3.ok, r3.error)
                self.assertTrue(r3.rotated)
                self.assertIn("has_sys=True", r3.text)
            finally:
                client.close()


class TestNevadaController(unittest.TestCase):
    def test_silent_mode_zero_tts_zero_chimes_and_bubble(self) -> None:
        voice = _MockVoice()
        chimes = _MockChimes()
        bus = _MockEventBus()
        ident = _MockIdentity()
        dive = _MockAgyDive()
        acp = _FakeAcp(["SAY: Сейчас 12 часов дня."])

        ctrl = NevadaController(
            event_bus=bus,
            identity=ident,
            voice=voice,
            agydive=dive,
            chimes=chimes,
            acp_client=acp,
        )
        res = ctrl.handle_command("который час", source="phone", silent=True)
        self.assertTrue(res["ok"])
        self.assertTrue(res["silent"])
        self.assertEqual(res["actor"], "nevada")
        self.assertEqual(len(voice.spoken), 0)
        self.assertEqual(len(chimes.played), 0)
        self.assertGreaterEqual(len(dive.overlay.bubbles), 1)

    def test_spoken_reply_skips_competing_done_chime_and_silent_action_plays_done(self) -> None:
        voice = _MockVoice()
        chimes = _MockChimes()
        bridge = create_desktop_bridge()
        try:
            acp = _FakeAcp(["SAY: Привет!", "RUN_PS: Write-Output 'ok'"])
            ctrl = NevadaController(voice=voice, chimes=chimes, acp_client=acp, bridge=bridge)
            r_say = ctrl.handle_command("привет", source="voice", silent=False)
            self.assertTrue(r_say["ok"])
            self.assertEqual(len(voice.spoken), 1)
            self.assertEqual(chimes.played, [])

            r_ps = ctrl.handle_command("выполни действие", source="voice", silent=False)
            self.assertTrue(r_ps["ok"])
            self.assertEqual(r_ps["reply"], "")
            self.assertEqual(chimes.played, [("done", False)])

            # Simple actions (timer, vocab, commentator, stop) play ONLY "done" (reversed wake) — zero TTS chatter!
            voice.spoken.clear()
            chimes.played.clear()
            r_timer = ctrl.handle_command("поставь таймер на 5 минут", source="voice")
            self.assertTrue(r_timer["ok"])
            self.assertEqual(voice.spoken, [])
            self.assertEqual(chimes.played, [("done", False)])

            # Window restore/maximize routes (incl. Antigravity & Whisper 'Gravity') NEVER delegate to coding agent!
            from nevada.router import route_intent
            for phrase, exp_act in (
                ("Раскрой окно Antigravity.", "restore"),
                ("Разверни Antigravity на весь экран.", "maximize"),
                ("Откройте Gravity на весь экран.", "maximize"),
                ("Верни окно антигравити", "restore"),
                ("Сверни окно Discord", "minimize"),
                ("Закрой окно Chrome", "close"),
            ):
                dec = route_intent(phrase)
                self.assertEqual(dec.kind, "window_control", f"Failed route for {phrase!r}: {dec}")
                self.assertEqual(dec.meta["action"], exp_act, f"Wrong action for {phrase!r}: {dec}")
                if "gravity" in phrase.lower() or "антигравити" in phrase.lower():
                    self.assertEqual(dec.payload, "Antigravity")
            # Generic 'Скрой все окна' must still fall through to fast_path, NOT window_control!
            self.assertNotEqual(route_intent("Скрой все окна.").kind, "window_control")
            # Genuine coding delegation still routes to antigravity!
            self.assertEqual(route_intent("передай антигравити пофикси баг в парсере").kind, "antigravity")
        finally:
            bridge.stop()

    def test_nevada_to_agydive_silent_chain_and_identity(self) -> None:
        voice = _MockVoice()
        chimes = _MockChimes()
        bus = _MockEventBus()
        ident = _MockIdentity()
        dive = _MockAgyDive(summary="Готово, нажал кнопку.")
        progress: list[dict] = []

        ctrl = NevadaController(
            event_bus=bus,
            identity=ident,
            voice=voice,
            agydive=dive,
            chimes=chimes,
            acp_client=_FakeAcp([]),
        )
        res = ctrl.handle_command(
            "АгиДайв, нажми Сохранить",
            source="phone",
            silent=True,
            on_progress=progress.append,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["delegated_to"], "agydive")
        self.assertIsNotNone(res["screenshot_b64"])
        self.assertEqual(len(res["steps"]), 1)
        self.assertEqual(len(progress), 1)
        self.assertEqual(dive.calls[0]["parent"], "nevada")
        self.assertTrue(dive.calls[0]["silent"])
        self.assertEqual(dive.calls[0]["source"], "phone")
        self.assertEqual(len(voice.spoken), 0)
        self.assertEqual(len(chimes.played), 0)
        self.assertTrue(any(s["actor"] == "agydive" and s["parent"] == "nevada" for s in ident.history))
        self.assertEqual(ident.snapshot()["actor"], "nevada")

    def test_llm_dive_and_antigravity_directives(self) -> None:
        dive = _MockAgyDive()
        delegator = _FakeDelegator("Тесты починены.")
        acp = _FakeAcp(["DIVE: открой вкладку Настройки", "ANTIGRAVITY: почини auth.py"])
        ctrl = NevadaController(agydive=dive, acp_client=acp, delegator=delegator)

        r1 = ctrl.handle_command("нужно включить тёмную тему в этом приложении", silent=True)
        self.assertEqual(r1["delegated_to"], "agydive")
        self.assertEqual(len(dive.calls), 1)

        r2 = ctrl.handle_command("переделай архитектуру auth.py", silent=True)
        self.assertEqual(r2["delegated_to"], "antigravity")
        self.assertIn("почини auth.py", delegator.tasks[0])

    def test_query_ps_and_safety_confirm_flow(self) -> None:
        bridge = create_desktop_bridge()
        try:
            acp = _FakeAcp([
                "QUERY_PS: Write-Output 777",
                "SAY: Ответ 777.",
                "RUN_PS: shutdown /s /t 0",
            ])
            ctrl = NevadaController(acp_client=acp, bridge=bridge)
            r1 = ctrl.handle_command("скажи число", silent=True)
            self.assertTrue(r1["ok"])
            self.assertIn("777", r1["reply"])
            self.assertIn("777", acp.prompts[1])

            r2 = ctrl.handle_command("выключи ПК", silent=True)
            self.assertFalse(r2["ok"])
            self.assertEqual(r2["action_type"], "confirm_required")
            self.assertTrue(ctrl.status()["pending_confirm"])

            r3 = ctrl.handle_command("нет", silent=True)
            self.assertTrue(r3["ok"])
            self.assertEqual(r3["action_type"], "confirm_no")
            self.assertFalse(ctrl.status()["pending_confirm"])
        finally:
            bridge.stop()

    def test_timer_fires_and_rings_phone(self) -> None:
        fired = threading.Event()
        phone_calls: list[tuple[str, str | None]] = []

        def _phone(msg: str, actor: str | None = None) -> None:
            phone_calls.append((msg, actor))
            fired.set()

        ctrl = NevadaController(phone_callback=_phone)
        try:
            # Verify targeted cancel by label substring (and miss returns False instead of deleting wrong timer!)
            ctrl.add_timer(60.0, label="Чай")
            ctrl.add_timer(120.0, label="Стирка")
            self.assertFalse(ctrl.cancel_timer("пицца"))
            self.assertEqual(len(ctrl.list_timers()), 2)
            self.assertTrue(ctrl.cancel_timer("чай"))
            self.assertEqual(len(ctrl.list_timers()), 1)
            self.assertTrue(ctrl.cancel_timer("стирка"))

            ctrl.add_timer(0.1, label="Чай", call_on_done=True)
            self.assertTrue(fired.wait(timeout=3.0))
            self.assertIn("Чай", phone_calls[0][0])
            self.assertEqual(phone_calls[0][1], "nevada")
        finally:
            ctrl.stop()

    def test_silent_mode_command_preserves_silent_identity_and_run_ps_say(self) -> None:
        from core.events import EventBus
        from core.identity import IdentityTracker

        bus = EventBus()
        ident = IdentityTracker(event_bus=bus, initial_actor="nevada", silent=False)
        bridge = create_desktop_bridge()
        try:
            acp = _FakeAcp([
                "RUN_PS: Write-Output 'ok' | SAY: Готово.",
                "QUERY_PS: Write-Output 1",
                "QUERY_PS: Write-Output 2",
            ])
            ctrl = NevadaController(event_bus=bus, identity=ident, acp_client=acp, bridge=bridge)
            # Turning silent ON via command must keep identity silent=True after _restore_identity!
            r_on = ctrl.handle_command("тихий режим", source="voice")
            self.assertTrue(r_on["ok"])
            self.assertTrue(ident.snapshot()["silent"])
            self.assertEqual(ident.snapshot()["chain_label"], "AGYQUICKTASK")

            # Custom assistant name must NOT claim to be Nevada in whoami/status/prompt!
            ctrl.set_assistant_name("Ария")
            r_who = ctrl.handle_command("кто ты", source="text", silent=True)
            self.assertIn("Ария", r_who["reply"])
            self.assertNotIn("Невада", r_who["reply"])
            r_st = ctrl.handle_command("статус", source="text", silent=True)
            self.assertIn("Ария", r_st["reply"])
            self.assertIn("AgyQuickTask", r_st["reply"])
            self.assertNotIn("Невада", r_st["reply"])

            # RUN_PS with inline `| SAY:` executes PS without piping to SAY:
            r_ps = ctrl.handle_command("сделай тест", source="voice", silent=True)
            self.assertTrue(r_ps["ok"], r_ps["reply"])
            self.assertEqual(r_ps["reply"], "Готово.")

            # Second consecutive QUERY_PS must NOT read raw PowerShell aloud
            r_q = ctrl.handle_command("глючный запрос", source="voice", silent=True)
            self.assertFalse(r_q["ok"])
            self.assertNotIn("Write-Output", r_q["reply"])
        finally:
            bridge.stop()

    def test_bridge_bypass_safety_does_not_mutate_shared_check(self) -> None:
        bridge = create_desktop_bridge(safety_check=lambda s: (False, "blocked") if "BAD" in s else (True, ""))
        try:
            blocked = bridge.execute("BAD")
            self.assertEqual(blocked.returncode, 126)
            allowed = bridge.execute("Write-Output 'BAD'", bypass_safety=True)
            self.assertEqual(allowed.returncode, 0)
            self.assertIn("BAD", allowed.stdout)
            # Shared safety_check must still be active!
            self.assertEqual(bridge.execute("BAD").returncode, 126)
        finally:
            bridge.stop()

    def test_action_history_ring_buffer_cap_50(self) -> None:
        hist = ActionHistory(maxlen=50)
        for i in range(65):
            hist.record(
                text=f"cmd-{i}",
                reply="ok",
                actor="nevada",
                parent=None,
                silent=True,
                source="voice",
                action_type="test",
                delegated_to=None,
                ok=True,
                duration_ms=1.0,
            )
        recent = hist.recent(100)
        self.assertEqual(len(recent), 50)
        self.assertEqual(recent[0]["text"], "cmd-64")
        self.assertEqual(recent[-1]["text"], "cmd-15")

    def test_on_event_two_arg_callback_and_real_identity_parent_clear(self) -> None:
        from core.events import EventBus
        from core.identity import IdentityTracker

        bus = EventBus()
        ident = IdentityTracker(event_bus=bus, initial_actor="nevada", silent=False)
        seen_parent_states: list[tuple[str, str | None]] = []
        bus.subscribe(
            lambda topic, payload: seen_parent_states.append((payload["actor"], payload["parent"]))
            if topic == "identity.changed"
            else None
        )

        class _TwoArgAgyDive:
            overlay = None
            engine = None

            def run_task(self, goal, mode="auto", silent=False, source="nevada", parent="nevada", on_event=None, wait=True):
                assert on_event is not None
                # Emit exact 2-arg signature used by real AgyDiveController
                on_event("agydive.step", {"step": 1, "action": "CLICK 10 20", "say": "Кликаю"})
                # Also verify 1-arg dict fallback remains compatible
                on_event({"type": "agydive.say", "text": "Готово"})
                return {"ok": True, "summary": "Выполнено", "steps": [{"step": 1}], "screenshot_b64": None}

        progress: list[dict] = []
        ctrl = NevadaController(
            event_bus=bus,
            identity=ident,
            agydive=_TwoArgAgyDive(),
            acp_client=_FakeAcp([]),
        )
        res = ctrl.handle_command("АгиДайв, кликни OK", source="phone", silent=True, on_progress=progress.append)
        self.assertTrue(res["ok"])
        self.assertEqual(len(progress), 2)
        self.assertEqual(progress[0]["type"], "agydive.step")
        self.assertEqual(progress[0]["action"], "CLICK 10 20")
        self.assertEqual(progress[1]["type"], "agydive.say")
        self.assertIn(("agydive", "nevada"), seen_parent_states)
        # After delegation finishes, stale `parent` MUST be cleared back to None!
        self.assertEqual(ident.snapshot()["actor"], "nevada")
        self.assertIsNone(ident.snapshot()["parent"])

        # Seed a stale parent and confirm restoring to parent=None clears it explicitly
        ident.set(actor="agydive", parent="nevada", silent=False, state="acting", task="busy")
        ctrl.set_silent(True)
        # Must NOT clobber active `agydive` actor or `parent` when only toggling silent!
        self.assertEqual(ident.snapshot()["actor"], "agydive")
        self.assertEqual(ident.snapshot()["parent"], "nevada")
        self.assertTrue(ident.snapshot()["silent"])
        self.assertEqual(ident.snapshot()["state"], "acting")

    def test_try_agydive_fast_path_uses_real_foreground_window_fn(self) -> None:
        from unittest.mock import patch
        from nevada.router import try_agydive_fast_path

        captured: dict = {}

        def _fake_try_fast_path(text, *, engine, safety, foreground_window_fn=None, **kwargs):
            captured["fg_fn"] = foreground_window_fn

            class _Res:
                handled = False

            return _Res()

        class _RealShapedEngine:
            capture = object()
            audio = object()
            guard = object()

        with patch("agydive.agent.fast_path.try_fast_path", side_effect=_fake_try_fast_path):
            out = try_agydive_fast_path("разверни окно", engine=_RealShapedEngine())
            self.assertFalse(out["handled"])
            self.assertIsNotNone(captured.get("fg_fn"))
            self.assertTrue(callable(captured["fg_fn"]))
            self.assertEqual(captured["fg_fn"].__name__, "get_foreground_window")

    def test_voice_source_hides_raw_stt_text_from_identity_events_and_replies(self) -> None:
        bus = _MockEventBus()
        ident = _MockIdentity()
        dive = _MockAgyDive(summary="Готово.")
        ctrl = NevadaController(event_bus=bus, identity=ident, agydive=dive, acp_client=_FakeAcp([]))
        try:
            # Timer creation/cancel via voice must not echo garbled STT label
            rt = ctrl.handle_command("поставь таймер на 5 минут криваяопечатка", source="voice", silent=True)
            self.assertTrue(rt["ok"])
            self.assertNotIn("криваяопечатка", rt["reply"])
            rc = ctrl.handle_command("отмени таймер несуществующийаргумент", source="voice", silent=True)
            self.assertTrue(rc["ok"])
            self.assertNotIn("несуществующийаргумент", rc["reply"])
            # Delegation via voice must not put raw STT text in identity.task or EventBus payloads
            rd = ctrl.handle_command("АгиДайв, кликни страннаяопечатка", source="voice", silent=True)
            self.assertTrue(rd["ok"])
            for snap in ident.history:
                self.assertNotIn("криваяопечатка", snap.get("task", ""))
                self.assertNotIn("страннаяопечатка", snap.get("task", ""))
            ev_dump = json.dumps(bus.events, ensure_ascii=False)
            self.assertNotIn("криваяопечатка", ev_dump)
            self.assertNotIn("страннаяопечатка", ev_dump)
            # Non-voice (phone/api) still preserves full text in events and identity
            ctrl.handle_command("АгиДайв, кликни ОкТелефон", source="phone", silent=True)
            self.assertIn("ОкТелефон", json.dumps(bus.events, ensure_ascii=False))
        finally:
            ctrl.stop()

    def test_screen_commentator_15s_and_voice_commands(self) -> None:
        from nevada.acp_client import AcpTurnResult

        seen_prompts: list[tuple[str, str | None, bytes | None]] = []
        spoken: list[str] = []
        bus = _MockEventBus()
        silent_flag = {"val": False}
        tts_busy = {"val": False}
        dive_busy = {"val": False}

        class _FakeCommAcp:
            def __init__(self) -> None:
                self._replies = [
                    "Ого, какая напряжённая битва на экране!",
                    "Ого, какая напряжённая битва на экране!",  # duplicate -> skipped
                    "А вот и новый поворот сюжета.",
                ]
            def ask(self, prompt_text: str, model: str | None = None, image_bytes: bytes | None = None, **kwargs):
                seen_prompts.append((prompt_text, model, image_bytes))
                txt = self._replies.pop(0) if self._replies else "Класс!"
                return AcpTurnResult(text=txt, ttft_ms=5.0, total_ms=10.0, model=model or "gemini-helium-low", ok=True)
            def cancel(self) -> None:
                pass
            def close(self) -> None:
                pass

        comm = ScreenCommentator(
            model="gemini-helium-low",
            fallback_model="gemini-helium-xhigh",
            acp_client=_FakeCommAcp(),
            capture_fn=lambda: b"\xff\xd8\xff\xe0JPEG",
            speak_fn=spoken.append,
            is_silent_fn=lambda: silent_flag["val"],
            is_tts_busy_fn=lambda: tts_busy["val"],
            is_agydive_busy_fn=lambda: dive_busy["val"],
            event_bus=bus,
        )
        self.assertEqual(comm.interval_s, 15.0)
        self.assertEqual(comm.model, "gemini-helium-low")

        # Disabled -> skips
        self.assertEqual(comm.run_once()["reason"], "disabled")
        comm.set_enabled(True, interval_s=15.0)

        # Skip guards
        silent_flag["val"] = True
        self.assertEqual(comm.run_once()["reason"], "silent")
        silent_flag["val"] = False
        tts_busy["val"] = True
        self.assertEqual(comm.run_once()["reason"], "tts_busy")
        tts_busy["val"] = False
        dive_busy["val"] = True
        self.assertEqual(comm.run_once()["reason"], "agydive_busy")
        dive_busy["val"] = False

        # First valid remark speaks & attaches JPEG with gemini-helium-low
        r1 = comm.run_once()
        self.assertTrue(r1["ok"] and not r1["skipped"])
        self.assertEqual(seen_prompts[0][1], "gemini-helium-low")
        self.assertEqual(seen_prompts[0][2], b"\xff\xd8\xff\xe0JPEG")
        self.assertEqual(len(spoken), 1)

        # Duplicate remark skipped
        r_dup = comm.run_once()
        self.assertEqual(r_dup["reason"], "repeat_remark")
        self.assertEqual(len(spoken), 1)

        # Next distinct remark succeeds
        r2 = comm.run_once()
        self.assertTrue(r2["ok"] and not r2["skipped"])
        self.assertEqual(len(spoken), 2)

        # Controller voice triggers ON/OFF + status exposure
        ctrl = NevadaController(event_bus=bus, commentator=comm, acp_client=_FakeAcp([]))
        try:
            self.assertEqual(route_intent("стань комментатором").kind, "commentator")
            self.assertEqual(route_intent("комментируй экран каждые 20 секунд").meta["interval_s"], 20.0)
            self.assertEqual(route_intent("хватит комментировать").payload, "off")
            on_res = ctrl.handle_command("включи комментатора", source="voice", silent=True)
            self.assertTrue(on_res["ok"])
            self.assertTrue(ctrl.status()["commentator"]["enabled"])
            self.assertEqual(ctrl.status()["commentator"]["interval_s"], 15.0)
            off_res = ctrl.handle_command("выключи комментатора", source="voice", silent=True)
            self.assertTrue(off_res["ok"])
            self.assertFalse(ctrl.status()["commentator"]["enabled"])
        finally:
            ctrl.stop()

    def test_personal_vocab_voice_commands_and_acp_image(self) -> None:
        class _FakeVocab:
            def __init__(self) -> None:
                self.words: list[str] = []
                self.corrs: dict[str, str] = {}
            def add_word(self, word: str) -> dict:
                self.words.append(word)
                return {"ok": True, "changed": True, "word": word}
            def remove_word(self, word: str) -> dict:
                if word in self.words:
                    self.words.remove(word)
                    return {"ok": True, "changed": True, "word": word}
                return {"ok": True, "changed": False, "word": word}
            def learn_correction(self, wrong: str, right: str) -> dict:
                self.corrs[wrong] = right
                return {"ok": True, "changed": True, "wrong": wrong, "right": right}
            def list_vocab(self) -> dict:
                return {"hotwords": list(self.words), "corrections": dict(self.corrs), "wake_aliases": []}

        vocab = _FakeVocab()
        ctrl = NevadaController(vocab=vocab, acp_client=_FakeAcp([]))
        try:
            # Guard normal sentence from matching "не X, а Y"
            self.assertNotEqual(route_intent("не знаю, а ты?").kind, "vocab_correct")
            self.assertNotEqual(route_intent("не хочу, а надо").kind, "vocab_correct")

            ra = ctrl.handle_command("запомни слово латяо", source="voice", silent=True)
            self.assertTrue(ra["ok"])
            self.assertEqual(vocab.words, ["латяо"])
            self.assertNotIn("латяо", ra["reply"])  # PC heard-STT hidden rule

            rc = ctrl.handle_command("я сказал латяо, а не латио", source="voice", silent=True)
            self.assertTrue(rc["ok"])
            self.assertEqual(vocab.corrs, {"латио": "латяо"})
            self.assertNotIn("латио", rc["reply"])

            rl = ctrl.handle_command("что в словаре", source="voice", silent=True)
            self.assertIn("слов: 1", rl["reply"])
            self.assertIn("исправлений: 1", rl["reply"])

            rm_miss = ctrl.handle_command("забудь слово несуществующее", source="voice", silent=True)
            self.assertIn("нет", rm_miss["reply"].lower())

            rm = ctrl.handle_command("удали из словаря латяо", source="voice", silent=True)
            self.assertIn("удалено", rm["reply"].lower())
            self.assertEqual(vocab.words, [])
        finally:
            ctrl.stop()

        # Verify NevadaAcpClient transmits inline image content when image_bytes is passed
        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "fake_img_acp.py"
            script.write_text(
                textwrap.dedent(
                    """
                    import json, sys
                    for line in sys.stdin:
                        msg = json.loads(line)
                        mid, method = msg.get("id"), msg.get("method")
                        if method == "initialize":
                            out = {"jsonrpc": "2.0", "id": mid, "result": {"agentCapabilities": {"promptCapabilities": {"image": True}}}}
                        elif method == "session/new":
                            out = {"jsonrpc": "2.0", "id": mid, "result": {"sessionId": "s-img"}}
                        elif method == "session/set_model":
                            out = {"jsonrpc": "2.0", "id": mid, "result": {}}
                        elif method == "session/prompt":
                            blocks = msg["params"]["prompt"]
                            has_img = any(b.get("type") == "image" and b.get("mimeType") == "image/jpeg" for b in blocks)
                            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": f"img={has_img}"}}}}) + "\\n")
                            out = {"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}}
                        elif method == "session/close":
                            out = {"jsonrpc": "2.0", "id": mid, "result": {}}
                        else:
                            continue
                        sys.stdout.write(json.dumps(out) + "\\n")
                        sys.stdout.flush()
                    """
                ),
                encoding="utf-8",
            )
            client = NevadaAcpClient(command=[sys.executable, "-u", str(script)], cwd=td)
            try:
                res = client.ask("опиши экран", image_bytes=b"\xff\xd8\xff\xe0FAKE")
                self.assertTrue(res.ok, res.error)
                self.assertEqual(res.text, "img=True")
            finally:
                client.close()

    def test_helium_low_defaults_and_xhigh_escalation_restores_low(self) -> None:
        from nevada.acp_client import AcpTurnResult

        # Verify primary/fallback defaults on NevadaAcpClient and AntigravityDelegator
        acp_def = NevadaAcpClient()
        self.assertEqual(acp_def.model, "gemini-helium-low")
        self.assertEqual(acp_def.fallback_model, "gemini-helium-xhigh")
        del_def = AntigravityDelegator()
        self.assertEqual(del_def.model, "gemini-helium-low")
        self.assertEqual(del_def.fallback_model, "gemini-helium-xhigh")

        # Failed RUN_PS on low escalates once to xhigh, then next fresh turn uses low again (no sticky xhigh!)
        seen_models: list[str | None] = []

        class _EscAcp:
            model = "gemini-helium-low"
            fallback_model = "gemini-helium-xhigh"
            needs_system_prompt = True
            is_alive = True

            def __init__(self) -> None:
                self._replies = [
                    "RUN_PS: throw 'boom'",
                    "SAY: Исправлено.",
                    "SAY: Обычный быстрый ответ.",
                ]

            def ask(self, prompt_text: str, system_prompt: str = "", abort_event=None, model=None, **kwargs):
                seen_models.append(model or self.model)
                return AcpTurnResult(
                    text=self._replies.pop(0),
                    ttft_ms=5.0,
                    total_ms=10.0,
                    model=model or self.model,
                    ok=True,
                )

            def cancel(self) -> None:
                pass

        bridge = create_desktop_bridge()
        try:
            ctrl = NevadaController(acp_client=_EscAcp(), bridge=bridge)
            r1 = ctrl.handle_command("сложная задача", silent=True)
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["reply"], "Исправлено.")
            r2 = ctrl.handle_command("простой вопрос", silent=True)
            self.assertTrue(r2["ok"])
            self.assertEqual(r2["reply"], "Обычный быстрый ответ.")
            self.assertEqual(
                seen_models,
                ["gemini-helium-low", "gemini-helium-xhigh", "gemini-helium-low"],
            )
        finally:
            bridge.stop()

        # Verify NevadaAcpClient empty response escalates once to fallback and restores primary
        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "fake_empty.py"
            script.write_text(
                textwrap.dedent(
                    """
                    import json, sys
                    cur = None
                    for line in sys.stdin:
                        msg = json.loads(line)
                        mid, method = msg.get("id"), msg.get("method")
                        if method == "initialize":
                            out = {"jsonrpc": "2.0", "id": mid, "result": {}}
                        elif method == "session/new":
                            out = {"jsonrpc": "2.0", "id": mid, "result": {"sessionId": "s1"}}
                        elif method == "session/set_model":
                            cur = msg["params"]["modelId"]
                            out = {"jsonrpc": "2.0", "id": mid, "result": {}}
                        elif method == "session/prompt":
                            if cur == "gemini-helium-xhigh":
                                sys.stdout.write(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "SAY: rescued"}}}}) + "\\n")
                            out = {"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}}
                        elif method == "session/close":
                            out = {"jsonrpc": "2.0", "id": mid, "result": {}}
                        else:
                            continue
                        sys.stdout.write(json.dumps(out) + "\\n")
                        sys.stdout.flush()
                    """
                ),
                encoding="utf-8",
            )
            client = NevadaAcpClient(command=[sys.executable, "-u", str(script)], cwd=td)
            try:
                res = client.ask("test empty")
                self.assertTrue(res.ok, res.error)
                self.assertEqual(res.model, "gemini-helium-xhigh")
                self.assertIn("rescued", res.text)
                self.assertEqual(client.current_model, "gemini-helium-low")
            finally:
                client.close()


class TestAuditRegressions(unittest.TestCase):
    def test_critical_9_delegator_cancel_race_no_frozen_error(self) -> None:
        from unittest.mock import patch
        from nevada.acp_client import DelegationResult

        delegator = AntigravityDelegator(fallback_model="m-fallback")

        def _fake_run_once(*args, **kwargs):
            # Simulate cancel() winning the race just as _run_once() returns ok=True.
            delegator._cancelled = True
            return DelegationResult(ok=True, response="partial", conversation_id="c1", duration_ms=5.0)

        with patch.object(delegator, "_run_once", side_effect=_fake_run_once):
            res = delegator.run("task")
        self.assertFalse(res.ok)
        self.assertEqual(res.error, "cancelled")
        self.assertEqual(res.response, "partial")

    def test_delegator_nonzero_exit_with_partial_text_is_not_ok(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "fake_del_fail.py"
            script.write_text(
                textwrap.dedent(
                    """
                    import json, sys
                    sys.stdout.write(json.dumps({"type": "delta", "delta": {"text": "partial text"}}) + "\\n")
                    sys.stdout.flush()
                    sys.stderr.write("boom error\\n")
                    sys.stderr.flush()
                    sys.exit(3)
                    """
                ),
                encoding="utf-8",
            )
            delegator = AntigravityDelegator(
                command_prefix=[sys.executable, "-u", str(script)],
                fallback_model="",
                cwd=td,
            )
            res = delegator.run("do work")
            self.assertFalse(res.ok)
            self.assertEqual(res.response, "partial text")
            self.assertIn("code 3", res.error or "")

    def test_acp_direct_cancel_unblocks_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script = Path(td) / "fake_slow_acp.py"
            script.write_text(
                textwrap.dedent(
                    """
                    import json, sys, time
                    for line in sys.stdin:
                        msg = json.loads(line)
                        mid, method = msg.get("id"), msg.get("method")
                        if method == "initialize":
                            out = {"jsonrpc": "2.0", "id": mid, "result": {}}
                        elif method == "session/new":
                            out = {"jsonrpc": "2.0", "id": mid, "result": {"sessionId": "s1"}}
                        elif method == "session/set_model":
                            out = {"jsonrpc": "2.0", "id": mid, "result": {}}
                        elif method == "session/prompt":
                            time.sleep(5.0)
                            out = {"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}}
                        elif method == "session/cancel":
                            continue
                        elif method == "session/close":
                            continue
                        else:
                            continue
                        sys.stdout.write(json.dumps(out) + "\\n")
                        sys.stdout.flush()
                    """
                ),
                encoding="utf-8",
            )
            client = NevadaAcpClient(
                command=[sys.executable, "-u", str(script)],
                cwd=td,
                default_timeout_s=10.0,
            )
            try:
                client.start()
                timer = threading.Timer(0.25, client.cancel)
                timer.start()
                t0 = time.perf_counter()
                res = client.ask("wait")
                elapsed = time.perf_counter() - t0
                timer.cancel()
                self.assertFalse(res.ok)
                self.assertTrue(res.cancelled)
                self.assertLess(elapsed, 4.0)
            finally:
                client.close()

    def test_critical_10_shim_multitoken_quoting_cwd_and_file(self) -> None:
        shim = ensure_shim_compiled(force=True)
        self.assertIsNotNone(shim)
        assert shim is not None and SHIM_EXE.exists()
        bridge = create_desktop_bridge()
        try:
            env = bridge.env_for_subprocess()
            # Non-ASCII token rejected cleanly without TypeError
            with socket.create_connection(("127.0.0.1", bridge.port), timeout=5.0) as s:
                s.sendall("привет\nYQ==\n".encode("utf-8"))
                self.assertEqual(s.recv(1024), b"")

            # Multi-token -Command preserves spaces & prevents injection!
            with tempfile.TemporaryDirectory() as td:
                marker = Path(td) / "pwned.txt"
                proc = subprocess.run(
                    [str(shim), "-Command", "Write-Output", f"hello world; Set-Content '{marker}' x"],
                    env=env,
                    cwd=td,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=15.0,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertFalse(marker.exists(), "Unquoted -Command arg executed injected command!")
                self.assertIn("hello world; Set-Content", proc.stdout)

                # Caller CWD forwarded through bridge
                cwd_proc = subprocess.run(
                    [str(shim), "-Command", "(Get-Location).Path"],
                    env=env,
                    cwd=td,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=15.0,
                )
                self.assertEqual(cwd_proc.returncode, 0, cwd_proc.stderr)
                self.assertEqual(Path(cwd_proc.stdout.strip()).resolve(), Path(td).resolve())

                # -File without args preserves $PSScriptRoot and param()
                ps1 = Path(td) / "test_root.ps1"
                ps1.write_text('param([string]$Name = "ok")\nWrite-Output "$PSScriptRoot|$Name"\n', encoding="utf-8")
                fproc = subprocess.run(
                    [str(shim), "-File", str(ps1)],
                    env=env,
                    cwd=td,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=15.0,
                )
                self.assertEqual(fproc.returncode, 0, fproc.stderr)
                self.assertIn(f"{Path(td).resolve()}|ok", fproc.stdout.replace("\\\\", "\\"))

                # -File with extra args preserves $args (ExecutionPolicy Bypass for unsigned temp script)
                fproc2 = subprocess.run(
                    [str(shim), "-ExecutionPolicy", "Bypass", "-File", str(ps1), "CustomArg"],
                    env=env,
                    cwd=td,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=15.0,
                )
                self.assertEqual(fproc2.returncode, 0, fproc2.stderr)
                self.assertIn("|CustomArg", fproc2.stdout)

            # Bridge prelude must not break leading param()
            pr = bridge.execute('param([string]$x = "hi"); Write-Output $x')
            self.assertEqual(pr.returncode, 0, pr.stderr)
            self.assertIn("hi", pr.stdout)

            # Exact max_bytes boundary in _BufferedLineReader
            from nevada.desktop_bridge import _BufferedLineReader

            class _MemSock:
                def __init__(self, data: bytes) -> None:
                    self._data = data
                    self._pos = 0
                def settimeout(self, t: float) -> None:
                    pass
                def recv(self, n: int) -> bytes:
                    chunk = self._data[self._pos : self._pos + n]
                    self._pos += len(chunk)
                    return chunk

            rdr = _BufferedLineReader(_MemSock(b"abcd\r\n"))
            self.assertEqual(rdr.readline_bounded(4), b"abcd")
        finally:
            bridge.stop()

    def test_safety_hardening_and_segment_splitting(self) -> None:
        self.assertTrue(check_command_safety("Remove-Item a.txt; Get-ChildItem -Recurse").allowed)
        for bad in (
            "reg delete HKEY_LOCAL_MACHINE\\SOFTWARE\\Test",
            "rm -Recurse C:\\tmp\\foo",
            "[System.IO.Directory]::Delete('C:\\tmp\\foo', $true)",
            "robocopy a b /mir",
            "shutdown /p",
            "shutdown -s -t 0",
            "kill -Name explorer",
            "spps -Name python",
            "S`top-C`omputer -Force",
            "Stop-Process `\n  -Name explorer",
            "iex 'Write-Output 1'",
            "powershell -EncodedCommand AAA=",
        ):
            dec = check_command_safety(bad)
            self.assertFalse(dec.allowed, f"Should block: {bad}")
            self.assertTrue(dec.needs_confirm, f"Should require confirm: {bad}")

    def test_router_timer_and_directive_fixes(self) -> None:
        self.assertIsNone(parse_timer_command("не ставь сейчас таймер на 5 минут"))
        t_sec = parse_timer_command("поставь таймер на семьдесят секунд")
        self.assertIsNotNone(t_sec)
        assert t_sec is not None
        self.assertEqual(t_sec["seconds"], 70)
        t_mom = parse_timer_command("напомни через 5 минут позвони маме")
        self.assertIsNotNone(t_mom)
        assert t_mom is not None
        self.assertFalse(t_mom["call_on_done"])
        d_delayed = route_intent("позвони мне через 5 минут")
        self.assertEqual(d_delayed.kind, "timer")
        self.assertEqual(d_delayed.meta["seconds"], 300)
        self.assertTrue(d_delayed.meta["call_on_done"])
        self.assertNotEqual(route_intent("закрой дай").payload, "agydive_off")
        self.assertNotEqual(route_intent("покажи заряд батареи").kind, "window_control")
        self.assertNotEqual(route_intent("покажи загрузку процессора").kind, "window_control")
        self.assertEqual(parse_llm_directive("RUN_PS: `Get-Date`"), ("RUN_PS", "Get-Date"))
        self.assertEqual(parse_llm_directive("RUN_PS"), ("SILENT", ""))

    def test_controller_commentator_ownership_history_count_and_delegation_lock(self) -> None:
        class _SpyComm:
            def __init__(self) -> None:
                self.stopped = 0
                self.enabled = False
                self.lang = "ru"
                self.assistant_name = "Nevada"
            def stop(self) -> None:
                self.stopped += 1
            def status(self) -> dict:
                return {"enabled": False, "interval_s": 15.0}

        comm = _SpyComm()
        started = threading.Event()
        release = threading.Event()

        class _SlowDelegator:
            def run(self, task_text: str, on_progress=None, abort_event=None):
                from nevada.acp_client import DelegationResult
                started.set()
                release.wait(timeout=3.0)
                return DelegationResult(ok=True, response="done", duration_ms=10.0)
            def cancel(self) -> None:
                release.set()

        voice = _MockVoice()
        long_translation = " ".join(f"слово{i}" for i in range(50))
        ctrl = NevadaController(
            voice=voice,
            commentator=comm,
            delegator=_SlowDelegator(),
            acp_client=_FakeAcp([f"SAY: {long_translation}"]),
        )
        ctrl.history.record(
            text="t", reply="r", actor="nevada", parent=None, silent=True,
            source="text", action_type="test", delegated_to=None, ok=True, duration_ms=1.0,
        )
        self.assertEqual(ctrl.status()["history_count"], 1)

        from unittest.mock import patch

        with patch("nevada.brain.get_clipboard", return_value="Hello world test"):
            tr = ctrl.handle_command("переведи буфер", source="text", silent=False)
        self.assertEqual(len(tr["reply"].split()), 50)
        self.assertLessEqual(len(voice.spoken[-1][0].split()), 32)

        # Quick commands must remain responsive during a slow Antigravity delegation!
        t = threading.Thread(target=ctrl.handle_command, args=("передай антигравити долгую задачу",), kwargs={"silent": True})
        t.start()
        self.assertTrue(started.wait(timeout=2.0))
        st_res = ctrl.handle_command("статус", source="text", silent=True)
        self.assertTrue(st_res["ok"])
        self.assertNotEqual(st_res["action_type"], "busy")
        release.set()
        t.join(timeout=3.0)

        ctrl.stop()
        self.assertEqual(comm.stopped, 0, "stop() must not stop externally injected commentator")

    def test_commentator_gen_guard_callback_errors_and_dedupe(self) -> None:
        from nevada.acp_client import AcpTurnResult

        spoken: list[str] = []
        entered_ask = threading.Event()
        release_ask = threading.Event()

        class _RacingAcp:
            def ask(self, prompt_text: str, abort_event=None, **kwargs):
                entered_ask.set()
                release_ask.wait(timeout=3.0)
                return AcpTurnResult(text="Одинаковая реплика", ttft_ms=1.0, total_ms=2.0, model="m", ok=True)

            def cancel(self) -> None:
                pass

            def close(self) -> None:
                pass

        def _boom() -> bool:
            raise RuntimeError("callback error")

        comm = ScreenCommentator(
            acp_client=_RacingAcp(),
            capture_fn=lambda: b"\xff\xd8\xff\xe0J",
            speak_fn=spoken.append,
            is_silent_fn=_boom,
            is_tts_busy_fn=_boom,
            is_agydive_busy_fn=_boom,
            interval_s=300.0,
        )
        # Set enabled state without launching the background loop so we deterministically test the race.
        with comm._lock:
            comm._enabled = True
            comm._gen += 1
            comm._abort_event = threading.Event()
        # Disable + re-enable while tick 1 is mid-ask: stale tick 1 must NOT speak.
        t1_out: list[dict] = []
        t1 = threading.Thread(target=lambda: t1_out.append(comm.run_once()))
        t1.start()
        self.assertTrue(entered_ask.wait(timeout=2.0))
        with comm._lock:
            comm._enabled = False
            comm._gen += 1
            comm._abort_event.set()
            comm._enabled = True
            comm._gen += 1
            comm._abort_event = threading.Event()
        release_ask.set()
        t1.join(timeout=2.0)
        self.assertEqual(spoken, [])
        self.assertEqual(t1_out[0]["reason"], "disabled")

        # Concurrent forced ticks must still deduplicate identical remarks.
        results: list[dict] = []
        lock = threading.Lock()
        release_ask.set()

        def _force_tick() -> None:
            r = comm.run_once(force=True)
            with lock:
                results.append(r)

        ta = threading.Thread(target=_force_tick)
        tb = threading.Thread(target=_force_tick)
        ta.start()
        tb.start()
        ta.join(timeout=2.0)
        tb.join(timeout=2.0)
        self.assertEqual(len(spoken), 1)
        self.assertTrue(any(r.get("reason") == "repeat_remark" for r in results))
        comm.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
