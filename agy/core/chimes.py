"""Non-blocking pure-Python PCM synthesizer for subtle Project AGY audio cues.

All cues are 60-180 ms harmonic envelopes synthesized in memory using only the
standard library (``math``, ``array``) and played asynchronously via
``sounddevice`` when available. Zero blocking 1-second wav files!
"""

from __future__ import annotations

from array import array
import math
from pathlib import Path
import threading
from typing import Any, Callable
import wave

from .events import get_logger

SAMPLE_RATE = 24000
_SOUNDS_DIR = Path(__file__).resolve().parent / "sounds"
_RESTART_WAV_PATH = _SOUNDS_DIR / "restart_dialup.wav"

# Spec format: list of (start_s, dur_s, freq_start_hz, freq_end_hz, amp, overtone_mix)
# wake = former 3-note ascending tripleN chime (~520 ms).
# done = exact reverse of the 3-note chime (~520 ms).
# restart (tripleN) = bundled Dial-Up Internet sound sped up 1.3x (restart_dialup.wav).
_TRIPLE_N_FORWARD: list[tuple[float, float, float, float, float, float]] = [
    (0.000, 0.130, 440.00, 440.00, 0.22, 0.12),
    (0.180, 0.130, 659.25, 659.25, 0.22, 0.12),
    (0.360, 0.160, 880.00, 1046.50, 0.24, 0.14),
]
_TRIPLE_N_REVERSE: list[tuple[float, float, float, float, float, float]] = [
    (0.000, 0.160, 1046.50, 880.00, 0.20, 0.12),
    (0.210, 0.130, 659.25, 659.25, 0.18, 0.10),
    (0.390, 0.130, 440.00, 440.00, 0.18, 0.10),
]

CUE_SPECS: dict[str, list[tuple[float, float, float, float, float, float]]] = {
    "wake": _TRIPLE_N_FORWARD,
    "done": _TRIPLE_N_REVERSE,
    "antigravity": _TRIPLE_N_FORWARD,
    "nevada": _TRIPLE_N_FORWARD,
    "agydive": _TRIPLE_N_FORWARD,
    "error": [
        (0.000, 0.125, 293.66, 220.00, 0.18, 0.08),
    ],
    "silent_tick": [
        (0.000, 0.055, 620.00, 560.00, 0.06, 0.04),
    ],
    "call_connect": _TRIPLE_N_FORWARD,
    # Fallback spec used only if core/sounds/restart_dialup.wav is absent.
    "restart": _TRIPLE_N_FORWARD,
}


def _load_wav_pcm16(path: Path, gain: float = 1.0) -> tuple[bytes, int] | None:
    if not path.exists():
        return None
    try:
        with wave.open(str(path), "rb") as wf:
            sr = int(wf.getframerate() or SAMPLE_RATE)
            nch = int(wf.getnchannels() or 1)
            sw = int(wf.getsampwidth() or 2)
            raw = wf.readframes(wf.getnframes())
        if not raw or sw != 2:
            return None
        if nch > 1:
            src_mc = array("h")
            src_mc.frombytes(raw)
            mono = array(
                "h",
                (
                    int(round(sum(src_mc[i:i + nch]) / nch))
                    for i in range(0, len(src_mc) - nch + 1, nch)
                ),
            )
            raw = mono.tobytes()
        eff_gain = max(0.0, min(2.0, float(gain)))
        if abs(eff_gain - 1.0) > 1e-3:
            src = array("h")
            src.frombytes(raw)
            scaled = array("h", (max(-32767, min(32767, int(round(s * eff_gain)))) for s in src))
            raw = scaled.tobytes()
        return raw, sr
    except Exception:
        return None


def synthesize_cue_pcm16(name: str, sample_rate: int = SAMPLE_RATE, gain: float = 1.0) -> bytes:
    """Synthesize a named audio cue (or load bundled WAV for ``restart``) as mono 16-bit PCM."""
    key = str(name).strip().lower()
    if key == "restart":
        wav_res = _load_wav_pcm16(_RESTART_WAV_PATH, gain=gain)
        if wav_res is not None:
            return wav_res[0]
    spec = CUE_SPECS.get(key)
    if spec is None:
        raise ValueError(f"Unknown chime cue: {name!r} (valid: {', '.join(sorted(CUE_SPECS))})")

    end_s = max(start + dur for start, dur, *_ in spec)
    n_samples = max(1, int(round(end_s * sample_rate)))
    buf = [0.0] * n_samples
    two_pi = 2.0 * math.pi
    eff_gain = max(0.0, min(2.0, float(gain)))

    for start_s, dur_s, f0, f1, amp, overtone in spec:
        i0 = max(0, int(round(start_s * sample_rate)))
        length = max(1, int(round(dur_s * sample_rate)))
        attack = max(1, int(0.007 * sample_rate))
        release = max(1, int(0.022 * sample_rate))
        phase = 0.0
        for j in range(length):
            idx = i0 + j
            if idx >= n_samples:
                break
            frac = j / max(1, length - 1)
            freq = f0 + (f1 - f0) * frac
            phase += two_pi * freq / sample_rate

            # Smooth raised-cosine attack + exponential-ish tail
            if j < attack:
                env = 0.5 * (1.0 - math.cos(math.pi * j / attack))
            elif j >= length - release:
                rem = max(0, length - 1 - j)
                env = 0.5 * (1.0 - math.cos(math.pi * rem / release))
            else:
                env = 1.0 - 0.18 * frac

            sample = math.sin(phase) + overtone * math.sin(2.0 * phase)
            buf[idx] += sample * env * amp * eff_gain

    out = array("h")
    for s in buf:
        clipped = max(-0.95, min(0.95, s))
        out.append(int(round(clipped * 32767.0)))
    return out.tobytes()


