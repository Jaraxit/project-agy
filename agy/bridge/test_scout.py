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

    def make(self, *, on_log=None, delegate_fn=None):
        return AgyScout(
            self.root,
            lambda: self.cfg,
            lambda: [],
            self.deliver,
            AsyncMock(),
            on_log=on_log,
            delegate_fn=delegate_fn,
        )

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
        with patch("urllib.request.urlopen", side_effect=[response(commits), response(issues)]) as http:
            data = github_snapshot("a/b", "secret-value")
            self.assertNotIn("private body", str(data))
            self.assertNotIn("secret-value", str(data))
            self.assertIsNotNone(http.call_args.kwargs.get("context"))
        self.assertEqual(excerpt("password=abc"), "[redacted]")

    async def test_empty_repo_scan_skips_and_logs(self):
        seen_logs = []
        async def _cap(entry):
            seen_logs.append(entry)
        self.cfg["repo"] = ""
        s = self.make(on_log=_cap)
        await s.scan()
        self.assertEqual(s.github_status, "No repo")
        self.assertTrue(s.path.exists())
        self.assertTrue(any(e["kind"] == "scan" and e["status"] == "warn" for e in seen_logs))
        self.assertEqual(self.make().audit_log[-1]["kind"], "scan")

    async def test_audit_log_redacts_secrets_and_persists(self):
        s = self.make()
        fake_tok = "gh" + "p_" + "0" * 24
        await s.record_log("scan", f"Fetched token={fake_tok}", detail="password=hunter2")
        restored = self.make()
        entry = restored.get_logs(5)[-1]
        self.assertEqual(entry["summary"], "[redacted]")
        self.assertEqual(entry["detail"], "[redacted]")

    async def test_delegation_requires_explicit_approval(self):
        ran = []
        async def _delegate(prompt, did, title):
            ran.append((did, title, prompt))
            return "patched successfully"
        s = self.make(delegate_fn=_delegate)
        s.think = AsyncMock(return_value={
            "message": "Found a typo",
            "done": False,
            "delegateProposal": {
                "title": "Fix typo",
                "prompt": "Fix README typo",
                "reason": "Requires file edit",
            },
        })
        await s.step("scan", "scan", "check")
        self.assertEqual(ran, [])
        self.assertEqual(s.pending_delegation_count(), 1)
        did = s.get_delegations()[0]["id"]
        # Declining another request must NEVER execute
        prop2 = await s.propose_delegation("Drop me", "Do nothing", reason="test")
        rej = await s.reject_delegation(prop2["id"], rejected_by="phone")
        self.assertTrue(rej["ok"])
        self.assertEqual(ran, [])
        # Approving executes exactly once; double-approve is blocked
        ok1 = await s.approve_delegation(did, approved_by="dashboard")
        self.assertTrue(ok1["ok"])
        ok2 = await s.approve_delegation(did, approved_by="dashboard")
        self.assertFalse(ok2["ok"])
        for _ in range(50):
            if s.get_delegations()[0]["status"] == "done":
                break
            await asyncio.sleep(0.01)
        self.assertEqual(len(ran), 1)
        self.assertEqual(ran[0][0], did)
        # /log and /delegate chat commands work cleanly
        await s.submit("/delegate Run full audit")
        await s.submit("/log")
        self.assertEqual(s.pending_delegation_count(), 1)
        await s.close()

    def test_resolve_github_token_git_credential_fallback(self):
        from core import updater
        fake_val = "gh" + "o_" + "x" * 24
        with patch.dict("os.environ", {"PROJECT_AGY_GITHUB_TOKEN": "", "GITHUB_TOKEN": "", "GH_TOKEN": ""}, clear=False), \
                patch("shutil.which", side_effect=lambda name: r"C:\Program Files\Git\cmd\git.exe" if name == "git" else None), \
                patch("core.updater.subprocess.run", return_value=SimpleNamespace(
                    returncode=0, stdout=f"protocol=https\nhost=github.com\nusername=u\npassword={fake_val}\n"
                )) as run_mock:
            tok, src = updater.resolve_github_token("")
            self.assertEqual(tok, fake_val)
            self.assertEqual(src, "git_credential")
            self.assertIn("credential", run_mock.call_args.args[0])
            self.assertEqual(run_mock.call_args.kwargs["env"]["GIT_TERMINAL_PROMPT"], "0")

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
                patch("bridge.scout.AgyScout.scan_pc", new_callable=AsyncMock), \
                patch("bridge.scout.AgyScout.scan_news", new_callable=AsyncMock), \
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

    def test_scout_log_and_approval_round_trip(self):
        url = f"ws://127.0.0.1:{self.PORT}/ws?token={self.token}&client="

        async def receive(ws, kind):
            async with asyncio.timeout(5):
                while True:
                    event = json.loads(await ws.recv())
                    if event["type"] == kind:
                        return event

        async def run_ws():
            async with websockets.connect(url + "dashboard") as hub, websockets.connect(url + "android") as phone:
                w_hub = await receive(hub, "welcome")
                await receive(phone, "welcome")
                self.assertIn("logs", w_hub["scout"])
                self.assertIn("delegations", w_hub["scout"])
                await hub.send(json.dumps(dict(type="chat_send", target="agyscout", text="/delegate Fix issue")))
                log_ev = await receive(hub, "scout_log")
                self.assertEqual(log_ev["entry"]["kind"], "delegate")
                st = await receive(phone, "scout_status")
                self.assertEqual(st["pendingDelegations"], 1)
                did = st["delegations"][0]["id"]
                await phone.send(json.dumps(dict(type="scout_delegation_decision", id=did, decision="approve")))
                for _ in range(50):
                    if any(d["id"] == did and d["status"] == "done" for d in self.srv.scout.get_delegations()):
                        break
                    await asyncio.sleep(0.02)

        with patch("bridge.scout.github_snapshot", return_value={}), \
                patch("bridge.server.run_agy_prompt", side_effect=lambda **kw: answer(message="done-by-agy")) as run_agy, \
                patch("core.power_tools.pc_toast", return_value={"ok": True}), \
                patch("core.prompt_builder.default_gemini_md_path", return_value=Path(self.tmp.name) / "no.md"):
            self._req("/api/modules", "POST", {"modules": {"agyScout": True}})
            asyncio.run(run_ws())
            code, data = self._req("/api/scout/log?limit=50")
            self.assertEqual(code, 200)
            self.assertTrue(data["ok"])
            self.assertTrue(any(e["kind"] == "delegate" for e in data["logs"]))
            self.assertEqual(run_agy.call_count, 1)
            # REST reject flow
            prop = asyncio.run(self.srv.scout.propose_delegation("Skip", "Never run", reason="unit"))
            code2, rej = self._req(f"/api/scout/delegations/{prop['id']}/reject", "POST", {"by": "hub"})
            self.assertEqual(code2, 200)
            self.assertEqual(rej["status"], "rejected")
            self.assertEqual(run_agy.call_count, 1)
            self._req("/api/modules", "POST", {"modules": {"agyScout": False}})

    def test_scout_activity_and_monitoring_levels(self):
        self.srv._apply_config_patch({"scoutActivityLevel": "low", "scoutMonitoringPower": "high"})
        sc = self.srv._scout_config()
        self.assertEqual(sc["activityLevel"], "low")
        self.assertEqual(sc["monitoringPower"], "high")
        st = self.srv.scout.status()
        self.assertEqual(st["scanSeconds"], 60)
        self.assertEqual(st["suggestSeconds"], 7200)
        # Invalid level values are safely ignored
        self.srv._apply_config_patch({"scoutActivityLevel": "turbo", "scoutMonitoringPower": "extreme"})
        self.assertEqual(self.srv._scout_config()["activityLevel"], "low")
        self.assertEqual(self.srv._scout_config()["monitoringPower"], "high")
        # Independent behavior: monitoring=high analyzes, activity=low suppresses proactive push
        async def check_suppress():
            s = AgyScout(
                Path(self.tmp.name) / "sc_lvl",
                lambda: {
                    "repo": "a/b", "lang": "en", "token": "", "exe": "",
                    "primary": "m1", "deep": "m2", "high": False,
                    "activityLevel": "low", "monitoringPower": "high",
                },
                lambda: [],
                AsyncMock(),
                AsyncMock(),
            )
            s.state["suggestedAt"] = time.time()
            s.think = AsyncMock(return_value={"message": "minor note", "done": False})
            await s.step("scan", "scan", "check")
            self.assertFalse(s.history)
            self.assertTrue(any(e["kind"] == "skip" and "activity=low" in e["summary"] for e in s.audit_log))
            # Raising activity to high sends proactive note promptly
            s.config = lambda: {
                "repo": "a/b", "lang": "en", "token": "", "exe": "",
                "primary": "m1", "deep": "m2", "high": False,
                "activityLevel": "high", "monitoringPower": "low",
            }
            s.state["suggestedAt"] = time.time() - 700
            s.think = AsyncMock(return_value={"message": "new note", "done": False})
            await s.step("scan", "scan", "check")
            self.assertEqual(s.history[-1]["text"], "new note")
        asyncio.run(check_suppress())

    def test_pc_scanners_and_opt_in_topics(self):
        from io import BytesIO
        from bridge import scout_scanners as scanners
        async def _run():
            # Storage scanner measures temp/downloads read-only without touching files
            fake_home = Path(self.tmp.name) / "home"
            dl = fake_home / "Downloads"
            dl.mkdir(parents=True)
            big = dl / "installer.bin"
            big.write_bytes(b"x" * (12 * 1024 * 1024))
            stor = scanners.scan_storage_hotspots(home=fake_home, budget_seconds=2.0)
            self.assertTrue(any(h["kind"] == "downloads" for h in stor["hotspots"]))
            self.assertTrue(big.exists())
            env = scanners.scan_environment_signals(home=fake_home)
            self.assertIn("installer.bin", env["recentDownloads"])

            # RSS fetcher strictly ignores proposed and muted topics
            rss = b"""<rss><channel><item><title>Sample update</title><link>https://example.com/1</link><pubDate>Sun, 27 Dec 2026 10:00:00 GMT</pubDate><source>Example</source></item></channel></rss>"""
            called_urls = []
            def fake_open(req, timeout=10, context=None):
                called_urls.append(req.full_url)
                return BytesIO(rss)
            topics = [
                {"id": "1", "name": "Pending Topic", "query": "pending", "status": "proposed"},
                {"id": "2", "name": "Muted Topic", "query": "muted", "status": "muted"},
                {"id": "3", "name": "Approved Topic", "query": "python release", "status": "approved"},
            ]
            res = scanners.fetch_topic_updates(topics, lang="en", urlopen_fn=fake_open)
            self.assertEqual(len(res), 1)
            self.assertEqual(len(called_urls), 1)
            self.assertIn("python+release", called_urls[0])
            self.assertEqual(res[0]["items"][0]["title"], "Sample update")

            # Scout proposes topic -> waits for consent -> approves -> fetches & deduplicates
            s = AgyScout(
                Path(self.tmp.name) / "sc_topics",
                lambda: {
                    "repo": "", "lang": "en", "token": "", "exe": "",
                    "primary": "m1", "deep": "m2", "high": False,
                    "pcScanEnabled": True, "newsEnabled": True,
                },
                lambda: [],
                AsyncMock(),
                AsyncMock(),
            )
            s.think = AsyncMock(return_value={
                "message": "Found storage note",
                "done": False,
                "topicProposals": [{"name": "Test Topic", "query": "test topic", "reason": "Seen in workspace"}],
            })
            await s.step("scan", "scan", "check")
            self.assertEqual(s.pending_topic_count(), 1)
            tid = s.get_topics()[0]["id"]
            with patch("bridge.scout_scanners.fetch_topic_updates") as fetch_mock:
                await s.scan_news()
                fetch_mock.assert_not_called()
            await s.set_topic_status(tid, "approve", by="dashboard")
            self.assertEqual(s.pending_topic_count(), 0)
            with patch("bridge.scout_scanners.fetch_topic_updates", return_value=[{
                "topicId": tid, "topicName": "Test Topic", "status": "ok",
                "items": [{"id": "abc1", "title": "Headline 1", "publisher": "Pub", "publishedAt": "", "url": "https://example.com"}],
            }]):
                await s.scan_news()
                self.assertEqual(s.news_digest[0]["newCount"], 1)
                await s.scan_news()
                self.assertEqual(s.news_digest[0]["newCount"], 0)
        asyncio.run(_run())
        # REST topics + scan endpoints
        code, tlist = self._req("/api/scout/topics")
        self.assertEqual(code, 200)
        self.assertTrue(tlist["ok"])
        code2, added = self._req("/api/scout/topics", "POST", {"name": "Custom Topic"})
        self.assertEqual(code2, 200)
        ctid = added["topic"]["id"]
        code3, muted = self._req(f"/api/scout/topics/{ctid}", "POST", {"action": "mute"})
        self.assertEqual(code3, 200)
        self.assertEqual(muted["status"], "muted")
        self._req("/api/modules", "POST", {"modules": {"agyScout": True}})
        code4, sc_res = self._req("/api/scout/scan", "POST", {})
        self.assertEqual(code4, 200)
        self.assertTrue(sc_res["ok"])
        self._req("/api/modules", "POST", {"modules": {"agyScout": False}})
