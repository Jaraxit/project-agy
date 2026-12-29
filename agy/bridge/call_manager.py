"""Call lifecycle, pending asks, persistent scheduled calls, offline queue & barge-in.

Fixes every outbound/interactive call reliability bug found in AgyPhone v1:
- Proper Cyrillic word boundaries (no JS ``\\b`` bug) for voice cancel & hangup.
- Progress timer sends soft ``call_status`` updates — NEVER mutes the Android mic
  with ``expectReply=False`` TTS during long PC tasks.
- Hangup after TTS waits for exact client ``call_audio_done`` ack (``utteranceId``)
  or computed RIFF WAV duration + 1.5s margin (max 30s), never hardcoded 3.5-5s.
- Persistent ``scheduled_calls``, ``background_tasks``, and ``pending_queue`` stored in
  ``data/tasks.json`` so restarts never lose callbacks or offline queued calls.
"""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import re
import time
import wave
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional

from .agy_runner import AgyJob, clean_text_for_speech
from .storage import BridgeStorage, make_id

LOG = logging.getLogger(__name__)
MAX_PENDING_UTTERANCES = 16


def normalize_tts_meta(raw_meta: Any, default_provider: str = "local_piper") -> tuple[str, str]:
    """Normalize VoiceEngine synthesize_wav_bytes metadata into ``(mime_type, provider_name)``."""
    meta = str(raw_meta or "")
    if meta and "/" in meta:
        return meta, default_provider
    return "audio/wav", (meta or default_provider)


def _format_call_chain(actor: str, *, parent: Optional[str] = None, silent: bool = False) -> str:
    try:
        from core.identity import format_chain_label
        return format_chain_label(actor, parent=parent, silent=silent)
    except Exception:
        lbl = f"{parent.upper()} → {actor.upper()}" if parent else ("AGYQUICKTASK" if (actor == "nevada" and silent) else actor.upper())
        if silent and "ТИХО" not in lbl and lbl != "AGYQUICKTASK":
            lbl = f"{lbl} (ТИХО)"
        return lbl


# Fixed Cyrillic-safe boundaries (JS \b only matches ASCII \w!)
CANCEL_RE = re.compile(
    r"(?<![А-Яа-яЁёA-Za-z0-9])"
    r"(?:"
    r"стоп|отмен[аиу]?|прекрати|сбрось\s+задачу"
    r"|хватит(?!\s+(?:ли|мне|нам|тебе|его|е[её]|их|этого|времени|места|денег|памяти|ресурсов|сил)\b)"
    r"|стой(?=\s*(?:$|[.!?,…;:]|\s+(?:погоди|подожди|остановись|стоп|хватит)))"
    r"|(?:^|[.!?,;:]\s*|(?:ну|ой|вс[её]|ладно|пожалуйста)\s+)(?:не\s+надо|забудь)(?!\s+ли\b)(?=\s*(?:$|[.!?,…;:]|\s+(?:это|об\s+этом|про\s+это|задачу|вс[её])))"
    r")"
    r"(?![А-Яа-яЁёA-Za-z0-9])",
    re.IGNORECASE,
)

HANGUP_RE = re.compile(
    r"^\s*(пока|до\s+свидания|вс[её]\s+пока|отбой|заверши\s+звонок|кладу\s+трубку)[.!?…\s]*$",
    re.IGNORECASE,
)


def is_cancel_phrase(text: str) -> bool:
    return bool(text and CANCEL_RE.search(text))


def is_hangup_phrase(text: str) -> bool:
    return bool(text and HANGUP_RE.match(text))


def compute_wav_duration_s(audio_bytes: Optional[bytes], default_text: str = "") -> float:
    """Compute exact WAV duration from header; fallback to ~13 chars/sec estimate."""
    if audio_bytes:
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate > 0 and frames > 0:
                    return max(0.3, min(frames / float(rate), 60.0))
        except Exception:
            pass
    # Fallback estimate for MP3 / empty audio
    if default_text:
        return max(1.2, min(len(default_text) / 13.0, 28.0))
    return 1.5


def _now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class PendingAsk:
    ask_id: str
    question: str
    created_at: int
    future: "asyncio.Future[Dict[str, Any]]"
    timer_handle: Optional[asyncio.TimerHandle] = None