def cue_duration_ms(name: str) -> float:
    """Return nominal duration of ``name`` in milliseconds."""
    key = str(name).strip().lower()
    if key == "restart" and _RESTART_WAV_PATH.exists():
        try:
            with wave.open(str(_RESTART_WAV_PATH), "rb") as wf:
                return (wf.getnframes() / float(wf.getframerate() or SAMPLE_RATE)) * 1000.0
        except Exception:
            pass
    spec = CUE_SPECS[key]
    return max(start + dur for start, dur, *_ in spec) * 1000.0


class ChimePlayer:
    """Non-blocking harmonic cue player honoring global/per-call ``silent`` flags."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        silent: bool = False,
        gain: float = 0.85,
        play_fn: Callable[[bytes, int], Any] | None = None,
    ) -> None:
        self.enabled = bool(enabled)
        self.silent = bool(silent)
        self.gain = float(gain)
        self._play_fn = play_fn
        self._lock = threading.Lock()
        self._play_lock = threading.Lock()
        self._cache: dict[str, tuple[bytes, int]] = {}
        self._logger = get_logger("chimes")

    def set_silent(self, silent: bool) -> None:
        self.silent = bool(silent)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)

    def get_pcm_with_rate(self, name: str) -> tuple[bytes, int]:
        key = str(name).strip().lower()
        with self._lock:
            cached = self._cache.get(key)
            if cached is None:
                if key == "restart":
                    wav_res = _load_wav_pcm16(_RESTART_WAV_PATH, gain=self.gain)
                    if wav_res is not None:
                        cached = wav_res
                if cached is None:
                    cached = (synthesize_cue_pcm16(key, SAMPLE_RATE, gain=self.gain), SAMPLE_RATE)
                self._cache[key] = cached
            return cached

    def get_pcm(self, name: str) -> bytes:
        return self.get_pcm_with_rate(name)[0]

    def _default_play(self, pcm: bytes, sample_rate: int) -> None:
        try:
            from contextlib import nullcontext
            import numpy as np
            import sounddevice as sd

            try:
                from voice.stt_unified import AUDIO_IO_LOCK  # type: ignore[import-not-found]
                io_lock: Any = AUDIO_IO_LOCK
            except Exception:
                io_lock = nullcontext()

            # Pad 220 ms lead-in + 300 ms tail silence so cold WASAPI and Bluetooth A2DP
            # output buffers never clip the head or tail of short wake/done/restart chimes.
            pre_pad = np.zeros(int(sample_rate * 0.22), dtype=np.float32)
            post_pad = np.zeros(int(sample_rate * 0.30), dtype=np.float32)
            arr = np.concatenate([
                pre_pad,
                np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0,
                post_pad,
            ])
            try:
                from voice.stt_unified import register_output_stream_active
            except Exception:
                register_output_stream_active = None
            with self._play_lock:
                # Coordinate PortAudio open/close with voice AUDIO_IO_LOCK so chimes never
                # collide with UnifiedTTS._play_pcm or MicStreamer device reinitialization.
                if register_output_stream_active is not None:
                    register_output_stream_active(+1)
                try:
                    with io_lock:
                        stream = sd.OutputStream(samplerate=sample_rate, channels=1, dtype="float32")
                        stream.start()
                    try:
                        stream.write(arr.reshape(-1, 1))
                    finally:
                        with io_lock:
                            try:
                                stream.stop()
                            except Exception:
                                pass
                            try:
                                stream.close()
                            except Exception:
                                pass
                finally:
                    if register_output_stream_active is not None:
                        register_output_stream_active(-1)
        except Exception as exc:
            self._logger.warning("sounddevice chime playback failed: %s", exc)

    def play(
        self,
        name: str,
        *,
        silent: bool | None = None,
        force: bool = False,
        block: bool = False,
    ) -> bool:
        """Queue a subtle chime (or play synchronously when ``block=True``).

        Returns ``True`` if playback was dispatched, ``False`` if suppressed.
        """
        eff_silent = self.silent if silent is None else bool(silent)
        if not force and (not self.enabled or eff_silent):
            return False

        key = str(name).strip().lower()
        if key not in CUE_SPECS:
            self._logger.warning("Unknown chime cue requested: %s", name)
            return False

        pcm, sr = self.get_pcm_with_rate(key)
        fn = self._play_fn or self._default_play

        def _run() -> None:
            try:
                fn(pcm, sr)
            except Exception as exc:
                self._logger.warning("Chime playback error for %s: %s", key, exc)

        if block:
            _run()
            return True

        t = threading.Thread(target=_run, name=f"project-agy-chime-{key}", daemon=True)
        t.start()
        return True

    def play_sync(self, name: str, *, silent: bool | None = None, force: bool = False) -> bool:
        """Play a cue synchronously until all notes finish (e.g. before process exit)."""
        return self.play(name, silent=silent, force=force, block=True)


_default_player = ChimePlayer()


def play(name: str, *, silent: bool | None = None, force: bool = False, block: bool = False) -> bool:
    """Module-level convenience trigger using the default :class:`ChimePlayer`."""
    return _default_player.play(name, silent=silent, force=force, block=block)


__all__ = [
    "CUE_SPECS",
    "ChimePlayer",
    "SAMPLE_RATE",
    "cue_duration_ms",
    "play",
    "synthesize_cue_pcm16",
]
