"""Optional BYO-key direct Gemini Flash streaming backend (`google-genai`).

Gracefully inactive with zero errors when no `GEMINI_API_KEY` / `GOOGLE_API_KEY` is set.
Never logs or prints API key material.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Literal

from .acp_client import BackendTurnResult, sanitize_log_text
from .config import get_gemini_api_key

_log = logging.getLogger("project_agy.agydive.gemini_direct")


class GeminiDirectClient:
    """Direct streaming client using `google.genai` when the user supplies a Gemini API key."""

    name: Literal["gemini_direct"] = "gemini_direct"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str = "gemini-3.5-flash-lite",
        max_output_tokens: int = 2048,
        temperature: float = 0.1,
        thinking_level: str | None = "low",
    ) -> None:
        self._api_key = get_gemini_api_key(api_key)
        self.model = model
        self.max_output_tokens = int(max_output_tokens)
        self.temperature = float(temperature)
        self.thinking_level = thinking_level
        self.needs_system_prompt = True

        self._lock = threading.RLock()
        self._client: Any = None
        self._types: Any = None
        self._cancel_gen = 0
        self.last_ttft_ms: float = 0.0
        self.last_total_ms: float = 0.0
        self.last_error: str | None = None

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    def start(self) -> None:
        if not self._api_key:
            raise RuntimeError("GEMINI_API_KEY / GOOGLE_API_KEY is not configured")
        with self._lock:
            if self._client is not None:
                return
            from google import genai
            from google.genai import types

            self._types = types
            self._client = genai.Client(
                api_key=self._api_key,
                http_options=types.HttpOptions(timeout=60000),
            )

    def set_model(self, model_id: str) -> None:
        with self._lock:
            self.model = model_id

    def cancel(self) -> None:
        with self._lock:
            self._cancel_gen += 1

    def close(self) -> None:
        with self._lock:
            self._cancel_gen += 1
            client = self._client
            self._client = None
        if client is not None:
            close_fn = getattr(client, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception as exc:
                    _log.debug("GeminiDirectClient.close failed: %s", exc)

    def prompt_stream(
        self,
        prompt_text: str,
        *,
        jpeg_bytes: bytes | None = None,
        mime_type: str = "image/jpeg",
        model: str | None = None,
        on_chunk: Callable[[str], None] | None = None,
        abort_event: threading.Event | None = None,
        timeout_s: float = 20.0,
    ) -> BackendTurnResult:
        use_model = model or self.model
        if not self._api_key:
            return BackendTurnResult(
                raw_text="",
                ttft_ms=0.0,
                total_ms=0.0,
                model=use_model,
                backend="gemini_direct",
                error="GEMINI_API_KEY не задан",
            )

        with self._lock:
            start_gen = self._cancel_gen
        if abort_event is not None and abort_event.is_set():
            return BackendTurnResult(
                raw_text="",
                ttft_ms=0.0,
                total_ms=0.0,
                model=use_model,
                backend="gemini_direct",
                cancelled=True,
            )

        stream: Any = None
        try:
            with self._lock:
                client = self._client
                types = self._types
            if client is None or types is None:
                self.start()
                with self._lock:
                    client = self._client
                    types = self._types
            if client is None or types is None:
                raise RuntimeError("Gemini client closed during initialization")
            contents: list[Any] = []
            if jpeg_bytes is not None:
                contents.append(types.Part.from_bytes(data=jpeg_bytes, mime_type=mime_type))
            contents.append(prompt_text)

            timeout_ms = max(1000, int(round(float(timeout_s) * 1000.0)))
            cfg_kwargs: dict[str, Any] = {
                "temperature": self.temperature,
                "max_output_tokens": self.max_output_tokens,
            }
            if hasattr(types, "HttpOptions"):
                try:
                    cfg_kwargs["http_options"] = types.HttpOptions(timeout=timeout_ms)
                except Exception as exc:
                    _log.debug("GenerateContentConfig http_options unsupported: %s", exc)
            if self.thinking_level and ("gemini-3" in use_model.lower()):
                try:
                    cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=self.thinking_level)
                except Exception as exc:
                    _log.debug("ThinkingConfig unavailable for %s: %s", use_model, exc)
            config = types.GenerateContentConfig(**cfg_kwargs)

            t0 = time.perf_counter()
            first_ts: float | None = None
            chunks: list[str] = []
            cancelled = False

            stream = client.models.generate_content_stream(
                model=use_model,
                contents=contents,
                config=config,
            )
            for part in stream:
                with self._lock:
                    gen_changed = self._cancel_gen != start_gen
                if gen_changed or (abort_event is not None and abort_event.is_set()):
                    cancelled = True
                    break
                if (time.perf_counter() - t0) > timeout_s:
                    raise TimeoutError(f"Gemini direct stream timed out after {timeout_s:.1f}s")
                delta = getattr(part, "text", None)
                if not delta:
                    continue
                if first_ts is None:
                    first_ts = time.perf_counter()
                chunks.append(delta)
                if on_chunk is not None:
                    try:
                        on_chunk(delta)
                    except Exception as exc:
                        _log.debug("GeminiDirectClient on_chunk callback failed: %s", exc)

            t_end = time.perf_counter()
            total_ms = (t_end - t0) * 1000.0
            ttft_ms = (first_ts - t0) * 1000.0 if first_ts is not None else total_ms
            self.last_ttft_ms = ttft_ms
            self.last_total_ms = total_ms
            return BackendTurnResult(
                raw_text="".join(chunks),
                ttft_ms=ttft_ms,
                total_ms=total_ms,
                model=use_model,
                backend="gemini_direct",
                cancelled=cancelled,
            )
        except Exception as exc:
            err = sanitize_log_text(str(exc))
            self.last_error = err
            return BackendTurnResult(
                raw_text="",
                ttft_ms=0.0,
                total_ms=0.0,
                model=use_model,
                backend="gemini_direct",
                error=err,
            )
        finally:
            if stream is not None:
                close_fn = getattr(stream, "close", None)
                if callable(close_fn):
                    try:
                        close_fn()
                    except Exception as exc:
                        _log.debug("Gemini direct stream.close failed: %s", exc)