@dataclass
class ActiveCall:
    call_id: str
    direction: str  # "agent_to_user" | "user_to_agent"
    state: str  # "ringing" | "active" | "ended"
    reason: str
    opening_message: str
    wait_for_answer: bool
    continue_conversation: bool
    actor: str = "antigravity"
    parent: Optional[str] = None
    silent: bool = False
    target: str = "antigravity"
    chain_label: Optional[str] = None
    started_at: int = field(default_factory=_now_ms)
    answered_at: Optional[int] = None
    transcript: List[Dict[str, Any]] = field(default_factory=list)
    ring_task: Optional["asyncio.Task[None]"] = None
    progress_task: Optional["asyncio.Task[None]"] = None
    hangup_task: Optional["asyncio.Task[None]"] = None
    hangup_utterance_id: Optional[str] = None
    last_status_label: str = ""
    current_job: Optional[AgyJob] = None
    busy_turn: bool = False
    wait_future: Optional["asyncio.Future[Dict[str, Any]]"] = None
    target_client_id: Optional[str] = None
    pending_utterances: Dict[str, "asyncio.Event"] = field(default_factory=dict)
    interrupted_utterances: set[str] = field(default_factory=set)

    def to_presence(self) -> Dict[str, Any]:
        return {
            "callId": self.call_id,
            "direction": self.direction,
            "state": self.state,
            "reason": self.reason,
            "actor": self.actor,
            "parent": self.parent,
            "silent": self.silent,
            "target": self.target,
            "startedAt": self.started_at,
        }


