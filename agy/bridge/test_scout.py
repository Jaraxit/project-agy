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
            for _ in range(500):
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

    async def test_idle_long_task_scope(self):
        delegate = AsyncMock(return_value="OK")
        s = self.make(delegate_fn=delegate)
        await s.submit("/task old")
        old = next(iter(s.tasks))
        self.cfg["idleDelegationEnabled"] = True
        await s.submit("/task new")
        new = next(k for k in s.tasks if k != old)
        with patch("bridge.scout.desktop_idle", return_value=False):
            self.assertEqual(s._due_tasks(100), [(0, old), (110, new)])
        with patch("bridge.scout.desktop_idle", return_value=True):
            self.assertEqual(dict((k, d) for d, k in s._due_tasks(100))[new], 0)
            s.think = AsyncMock(side_effect=[
                {"done": False, "delegateProposal": {"prompt": "old step"}},
                {"done": False, "delegateProposal": {"prompt": "new step"}},
                {"message": "finished"},
            ])
            await s.step(old, "task", {})
            self.assertEqual(s.delegations[0]["status"], "pending")
            await s.step(new, "task", {})
            await asyncio.gather(*s._delegate_tasks)
            delegate.assert_awaited_once()
            self.assertEqual(s.delegations[-1]["decidedBy"], "idle_policy")
            self.assertEqual(s.delegations[-1]["userGoal"], "new")
            self.cfg["idleDelegationEnabled"] = False
            await s.propose_delegation("later", "later", idle_task=s.tasks[new])
            self.assertEqual(s.delegations[-1]["status"], "pending")

    async def test_idle_interrupt(self):
        from bridge.server import BridgeServer
        bridge = Mock(config={}, broadcast_all=AsyncMock())
        bridge.scout._find_delegation.return_value = {"decidedBy": "idle_policy", "userGoal": "test"}
        bridge.scout.config.return_value = {"idleDelegationEnabled": True}
        bridge.agydive.is_busy.side_effect = [False, True]
        job = Mock(task=asyncio.get_running_loop().create_future())
        job.abort.side_effect = job.task.cancel
        with patch("agydive.engine.input_ctl.UserOverrideGuard") as factory, \
                patch("bridge.server.desktop_idle", return_value=True), \
                patch("bridge.server.run_agy_prompt", return_value=job):
            factory.return_value.is_overridden = True
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                await BridgeServer._scout_delegate_to_antigravity(bridge, "test", "id", "title")
            job.abort.assert_called_once()
            factory.return_value.stop.assert_called_once()
            bridge.agydive.cancel.assert_called_once_with("scout_idle_interrupted")

    async def test_stop_cancels_linked_running_and_pending_delegations(self):
        started = asyncio.Event()
        stopped = asyncio.Event()
        async def delegate(*args):
            started.set()
            try:
                await asyncio.Future()
            finally:
                stopped.set()
        s = self.make(delegate_fn=delegate)
        self.cfg["idleDelegationEnabled"] = True
        await s.submit("/task parent")
        key = next(iter(s.tasks))
        with patch("bridge.scout.desktop_idle", return_value=True):
            running = await s.propose_delegation("run", "run", task_id=key, idle_task=s.tasks[key])
            await asyncio.wait_for(started.wait(), 2)
            pending = await s.propose_delegation("next", "next", task_id=key)
            unrelated = await s.propose_delegation("other", "other")
            await s.submit("/stop " + key)
        self.assertTrue(stopped.is_set())
        self.assertEqual(running["status"], "cancelled")
        self.assertEqual(pending["status"], "cancelled")
        self.assertEqual(unrelated["status"], "pending")
        self.assertFalse((await s.approve_delegation(pending["id"]))["ok"])
        self.assertFalse(self.make().tasks)

    async def test_stop_during_approval_prevents_late_dispatch(self):
        delegate = AsyncMock(return_value="unexpected")
        s = self.make(delegate_fn=delegate)
        await s.submit("/task parent")
        key = next(iter(s.tasks))
        rec = await s.propose_delegation("work", "work", task_id=key)
        publishing = asyncio.Event()
        release = asyncio.Event()
        original = s.publish
        async def hold_once(status):
            if not publishing.is_set():
                publishing.set()
                await release.wait()
            await original(status)
        s.publish = hold_once
        approval = asyncio.create_task(s.approve_delegation(rec["id"]))
        await asyncio.wait_for(publishing.wait(), 2)
        await s.submit("/stop " + key)
        release.set()
        self.assertFalse((await approval)["ok"])
        delegate.assert_not_awaited()

    async def test_finished_task_does_not_dispatch_stale_proposal(self):
        delegate = AsyncMock(return_value="unexpected")
        s = self.make(delegate_fn=delegate)
        self.cfg["idleDelegationEnabled"] = True
        await s.submit("/task parent")
        key = next(iter(s.tasks))
        s.think = AsyncMock(return_value={"done": True, "message": "done",
                                         "delegateProposal": {"prompt": "not needed"}})
        with patch("bridge.scout.desktop_idle", return_value=True):
            await s.step(key, "task", {})
        self.assertFalse(s.delegations)
        delegate.assert_not_awaited()

    async def test_delegation_result_delivered_once_and_restart_recovers(self):
        s = self.make()
        result = {"id": "abc", "resultDelivered": False, "lastResultPayload": {"ok": True}}
        s.step = AsyncMock()
        await asyncio.gather(s._deliver_delegation_result(result), s._deliver_delegation_result(result))
        s.step.assert_awaited_once()
        self.assertTrue(result["resultDelivered"])
        s.delegations.append({"id": "stale", "status": "running"})
        s.save()
        reopened = self.make()
        self.assertEqual(reopened.delegations[-1]["status"], "error")
        self.assertIn("restart", reopened.delegations[-1]["result"])
        self.assertEqual(self.make().delegations[-1]["status"], "error")

    async def test_delegation_nonzero_exit_with_partial_output_is_error(self):
        from bridge.server import BridgeServer
        bridge = Mock(config={}, broadcast_all=AsyncMock())
        bridge.scout._find_delegation.return_value = {"decidedBy": "user"}
        job = Mock(wait=AsyncMock(return_value=AgyResult("partial output", "", [], 1)))
        with patch("bridge.server.run_agy_prompt", return_value=job):
            with self.assertRaisesRegex(RuntimeError, "exited with code 1"):
                await BridgeServer._scout_delegate_to_antigravity(bridge, "test", "id", "title")

    async def test_manual_delegation_cancellation_aborts_process(self):
        from bridge.server import BridgeServer
        bridge = Mock(config={}, broadcast_all=AsyncMock())
        bridge.scout._find_delegation.return_value = {"decidedBy": "user"}
        running = asyncio.get_running_loop().create_future()
        started = asyncio.Event()
        async def wait():
            started.set()
            return await running
        job = Mock(task=running, wait=wait, abort=Mock(side_effect=running.cancel))
        with patch("bridge.server.run_agy_prompt", return_value=job):
            runner = asyncio.create_task(BridgeServer._scout_delegate_to_antigravity(bridge, "test", "id", "title"))
            await asyncio.wait_for(started.wait(), 2)
            runner.cancel()
            await asyncio.gather(runner, return_exceptions=True)
            job.abort.assert_called_once()
            self.assertTrue(running.done())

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
        # Approving executes exactly once; double-approve is blocked; Antigravity replies to AgyScout (NOT raw to user!)
        s.think = AsyncMock(return_value={"message": "Scout summary after Antigravity fixed it.", "done": True})
        ok1 = await s.approve_delegation(did, approved_by="dashboard")
        self.assertTrue(ok1["ok"])
        ok2 = await s.approve_delegation(did, approved_by="dashboard")
        self.assertFalse(ok2["ok"])
        for _ in range(60):
            if s.get_delegations()[0]["status"] == "done" and any(c.args[0] == "delegation_result" for c in s.think.call_args_list):
                break
            await asyncio.sleep(0.01)
        self.assertEqual(len(ran), 1)
        self.assertEqual(ran[0][0], did)
        handoff_calls = [c for c in s.think.call_args_list if c.args[0] == "delegation_result"]
        self.assertEqual(len(handoff_calls), 1)
        self.assertEqual(handoff_calls[0].args[1]["antigravityResponse"], "patched successfully")
        self.assertFalse(any("Antigravity (done):" in m["text"] for m in s.history))
        self.assertTrue(any("Scout summary after Antigravity fixed it." in m["text"] for m in s.history))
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
                while log_ev["entry"]["kind"] != "delegate":
                    log_ev = await receive(hub, "scout_log")
                self.assertEqual(log_ev["entry"]["kind"], "delegate")
                st = await receive(phone, "scout_status")
                while st.get("pendingDelegations", 0) == 0:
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
                patch("bridge.scout.run_agy_prompt", side_effect=lambda **kw: answer(message="scout-summary-after-agy")), \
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

            # Scout proposes at most 1 quiet topic -> waits for consent -> cooldown blocks spam
            s = AgyScout(
                Path(self.tmp.name) / "sc_topics",
                lambda: {
                    "repo": "", "lang": "en", "token": "", "exe": "",
                    "primary": "m1", "deep": "m2", "high": False,
                    "pcScanEnabled": True, "newsEnabled": True, "activityLevel": "medium",
                },
                lambda: [],
                AsyncMock(),
                AsyncMock(),
            )
            s.think = AsyncMock(return_value={
                "message": "Found storage note",
                "done": False,
                "topicProposals": [
                    {"name": "Test Topic", "query": "test topic", "reason": "Seen in workspace"},
                    {"name": "Spam Second", "query": "spam second", "reason": "Should be ignored"},
                ],
            })
            await s.step("scan", "scan", "check")
            self.assertEqual(s.pending_topic_count(), 1)
            self.assertEqual(len(s.get_topics()), 1)
            self.assertIsNone(await s.propose_topic("Too Soon", query="too soon"))
            topic_msg = next(m for m in s.history if isinstance(m.get("action"), dict) and m["action"].get("type") == "topic")
            self.assertFalse(topic_msg["notify"])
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

    def test_connectors_masking_parsers_and_preference_memory(self):
        from io import BytesIO
        from datetime import datetime, timedelta, timezone
        from bridge import scout_connectors as conn_mod

        store = conn_mod.ConnectorStore(Path(self.tmp.name) / "sc_conns.json")
        # Add RSS, ICS, IMAP, Telegram, Discord and verify ALL secrets are masked
        rss_c = store.add("rss", "Tech Feed", {"url": "https://example.com/feed.xml"})
        ics_c = store.add("ics", "Work Cal", {"url": "https://cal.example.com/secret.ics"})
        imap_c = store.add("imap", "Mail", {"host": "imap.example.com", "username": "u@example.com", "password": "pw_secret_value"})
        tg_c = store.add("telegram", "MyTG", {"botToken": "123456:FAKE_TOKEN_XYZ", "chatId": "999"})
        dc_c = store.add("discord", "MyDC", {"webhookUrl": "https://discord.com/api/webhooks/1/SECRET_WH"})
        pub = json.dumps(store.list_public())
        for secret in ("pw_secret_value", "FAKE_TOKEN_XYZ", "SECRET_WH", "secret.ics"):
            self.assertNotIn(secret, pub)
        self.assertTrue(imap_c["config"]["passwordSet"])
        self.assertTrue(tg_c["config"]["botTokenSet"])
        self.assertTrue(dc_c["config"]["webhookSet"])
        self.assertTrue(ics_c["config"]["urlSet"])

        # Atom + ICS parsers + IMAP readonly headers-only
        soon = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y%m%dT%H%M%SZ")
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom Release</title><link href="https://example.com/r1"/><updated>2026-12-27T10:00:00Z</updated></entry></feed>"""
        ics = f"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Team Sync\r\nDTSTART:{soon}\r\nLOCATION:Meet\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n".encode("utf-8")
        def fake_open(req, timeout=10, context=None):
            return BytesIO(atom if "feed.xml" in req.full_url else ics)
        class FakeImap:
            def __init__(self, host, port, ssl_context=None): pass
            def login(self, u, p): pass
            def select(self, m, readonly=False):
                assert readonly is True
                return ("OK", [b"1"])
            def search(self, *a): return ("OK", [b"1"])
            def fetch(self, mid, spec):
                assert "BODY.PEEK[HEADER" in spec
                return ("OK", [(b"1", b"From: Boss <b@example.com>\r\nSubject: Report\r\nMessage-ID: <m1>\r\n\r\n")])
            def logout(self): pass
        digest = store.poll_readers(urlopen_fn=fake_open, imap_cls=FakeImap)
        by_type = {g["type"]: g for g in digest}
        self.assertEqual(by_type["rss"]["items"][0]["title"], "Atom Release")
        self.assertEqual(by_type["ics"]["items"][0]["title"], "Team Sync")
        self.assertEqual(by_type["imap"]["items"][0]["title"], "Report")
        # Outbound push via Telegram & Discord
        sent = []
        def fake_push(req, timeout=10, context=None):
            sent.append(req.full_url)
            return BytesIO(b"{}")
        push_res = store.broadcast_push("Hello", urlopen_fn=fake_push)
        self.assertEqual(len(push_res), 2)
        self.assertTrue(all(r["status"] == "ok" for r in push_res))
        self.assertTrue(store.toggle(rss_c["id"], False)["enabled"] is False)
        self.assertTrue(store.delete(rss_c["id"]))

        # REST connectors CRUD + masking
        code, created = self._req("/api/scout/connectors", "POST", {
            "type": "discord", "name": "Alerts", "config": {"webhookUrl": "https://discord.com/api/webhooks/99/NEVER_LEAK"}
        })
        self.assertEqual(code, 200)
        self.assertNotIn("NEVER_LEAK", json.dumps(created))
        cid = created["connector"]["id"]
        code_d, _ = self._req(f"/api/scout/connectors/{cid}", "DELETE")
        self.assertEqual(code_d, 200)

        # Shared preference memory integration
        async def check_mem():
            s = AgyScout(
                Path(self.tmp.name) / "sc_mem",
                lambda: {"repo": "", "lang": "en", "token": "", "exe": "", "primary": "m1", "deep": "m2", "high": False},
                lambda: [], AsyncMock(), AsyncMock(),
            )
            await s.submit("/remember Prefer concise morning summaries")
            prefs = s.context()["userPreferences"]
            self.assertTrue(any("concise morning summaries" in p["value"] for p in prefs))
            key = next(p["key"] for p in prefs if "concise morning" in p["value"])
            await s.submit(f"/forget {key}")
            self.assertFalse(any(p["key"] == key for p in s.context()["userPreferences"]))
        asyncio.run(check_mem())


class ScoutOmniscientReaderTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_config_screenshots_default_off(self):
        cfg = ProjectAgyConfig()
        self.assertFalse(cfg.scoutScreenshotsEnabled)
        self.assertFalse(cfg.modules["agyScout"])

    def test_read_only_guards_and_readers(self):
        import sqlite3
        from bridge.scout_reader import capture_screen_observation, execute_read_request

        # Disallowed / mutating actions blocked unconditionally
        for bad in (
            {"action": "write_file", "path": "x.txt"},
            {"action": "shell", "command": "whoami"},
            {"action": "reg_write", "path": "HKCU\\Software\\Test"},
            {"action": "adb_read", "subaction": "install"},
            {"action": "git_read", "subcommand": "commit"},
            {"action": "web_read", "url": "http://127.0.0.1:8765/api/config"},
            {"action": "web_read", "url": "http://169.254.169.254/latest/meta-data/"},
            {"action": "screen_capture"},
        ):
            res = execute_read_request(bad, screenshots_enabled=False)
            self.assertFalse(res["ok"], f"Expected blocked: {bad}")

        # Filesystem read with secret redaction & binary hash fallback
        txt = self.root / "sample.env"
        txt.write_text("PORT=8765\nAPI_KEY=sk-live-secret1234567890abcd\nhello=world\n", encoding="utf-8")
        r_txt = execute_read_request({"action": "fs_read", "path": str(txt), "startLine": 1, "endLine": 5})
        self.assertTrue(r_txt["ok"])
        self.assertFalse(r_txt["binary"])
        self.assertIn("PORT=8765", r_txt["content"])
        self.assertNotIn("sk-live-secret1234567890abcd", r_txt["content"])

        binf = self.root / "blob.bin"
        binf.write_bytes(b"\x00\x01\x02PNGDATA")
        r_bin = execute_read_request({"action": "fs_read", "path": str(binf)})
        self.assertTrue(r_bin["ok"])
        self.assertTrue(r_bin["binary"])
        self.assertTrue(r_bin["headSha256"])

        r_list = execute_read_request({"action": "fs_list", "path": str(self.root)})
        self.assertTrue(r_list["ok"])
        self.assertEqual(r_list["totalEntries"], 2)

        r_search = execute_read_request({"action": "fs_search", "path": str(self.root), "pattern": "*.env"})
        self.assertTrue(r_search["ok"])
        self.assertEqual(r_search["count"], 1)

        r_drives = execute_read_request({"action": "fs_drives"})
        self.assertTrue(r_drives["ok"])
        self.assertGreaterEqual(len(r_drives["drives"]), 1)

        # Read-only SQLite + write rejection + column redaction
        db = self.root / "test.db"
        con = sqlite3.connect(str(db))
        con.execute("CREATE TABLE notes (id INTEGER, body TEXT, api_token TEXT)")
        con.execute("INSERT INTO notes VALUES (1, 'hello', 'top-secret-value')")
        con.commit()
        con.close()

        r_tbl = execute_read_request({"action": "sqlite_read", "path": str(db), "table": "notes"})
        self.assertTrue(r_tbl["ok"])
        self.assertEqual(r_tbl["rows"][0]["body"], "hello")
        self.assertEqual(r_tbl["rows"][0]["api_token"], "[REDACTED]")

        for bad_sql in ("DELETE FROM notes", "SELECT 1; DROP TABLE notes", "UPDATE notes SET body='x'"):
            r_bad = execute_read_request({"action": "sqlite_read", "path": str(db), "sql": bad_sql})
            self.assertFalse(r_bad["ok"], f"Expected blocked SQL: {bad_sql}")

        # Registry read-only & env secret redaction
        r_reg = execute_read_request({"action": "reg_read", "path": r"HKCU\Environment"})
        self.assertTrue(r_reg["ok"])

        with patch.dict("os.environ", {"MY_TEST_API_KEY": "supersecret999"}):
            r_env = execute_read_request({"action": "env_vars", "query": "MY_TEST_API_KEY"})
            self.assertTrue(r_env["ok"])
            self.assertEqual(r_env["vars"]["MY_TEST_API_KEY"], "[REDACTED]")

        # Sensitive window privacy guard skips screenshot & OCR
        with patch("bridge.scout_reader._foreground_window_title", return_value="1Password - Vault"):
            obs, _ = capture_screen_observation(self.root / "screens", force=True)
            self.assertTrue(obs["ok"])
            self.assertTrue(obs["skipped"])
            self.assertEqual(obs["reason"], "sensitive_window")

    async def test_multi_round_read_requests_and_screenshot_toggle(self):
        sample = self.root / "notes.txt"
        sample.write_text("alpha=42\nbeta=99\n", encoding="utf-8")
        cfg = {
            "repo": "", "lang": "en", "token": "", "exe": "",
            "primary": "m1", "deep": "m2", "high": False,
            "screenshotsEnabled": False,
        }
        scout = AgyScout(
            self.root / "sc",
            lambda: cfg,
            lambda: [],
            AsyncMock(),
            AsyncMock(),
            agy_state_fn=lambda: {"phonesOnline": 1, "enabledModules": {"agyScout": True}},
        )

        # Screenshots disabled by default -> zero captures
        with patch("bridge.scout.capture_screen_observation") as cap_mock:
            await scout.scan_screen()
            cap_mock.assert_not_called()

        # Enable screenshots -> captures, detects error, and clear() wipes JPEGs
        cfg["screenshotsEnabled"] = True
        scout.screens_dir.mkdir(parents=True, exist_ok=True)
        (scout.screens_dir / "screen_1.jpg").write_bytes(b"fakejpg")
        with patch("bridge.scout.capture_screen_observation", return_value=(
            {
                "ok": True, "skipped": False, "ts": 123456, "window": "Terminal",
                "diff": 12.5, "hasError": True, "errorLines": ["Traceback (most recent call last):"],
                "ocr": "Traceback (most recent call last):", "imageFile": "screen_1.jpg",
            },
            None,
        )):
            await scout.scan_screen()
        self.assertEqual(len(scout.screen_observations), 1)
        self.assertTrue(scout.context()["screenObservations"][0]["hasError"])
        self.assertEqual(scout.status()["recentScreenErrors"], 1)
        await scout.clear()
        self.assertFalse(scout.screen_observations)
        self.assertFalse(list(scout.screens_dir.glob("screen_*.jpg")))

        # Multi-round readRequests on chat (queue popped ONLY after final answer!)
        await scout.submit("What is alpha in notes.txt and how many phones are online?")
        replies = [
            answer(
                message="",
                readRequests=[
                    {"action": "fs_read", "path": str(sample)},
                    {"action": "agy_state"},
                ],
            ),
            answer(message="alpha is 42 and 1 phone is online."),
        ]
        with patch("bridge.scout.run_agy_prompt", side_effect=replies) as run_mock:
            await scout.step("chat", "chat", scout.queue[0])
        self.assertEqual(run_mock.call_count, 2)
        self.assertEqual(len(scout.queue), 0)
        self.assertIn("alpha is 42", scout.history[-1]["text"])
        read_logs = [e for e in scout.get_logs(40) if e["kind"] == "read"]
        self.assertEqual(len(read_logs), 2)
        # Ensure read-only sandbox flags on BOTH rounds
        for call in run_mock.call_args_list:
            self.assertTrue(call.kwargs["sandbox"])
            self.assertFalse(call.kwargs["allow_pc_commands"])

