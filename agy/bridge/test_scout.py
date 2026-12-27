"""Offline AgyScout tests, including a real two-client WebSocket round trip."""

import asyncio
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import websockets

from bridge import test_bridge
from bridge.agy_runner import AgyResult, list_agy_models
from bridge.scout import AgyScout, excerpt, github_snapshot
from core.config import ProjectAgyConfig
from core.updater import is_newer


def answer(**data):
    result = AgyResult(json.dumps(data), "", [], 0)
    return SimpleNamespace(wait=AsyncMock(return_value=result), abort=Mock())


class ScoutTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = dict(repo="a/b", lang="en", token="not-for-the-model", exe="",
                        primary="gemini-4-neon-low", deep="gemini-4-neon-xhigh", high=True)
        self.deliver = AsyncMock()
        self.scout = self.make()

    def make(self):
        return AgyScout(self.root, lambda: self.cfg, lambda: [], self.deliver, AsyncMock())

    async def test_deep_pass_cooldown_and_storm(self):
        with patch("bridge.scout.run_agy_prompt", side_effect=[
            answer(escalate=True), answer(message="deep"), answer(message="normal", escalate=True),
            answer(message="storm", escalate=True)
        ]) as run:
            self.assertEqual((await self.scout.think("chat", "one"))["message"], "deep")
            self.assertEqual((await self.make().think("chat", "two"))["message"], "normal")
            self.cfg["high"] = False
            self.scout.state["highAt"] = 0
            self.assertEqual((await self.scout.think("chat", "three"))["message"], "storm")
            self.assertEqual([c.kwargs["model"] for c in run.call_args_list],
                             [self.cfg["primary"], self.cfg["deep"], self.cfg["primary"], self.cfg["primary"]])
            for call in run.call_args_list:
                self.assertNotIn(self.cfg["token"], call.kwargs["prompt"])
                self.assertTrue(call.kwargs["sandbox"])
                self.assertFalse(call.kwargs["allow_pc_commands"])

    async def test_task_checkpoint_resume_stop_and_finish(self):
        s = self.scout
        await s.submit("/task monitor #2")
        k = next(iter(s.tasks))
        s.think = AsyncMock(return_value={"progress": "seen #2", "done": False, "waitMinutes": -9})
        await s.step(k, "task", {})
        restored = self.make()
        self.assertEqual(restored.tasks[k]["progress"], "seen #2")
        self.assertGreater(restored.tasks[k]["due"], time.time() + 290)
        await restored.submit("/stop " + k)
        self.assertFalse(self.make().tasks)
        await restored.submit("/task report")
        k = next(iter(restored.tasks))
        restored.think = AsyncMock(return_value={"message": "report ready", "done": True})
        await restored.step(k, "task", {})
        self.assertFalse(self.make().tasks)
        self.assertIn("report ready", self.make().history[-1]["text"])

    async def test_offline_retry_preserves_progress(self):
        await self.scout.submit("/task monitor")
        k = next(iter(self.scout.tasks))
        self.scout.think = AsyncMock(side_effect=TimeoutError)
        with self.assertLogs("bridge.scout", "WARNING"):
            await self.scout.step(k, "task", {})
            await self.scout.step(k, "task", {})
        self.assertEqual(self.make().tasks[k]["failures"], 2)
        self.assertEqual(sum("retry" in m["text"] for m in self.scout.history), 1)

    async def test_proactive_dedup_and_shutdown(self):
        s = self.scout
        s.think = AsyncMock(return_value={"message": "look at issue 2"})
        with patch("bridge.scout.github_snapshot", return_value={"repo": "a/b"}):
            s.start()
            for _ in range(100):
                if s.history:
                    break
                await asyncio.sleep(.01)
            await s.close()
            self.assertEqual(s.history[-1]["text"], "look at issue 2")
            s.state["suggestedAt"] = 0
            s.start()
            await asyncio.sleep(.08)
            await s.close()
            s.think.assert_awaited_once()
            self.assertFalse(s.worker)

    def test_api_context_is_bounded(self):
        commits = [{"sha": "a"*40, "commit": {"message": "subject\nprivate body"}}]
        issues = [{"number": 2, "state": "open", "updated_at": "today", "title": "fix", "body": "private body"}]
        def response(rows):
            from io import BytesIO
            return BytesIO(json.dumps(rows).encode())
        with patch("urllib.request.urlopen", side_effect=[response(commits), response(issues)]):
            data = github_snapshot("a/b", "secret-value")
            self.assertNotIn("private body", str(data))
            self.assertNotIn("secret-value", str(data))
        self.assertEqual(excerpt("password=abc"), "[redacted]")

    def test_older_watched_issue_in_context(self):
        from io import BytesIO
        older = dict(number=123, state="closed", updated_at="today", title="finished")
        responses = [BytesIO(b"[]"), BytesIO(b"[]"), BytesIO(json.dumps(older).encode())]
        with patch("urllib.request.urlopen", side_effect=responses) as http:
            snapshot = github_snapshot("a/b", "local", [123])
        self.assertTrue(http.call_args.args[0].full_url.endswith("/issues/123"))
        self.assertEqual(snapshot["issuesAndPRs"][0][2], "closed")

    def test_model_catalog_persistence_and_versions(self):
        with patch("bridge.agy_runner.subprocess.run", return_value=SimpleNamespace(
                stdout="gemini-4-neon-medium\tGemini Neon (Medium)\nother\tOther\n")):
            models = list_agy_models()
        self.assertEqual(models[0]["name"], "Gemini Neon")
        self.assertEqual(models[0]["effort"], "medium")
        self.assertEqual(models[1]["effort"], "")
        path = self.root / "cfg.json"
        c = ProjectAgyConfig(_config_path=path)
        self.assertFalse(c.modules["agyScout"])
        c.update({"modules": {"agyScout": True}, "diveModel": "gemini-4-neon-medium",
                  "diveDeepModel": "gemini-4-neon-xhigh", "scoutModel": "gemini-4-carbon-low"})
        loaded = ProjectAgyConfig(_config_path=path)
        loaded.reload(False)
        self.assertTrue(loaded.modules["agyScout"])
        self.assertEqual(loaded.diveModel, "gemini-4-neon-medium")
        loaded.apply_edition_profile("agystorm")
        self.assertEqual(loaded.scoutModel, "gemini-4-carbon-low")
        self.assertNotIn("xhigh", loaded.diveDeepModel)
        self.assertTrue(is_newer("2.4.0", "2.4.0beta1"))
        self.assertTrue(is_newer("2.4.0beta2", "2.4.0beta1"))
        self.assertFalse(is_newer("2.4.0beta1", "2.4.0"))