class CallManager:
    """Manages active call, pending ask, persistent callbacks, and offline queue."""

    def __init__(
        self,
        *,
        storage: BridgeStorage,
        broadcast_all: Callable[[Dict[str, Any]], Awaitable[None]],
        broadcast_phones: Callable[[Dict[str, Any]], Awaitable[None]],
        get_phones: Callable[[], List[Dict[str, Any]]],
        synthesize_fn: Callable[[str], Awaitable[tuple[bytes, str]]],
        on_presence_changed: Callable[[], Awaitable[None]],
        record_message_fn: Callable[..., Dict[str, Any]],
        send_to_client: Optional[Callable[[str, Dict[str, Any]], Awaitable[bool]]] = None,
    ) -> None:
        self.storage = storage
        self.broadcast_all = broadcast_all
        self.broadcast_phones = broadcast_phones
        self.get_phones = get_phones
        self.synthesize_fn = synthesize_fn
        self.on_presence_changed = on_presence_changed
        self.record_message = record_message_fn
        self.send_to_client = send_to_client

        self.active_call: Optional[ActiveCall] = None
        self.pending_ask: Optional[PendingAsk] = None
        self._scheduled_handles: Dict[str, "asyncio.Task[None]"] = {}
        self._bg_tasks: set["asyncio.Task[Any]"] = set()
        self._replay_lock = asyncio.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stopped = False

    def _track_task(self, coro: Awaitable[Any], *, name: str = "call-mgr") -> "asyncio.Task[Any]":
        task = asyncio.create_task(coro, name=name)  # type: ignore[arg-type]
        self._bg_tasks.add(task)

        def _done(t: "asyncio.Task[Any]") -> None:
            self._bg_tasks.discard(t)
            if not t.cancelled():
                exc = t.exception()
                if exc is not None:
                    LOG.warning("Background task %s failed: %s", name, exc)

        task.add_done_callback(_done)
        return task

    def restore_persistent_schedules(self) -> int:
        """Re-arm any scheduled calls that survived a process restart."""
        self._stopped = False
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            pass
        restored = 0
        now = time.time()
        for rec in self.storage.list_scheduled_calls():
            sid = rec.get("scheduleId")
            due_at = float(rec.get("dueAt", 0))
            if not sid or rec.get("status") in ("completed", "cancelled"):
                continue
            self._spawn_schedule_task(sid, max(1.0, due_at - now), rec)
            restored += 1
        return restored

    async def stop(self) -> None:
        self._stopped = True
        for task in list(self._scheduled_handles.values()):
            task.cancel()
        self._scheduled_handles.clear()
        for task in list(self._bg_tasks):
            task.cancel()
        self._bg_tasks.clear()
        if self.active_call is not None:
            await self.finalize_active_call("server_shutdown", "Сервер остановлен", abort_job=True)
        if self.pending_ask is not None:
            self.resolve_pending_ask_cancel("server_shutdown")

    # -------- Pending Ask --------

    async def create_ask(
        self,
        question: str,
        timeout_seconds: float = 180.0,
        urgent: bool = True,
        actor: str = "antigravity",
    ) -> Dict[str, Any]:
        q_text = str(question or "").strip()
        phones = self.get_phones()

        if self.pending_ask is not None:
            self.resolve_pending_ask_cancel("replaced")

        msg = self.record_message(
            role="agent",
            sender=f"{actor.title()} (вопрос)",
            text=q_text,
            urgent=urgent,
            is_question=True,
            actor=actor,
        )
        if not phones:
            self.storage.enqueue_pending(
                {
                    "id": msg["id"],
                    "type": "message",
                    "message": msg,
                    "actor": actor,
                    "urgent": urgent,
                }
            )

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[Dict[str, Any]] = loop.create_future()
        ask_id = make_id("ask")
        clamped = max(10.0, min(float(timeout_seconds or 180.0), 600.0))

        def _on_timeout() -> None:
            if self.pending_ask and self.pending_ask.ask_id == ask_id:
                self.pending_ask = None
                if not fut.done():
                    fut.set_result({"answered": False, "reason": "timeout"})
                self._track_task(self.on_presence_changed(), name="ask-timeout-presence")

        timer = loop.call_later(clamped, _on_timeout)
        self.pending_ask = PendingAsk(
            ask_id=ask_id,
            question=q_text,
            created_at=_now_ms(),
            future=fut,
            timer_handle=timer,
        )
        await self.on_presence_changed()
        result = await fut
        return {"ok": True, "deliveredToPhones": len(phones), **result}

    def try_answer_pending_ask(self, answer: str) -> bool:
        if self.pending_ask is None:
            return False
        ask = self.pending_ask
        self.pending_ask = None
        if ask.timer_handle is not None:
            ask.timer_handle.cancel()
        if not ask.future.done():
            ask.future.set_result({"answered": True, "answer": answer})
        return True

    def resolve_pending_ask_cancel(self, reason: str = "cancelled") -> None:
        if self.pending_ask is None:
            return
        ask = self.pending_ask
        self.pending_ask = None
        if ask.timer_handle is not None:
            ask.timer_handle.cancel()
        if not ask.future.done():
            ask.future.set_result({"answered": False, "reason": reason})

    # -------- Calls --------

    def _cancel_bg_tasks(self, call: ActiveCall) -> None:
        current = asyncio.current_task()
        for attr in ("ring_task", "progress_task", "hangup_task"):
            t = getattr(call, attr, None)
            if t is not None and not t.done() and t is not current:
                t.cancel()
            setattr(call, attr, None)

    async def finalize_active_call(
        self,
        status: str = "ended",
        notify_reason: str = "",
        *,
        abort_job: bool = False,
    ) -> None:
        call = self.active_call
        if call is None:
            return
        self.active_call = None
        self._cancel_bg_tasks(call)
        for ev in call.pending_utterances.values():
            ev.set()
        call.pending_utterances.clear()
        call.interrupted_utterances.clear()
        call.hangup_utterance_id = None

        if abort_job and call.current_job is not None:
            try:
                call.current_job.abort()
            except Exception:
                pass
            call.current_job = None

        call.state = "ended"
        await self.broadcast_all(
            {
                "type": "call_ended",
                "callId": call.call_id,
                "status": status,
                "reason": notify_reason,
                "actor": call.actor,
            }
        )
        entry = {
            "callId": call.call_id,
            "direction": call.direction,
            "reason": call.reason,
            "actor": call.actor,
            "parent": call.parent,
            "silent": call.silent,
            "status": status,
            "startedAt": call.started_at,
            "endedAt": _now_ms(),
            "transcript": call.transcript,
        }
        self.storage.add_call_summary(entry)
        await self.broadcast_all({"type": "call_history_updated", "call": entry})
        await self.on_presence_changed()

        if call.wait_future is not None and not call.wait_future.done():
            user_lines = [t["text"] for t in call.transcript if t.get("role") == "user"]
            call.wait_future.set_result(
                {
                    "status": status,
                    "callId": call.call_id,
                    "userAnswer": "\n".join(user_lines).strip(),
                    "transcript": call.transcript,
                }
            )
        if not self._stopped and status != "replaced" and self.get_phones():
            self._track_task(self.replay_queued_calls_if_ready(), name="replay-after-finalize")

    def start_progress_ticker(self, call: ActiveCall, status_fn: Callable[[], str], interval_s: float = 8.0) -> None:
        """Emit soft ``call_status`` updates while a task runs — NEVER kills Android mic!"""
        if call.progress_task is not None and not call.progress_task.done():
            call.progress_task.cancel()

        async def _tick() -> None:
            try:
                while self.active_call is not None and self.active_call.call_id == call.call_id and call.current_job is not None:
                    await asyncio.sleep(interval_s)
                    if self.active_call is None or self.active_call.call_id != call.call_id or call.current_job is None:
                        break
                    step = (status_fn() or "выполняю задачу на компьютере").strip()
                    await self.broadcast_all(
                        {
                            "type": "call_status",
                            "callId": call.call_id,
                            "status": f"Работаю: {step}",
                            "softProgress": True,
                            "actor": call.actor,
                        }
                    )
            except asyncio.CancelledError:
                pass

        call.progress_task = asyncio.create_task(_tick())

    def stop_progress_ticker(self, call: ActiveCall) -> None:
        if call.progress_task is not None and not call.progress_task.done():
            call.progress_task.cancel()
        call.progress_task = None

    def ack_audio_done(self, call_id: str, utterance_id: str) -> bool:
        call = self.active_call
        if call is None or (call_id and call.call_id != call_id):
            return False
        if utterance_id and utterance_id in call.pending_utterances:
            ev = call.pending_utterances[utterance_id]
            ev.set()
            if call.hangup_utterance_id != utterance_id:
                call.pending_utterances.pop(utterance_id, None)
            return True
        if not utterance_id and call.pending_utterances:
            for uid, ev in list(call.pending_utterances.items()):
                ev.set()
                if call.hangup_utterance_id != uid:
                    call.pending_utterances.pop(uid, None)
            return True
        return False

    def interrupt_active_tts(self, call_id: str = "") -> bool:
        call = self.active_call
        if call is None or (call_id and call.call_id != call_id):
            return False
        # Cancel any scheduled graceful hangup so barge-in during goodbye does not hang up prematurely.
        if call.hangup_task is not None and not call.hangup_task.done():
            call.hangup_task.cancel()
        call.hangup_task = None
        call.hangup_utterance_id = None
        hit = False
        for uid, ev in list(call.pending_utterances.items()):
            call.interrupted_utterances.add(uid)
            ev.set()
            call.pending_utterances.pop(uid, None)
            hit = True
        return hit

    async def speak_to_call(
        self,
        call: ActiveCall,
        text: str,
        *,
        expect_reply: bool = True,
        end_after_audio: bool = False,
        actor: Optional[str] = None,
        parent: Optional[str] = None,
        chain_label: Optional[str] = None,
    ) -> Optional[str]:
        if self.active_call is None or self.active_call.call_id != call.call_id:
            return None

        spoken_actor = actor or call.actor
        spoken_text = clean_text_for_speech(text)
        ts = _now_ms()
        call.transcript.append({"role": "agent", "text": text, "actor": spoken_actor, "ts": ts})
        await self.broadcast_all(
            {
                "type": "call_transcript",
                "callId": call.call_id,
                "role": "agent",
                "text": text,
                "actor": spoken_actor,
                "parent": parent if parent is not None else call.parent,
                "ts": ts,
            }
        )

        wav_bytes = b""
        tts_provider = ""
        mime = "audio/wav"
        try:
            raw_wav, raw_meta = await self.synthesize_fn(spoken_text)
            wav_bytes = raw_wav or b""
            # Always report actual audio MIME type ("audio/wav"), never provider name!
            mime, tts_provider = normalize_tts_meta(raw_meta, default_provider="local_piper")
        except Exception:
            wav_bytes = b""

        if self.active_call is None or self.active_call.call_id != call.call_id:
            return None

        utterance_id = make_id("utt")
        done_event = asyncio.Event()
        while len(call.pending_utterances) >= MAX_PENDING_UTTERANCES:
            old_uid = next(iter(call.pending_utterances))
            old_ev = call.pending_utterances.pop(old_uid, None)
            if old_ev is not None:
                old_ev.set()
        call.pending_utterances[utterance_id] = done_event
        duration_s = compute_wav_duration_s(wav_bytes, default_text=spoken_text)
        b64 = base64.b64encode(wav_bytes).decode("ascii") if wav_bytes else None

        payload: Dict[str, Any] = {
            "type": "call_audio",
            "callId": call.call_id,
            "utteranceId": utterance_id,
            "text": spoken_text or text,
            "fullText": text,
            "audioBase64": b64,
            "mimeType": mime,
            "ttsProvider": tts_provider or "local_piper",
            "durationSeconds": round(duration_s, 2),
            "expectReply": bool(expect_reply and not end_after_audio),
            "endAfterAudio": bool(end_after_audio),
            "actor": spoken_actor,
            "parent": parent if parent is not None else call.parent,
            "silent": call.silent,
        }
        if chain_label:
            payload["chain_label"] = chain_label
        # Route strictly to target_client_id first (dashboard Web Call or specific phone);
        # never hijack unrelated phones when target client is reachable.
        sent_to_target = False
        if call.target_client_id and self.send_to_client is not None:
            sent_to_target = bool(await self.send_to_client(call.target_client_id, payload))
            if not sent_to_target and call.direction == "user_to_agent":
                phone_ids = {str(p.get("id")) for p in self.get_phones()}
                if call.target_client_id not in phone_ids:
                    LOG.warning("Dashboard Web Call client %s disconnected; dropping call audio", call.target_client_id)
                    call.pending_utterances.pop(utterance_id, None)
                    return None
        if not sent_to_target:
            await self.broadcast_phones(payload)

        if end_after_audio and self.active_call is not None and self.active_call.call_id == call.call_id:
            self.schedule_graceful_hangup(call, utterance_id, duration_s)

        return utterance_id

    def schedule_graceful_hangup(
        self,
        call: ActiveCall,
        utterance_id: str,
        duration_s: float,
        status: str = "completed",
        reason: str = "Разговор завершён",
    ) -> None:
        """Wait for exact ``call_audio_done`` ack OR WAV duration + 1.5s margin (max 30s)."""
        if call.hangup_task is not None and not call.hangup_task.done():
            call.hangup_task.cancel()
        call.hangup_utterance_id = utterance_id

        async def _wait_and_end() -> None:
            wait_cap = min(max(duration_s + 1.5, 2.0), 30.0)
            ev = call.pending_utterances.get(utterance_id)
            try:
                if ev is not None:
                    try:
                        await asyncio.wait_for(ev.wait(), timeout=wait_cap)
                        if utterance_id in call.interrupted_utterances:
                            return
                        await asyncio.sleep(0.35)
                    except asyncio.TimeoutError:
                        pass
                else:
                    await asyncio.sleep(wait_cap)
                if utterance_id in call.interrupted_utterances:
                    return
                if self.active_call is not None and self.active_call.call_id == call.call_id:
                    await self.finalize_active_call(status, reason)
            except asyncio.CancelledError:
                pass
            finally:
                call.pending_utterances.pop(utterance_id, None)
                call.interrupted_utterances.discard(utterance_id)
                if call.hangup_utterance_id == utterance_id:
                    call.hangup_utterance_id = None

        call.hangup_task = asyncio.create_task(_wait_and_end())

    async def start_user_call(self, client_id: str, call_id: Optional[str] = None, target: str = "antigravity", skip_greeting: bool = False) -> ActiveCall:
        if self.active_call is not None:
            await self.finalize_active_call("replaced", "Начат новый звонок", abort_job=True)
        cid = call_id or make_id("call")
        tgt = (target or "antigravity").lower()
        actor = "nevada" if tgt.startswith("nevada") else ("agydive" if tgt == "agydive" else "antigravity")
        silent = tgt == "nevada_silent"
        call = ActiveCall(
            call_id=cid,
            direction="user_to_agent",
            state="active",
            reason="Звонок агенту",
            opening_message="",
            wait_for_answer=False,
            continue_conversation=True,
            actor=actor,
            silent=silent,
            target=tgt,
            answered_at=_now_ms(),
            target_client_id=client_id,
        )
        self.active_call = call
        await self.broadcast_all(
            {
                "type": "call_connected",
                "callId": cid,
                "direction": "user_to_agent",
                "actor": actor,
                "silent": silent,
                "target": tgt,
            }
        )
        await self.on_presence_changed()
        if not skip_greeting:
            greeting = (
                "Привет! Nevada на связи, слушаю тебя."
                if actor == "nevada"
                else ("AgyDive готов, какую задачу выполнить?" if actor == "agydive" else "Привет! Я на связи, слушаю тебя.")
            )
            await self.speak_to_call(call, greeting, expect_reply=True)
        return call

    async def start_agent_call(
        self,
        *,
        reason: str = "Нужно уточнение по задаче",
        opening_message: str = "",
        wait_for_answer: bool = True,
        continue_conversation: bool = False,
        ring_timeout_seconds: float = 45.0,
        queue_if_offline: bool = True,
        force: bool = False,
        actor: str = "antigravity",
        parent: Optional[str] = None,
        silent: bool = False,
        target: str = "antigravity",
        chain_label: Optional[str] = None,
    ) -> Dict[str, Any]:
        opening = str(opening_message or reason).strip()
        phones = self.get_phones()

        if not phones:
            msg = self.record_message(
                role="agent",
                sender=f"{actor.title()} (телефон не в сети)",
                text=f"📵 Хотел позвонить: {opening}",
                urgent=True,
                actor=actor,
                parent=parent,
                silent=silent,
                chain_label=chain_label,
            )
            queued_id = None
            if queue_if_offline:
                cid = make_id("call")
                rec = self.storage.enqueue_pending(
                    {
                        "id": cid,
                        "callId": cid,
                        "type": "incoming_call",
                        "reason": str(reason).strip(),
                        "openingMessage": opening,
                        "waitForAnswer": bool(wait_for_answer),
                        "continueConversation": bool(continue_conversation),
                        "ringTimeoutSeconds": float(ring_timeout_seconds or 45.0),
                        "actor": actor,
                        "parent": parent,
                        "silent": bool(silent),
                        "target": target,
                        "chain_label": chain_label,
                        "messageId": msg["id"],
                    }
                )
                queued_id = rec["id"]
                await self.broadcast_all({"type": "pending_queue_updated", "count": len(self.storage.get_pending())})
            return {
                "ok": False,
                "status": "queued_offline" if queue_if_offline else "phone_offline",
                "queuedCallId": queued_id,
                "message": (
                    "Телефон сейчас не в сети — звонок поставлен в очередь и поступит сразу при подключении."
                    if queue_if_offline
                    else "Телефон сейчас не подключён к серверу Project AGY. Сообщение сохранено в чат."
                ),
            }

        if self.active_call is not None:
            if not force:
                return {
                    "ok": False,
                    "status": "line_busy",
                    "activeCallId": self.active_call.call_id,
                    "message": "Линия уже занята другим звонком. Передай force=true или используй phone_schedule_call.",
                }
            await self.finalize_active_call("replaced", "Новый входящий звонок", abort_job=True)

        cid = make_id("call")
        loop = asyncio.get_running_loop()
        wait_fut: asyncio.Future[Dict[str, Any]] = loop.create_future()

        call = ActiveCall(
            call_id=cid,
            direction="agent_to_user",
            state="ringing",
            reason=str(reason).strip(),
            opening_message=opening,
            wait_for_answer=bool(wait_for_answer),
            continue_conversation=bool(continue_conversation),
            actor=actor,
            parent=parent,
            silent=bool(silent),
            target=target,
            chain_label=chain_label or _format_call_chain(actor, parent=parent, silent=bool(silent)),
            wait_future=wait_fut,
        )
        self.active_call = call

        ring_s = max(15.0, min(float(ring_timeout_seconds or 45.0), 90.0))

        async def _ring_timeout() -> None:
            try:
                await asyncio.sleep(ring_s)
                if self.active_call is not None and self.active_call.call_id == cid and self.active_call.state == "ringing":
                    await self.finalize_active_call("missed", "Нет ответа")
                    self.record_message(
                        role="agent",
                        sender=f"{actor.upper()} (пропущенный звонок)",
                        text=f"📵 Пропущенный звонок — хотел сказать: {opening}\nОтветь здесь, когда будет удобно.",
                        urgent=True,
                        actor=actor,
                        parent=parent,
                        silent=silent,
                        chain_label=chain_label,
                    )
            except asyncio.CancelledError:
                pass

        call.ring_task = asyncio.create_task(_ring_timeout())

        payload = {
            "type": "incoming_call",
            "callId": cid,
            "reason": call.reason,
            "openingMessage": call.opening_message,
            "actor": actor,
            "parent": parent,
            "silent": bool(silent),
            "target": target,
            "chain_label": chain_label or actor.upper(),
        }
        await self.broadcast_phones(payload)
        await self.broadcast_all({**payload, "type": "call_ringing", "direction": "agent_to_user"})
        await self.on_presence_changed()

        # Always return immediately for open-ended conversations to avoid MCP timeouts
        if not wait_for_answer or continue_conversation:
            return {
                "ok": True,
                "status": "ringing",
                "callId": cid,
                "phonesNotified": len(phones),
                "actor": actor,
            }

        wait_cap_s = max(ring_s + 45.0, 120.0)
        try:
            outcome = await asyncio.wait_for(wait_fut, timeout=wait_cap_s)
        except asyncio.TimeoutError:
            if self.active_call is not None and self.active_call.call_id == cid:
                await self.finalize_active_call("timeout", "Таймаут ожидания ответа", abort_job=True)
            return {
                "ok": False,
                "status": "timeout",
                "callId": cid,
                "actor": actor,
                "message": "Истёк таймаут ожидания ответа пользователя.",
            }
        return {
            "ok": outcome.get("status") in ("answered", "completed"),
            "actor": actor,
            **outcome,
        }

    async def accept_incoming_call(self, client_id: str, call_id: str = "") -> bool:
        call = self.active_call
        if call is None or (call_id and call.call_id != call_id) or call.state != "ringing":
            return False
        if call.ring_task is not None and not call.ring_task.done():
            call.ring_task.cancel()
        call.ring_task = None
        call.state = "active"
        call.answered_at = _now_ms()
        call.target_client_id = client_id
        self.storage.ack_pending([call.call_id], match_call_id=True)

        await self.broadcast_all(
            {
                "type": "call_connected",
                "callId": call.call_id,
                "direction": call.direction,
                "reason": call.reason,
                "actor": call.actor,
                "parent": call.parent,
                "silent": call.silent,
                "target": call.target,
            }
        )
        await self.on_presence_changed()

        opening = call.opening_message or call.reason or "Привет! Есть вопрос по текущей задаче."
        self.record_message(
            role="agent",
            sender=f"{call.actor.title()} (звонок)",
            text=f"📞 {opening}",
            actor=call.actor,
            parent=call.parent,
            silent=call.silent,
        )
        expect_reply = bool(call.wait_for_answer or call.continue_conversation)
        await self.speak_to_call(
            call,
            opening,
            expect_reply=expect_reply,
            end_after_audio=not expect_reply,
        )
        return True

    async def decline_incoming_call(self, call_id: str = "") -> bool:
        call = self.active_call
        if call is None or (call_id and call.call_id != call_id):
            return False
        self.storage.ack_pending([call.call_id], match_call_id=True)
        missed = call.opening_message or call.reason
        actor = call.actor
        parent = call.parent
        silent = call.silent
        chain_label = call.chain_label or _format_call_chain(actor, parent=parent, silent=silent)
        await self.finalize_active_call("declined", "Звонок отклонён пользователем")
        if missed:
            self.record_message(
                role="agent",
                sender=f"{chain_label} (отклонённый звонок)",
                text=f"📵 Вызов отклонён — хотел сказать: {missed}\nОтветь здесь, когда будет удобно.",
                urgent=True,
                actor=actor,
                parent=parent,
                silent=silent,
                chain_label=chain_label,
            )
        return True

    # -------- Offline Queue Replay --------

    async def replay_queued_calls_if_ready(self) -> Optional[Dict[str, Any]]:
        async with self._replay_lock:
            if self._stopped or self.active_call is not None or not self.get_phones():
                return None
            queued = self.storage.get_pending(only_type="incoming_call", max_age_s=3600.0)
            if not queued:
                return None
            for item in queued:
                res = await self.start_agent_call(
                    reason=item.get("reason", "Пропущенный запрос"),
                    opening_message=item.get("openingMessage", ""),
                    wait_for_answer=False,
                    continue_conversation=bool(item.get("continueConversation", True)),
                    ring_timeout_seconds=float(item.get("ringTimeoutSeconds", 45.0)),
                    queue_if_offline=False,
                    actor=item.get("actor", "antigravity"),
                    parent=item.get("parent"),
                    silent=bool(item.get("silent", False)),
                    target=item.get("target", "antigravity"),
                    chain_label=item.get("chain_label"),
                )
                if isinstance(res, dict) and (
                    res.get("ok") or res.get("status") in ("ringing", "answered", "completed")
                ):
                    self.storage.ack_pending([item["id"], item.get("callId", "")], match_call_id=True)
                    await self.broadcast_all({"type": "pending_queue_updated", "count": len(self.storage.get_pending())})
                    return res
                if isinstance(res, dict) and res.get("status") == "line_busy":
                    return res
            return None

    # -------- Persistent Scheduled Calls --------

    def schedule_call(
        self,
        *,
        delay_seconds: float,
        reason: str,
        opening_message: str,
        continue_conversation: bool = True,
        actor: str = "antigravity",
        queue_if_offline: bool = True,
    ) -> str:
        delay = max(1.0, min(float(delay_seconds or 5.0), 3600.0 * 24))
        sid = make_id("sched")
        rec = {
            "scheduleId": sid,
            "dueAt": time.time() + delay,
            "delaySeconds": delay,
            "reason": str(reason or "Запланированный звонок").strip(),
            "openingMessage": str(opening_message or reason).strip(),
            "continueConversation": bool(continue_conversation),
            "actor": actor,
            "queueIfOffline": bool(queue_if_offline),
            "status": "scheduled",
        }
        self.storage.upsert_scheduled_call(rec)
        try:
            running_loop = asyncio.get_running_loop()
            self._loop = running_loop
            self._spawn_schedule_task(sid, delay, rec)
        except RuntimeError:
            loop = self._loop
            if loop is not None and not loop.is_closed():
                loop.call_soon_threadsafe(self._spawn_schedule_task, sid, delay, rec)
            else:
                LOG.warning("No running loop to arm schedule %s; persisted for restore", sid)
        return sid

    def _spawn_schedule_task(self, sid: str, delay: float, rec: Dict[str, Any]) -> None:
        due_at = float(rec.get("dueAt") or (time.time() + delay))

        async def _run() -> None:
            try:
                # Poll wall clock in bounded slices so PC sleep/hibernate does not drift past dueAt.
                while not self._stopped:
                    remaining = due_at - time.time()
                    if remaining <= 0:
                        break
                    await asyncio.sleep(min(remaining, 15.0))
                retries = 40
                while not self._stopped and self.active_call is not None and retries > 0:
                    await asyncio.sleep(3.0)
                    retries -= 1
                if self._stopped:
                    return
                if self.active_call is not None:
                    self.record_message(
                        role="agent",
                        sender=rec.get("actor", "antigravity").title(),
                        text=f"📞 Не смог дозвониться (линия была занята): {rec.get('openingMessage') or rec.get('reason')}",
                        urgent=True,
                        actor=rec.get("actor", "antigravity"),
                    )
                else:
                    await self.start_agent_call(
                        reason=rec.get("reason", "Запланированный звонок"),
                        opening_message=rec.get("openingMessage", ""),
                        wait_for_answer=False,
                        continue_conversation=bool(rec.get("continueConversation", True)),
                        queue_if_offline=bool(rec.get("queueIfOffline", True)),
                        actor=rec.get("actor", "antigravity"),
                    )
                self.storage.remove_scheduled_call(sid)
            except asyncio.CancelledError:
                pass
            finally:
                self._scheduled_handles.pop(sid, None)

        prev = self._scheduled_handles.pop(sid, None)
        if prev is not None and not prev.done():
            prev.cancel()
        self._scheduled_handles[sid] = asyncio.create_task(_run())