class BridgeRoundTrip(unittest.TestCase):
    PORT = 18769
    setUp = test_bridge.TestBridgeIntegration.setUp
    tearDown = test_bridge.TestBridgeIntegration.tearDown
    _req = test_bridge.TestBridgeIntegration._req

    def test_models_hot_apply(self):
        self.nevada.set_models = Mock()
        self.agydive.set_models = Mock()
        self.srv._apply_config_patch({"voiceModel": "quick-low", "chatModel": "chat-medium",
                                     "fallbackModel": "quick-high", "diveModel": "dive-low",
                                     "diveDeepModel": "dive-xhigh", "scoutModel": "scout-high",
                                     "callModel": "call-low"})
        self.nevada.set_models.assert_called_once_with("quick-low", "quick-high", "chat-medium")
        self.agydive.set_models.assert_called_once_with("dive-low", "dive-xhigh")
        self.assertEqual(self.srv._scout_config()["primary"], "scout-high")
        self.assertEqual(self.srv._config_summary()["callModel"], "call-low")

    def test_scout_ws_and_delivery(self):
        url = f"ws://127.0.0.1:{self.PORT}/ws?token={self.token}&client="
        async def receive(ws, kind):
            async with asyncio.timeout(5):
                while True:
                    event = json.loads(await ws.recv())
                    if event["type"] == kind:
                        return event

        async def clients():
            async with websockets.connect(url+"dashboard") as hub, websockets.connect(url+"android") as phone:
                await receive(hub, "welcome")
                await receive(phone, "welcome")
                for src in (hub, phone):
                    await src.send(json.dumps(dict(type="chat_send", target="agyscout", text="hi")))
                    for role in ("user", "agent"):
                        a = (await receive(hub, "chat_message"))["message"]
                        b = (await receive(phone, "chat_message"))["message"]
                        self.assertEqual(a["id"], b["id"])
                        self.assertEqual(a["role"], role)
                        self.assertEqual(a["actor"], "agyscout")
                self.assertEqual(self.srv.storage.get_history()["messages"], [])
                self.assertFalse(self.srv.storage.get_pending())
            async with websockets.connect(url+"dashboard") as hub:
                self.assertEqual(len((await receive(hub, "welcome"))["history"]), 4)
                await hub.send(json.dumps(dict(type="chat_send", target="agyscout", text="/tasks")))
                await receive(hub, "chat_message")
                await receive(hub, "chat_message")
                await receive(hub, "pending_queue_updated")

        with patch("bridge.scout.github_snapshot", return_value={}), \
                patch("bridge.scout.run_agy_prompt", side_effect=lambda **kw: answer(message="ok")), \
                patch("core.power_tools.pc_toast", return_value={"ok": True}) as toast, \
                patch("core.prompt_builder.default_gemini_md_path", return_value=Path(self.tmp.name)/"no.md"):
            self.assertFalse(self.srv.scout.worker)
            code, result = self._req("/api/modules", "POST", {"modules": {"agyScout": True}})
            self.assertEqual(code, 200)
            self.assertTrue(result["modules"]["agyScout"])
            asyncio.run(clients())
            self.assertEqual(len(self.srv.storage.get_pending()), 1)
            for _ in range(50):
                if toast.call_count == 3:
                    break
                time.sleep(.01)
            self.assertEqual(toast.call_count, 3)
            self._req("/api/history/clear", "POST", {})
            self.assertFalse(self.srv.scout.history)
            self.assertFalse(self.srv.storage.get_pending())
            self._req("/api/modules", "POST", {"modules": {"agyScout": False}})
            self.assertFalse(self.srv.scout.worker)
