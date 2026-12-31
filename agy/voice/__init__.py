"""Project AGY unified in-process voice engine.

Exports:
- `UnifiedVoiceEngine`
- `VoiceConfig`
- `WakeWordDetector`
- `WakeResult`
- `TranscriptionResult`
"""

from __future__ import annotations

from .audio_utils import (
    DEFAULT_HOTWORDS,
    DEFAULT_INITIAL_PROMPT,
    StreamingResampler,
    discover_cached_models,
    discover_denoiser_asset,
    discover_gigaam_assets,
    discover_local_piper_assets,
    discover_silero_vad_asset,
    discover_tinyasr_assets,
    list_audio_devices,
    resample_audio,
    resolve_models_dir,
)
from .engine import UnifiedVoiceEngine, VoiceConfig
from .personal_vocab import PersonalVocab, get_personal_vocab
from .stt_unified import (
    AUDIO_IO_LOCK,
    STT_GPU_LOCK,
    AdaptiveSpeechDenoiser,
    EnergyVAD,
    GigaAMStt,
    MicStreamer,
    SileroSpeechGate,
    TinyASRStt,
    TranscriptionResult,
    VADConfig,
    VADEvent,
    VADState,
    WhisperTurboStt,
)
from .tts_unified import SynthesizedAudio, TTSConfig, UnifiedTTS
from .wake import WakeResult, WakeWordDetector, count_nevada_repetitions, match_nevada_interrupt

__all__ = [
    "UnifiedVoiceEngine",
    "VoiceConfig",
    "PersonalVocab",
    "get_personal_vocab",
    "WakeWordDetector",
    "WakeResult",
    "match_nevada_interrupt",
    "count_nevada_repetitions",
    "TranscriptionResult",
    "EnergyVAD",
    "VADConfig",
    "VADEvent",
    "VADState",
    "GigaAMStt",
    "TinyASRStt",
    "WhisperTurboStt",
    "SileroSpeechGate",
    "AdaptiveSpeechDenoiser",
    "StreamingResampler",
    "MicStreamer",
    "UnifiedTTS",
    "TTSConfig",
    "SynthesizedAudio",
    "STT_GPU_LOCK",
    "AUDIO_IO_LOCK",
    "DEFAULT_INITIAL_PROMPT",
    "DEFAULT_HOTWORDS",
    "list_audio_devices",
    "resample_audio",
    "resolve_models_dir",
    "discover_cached_models",
    "discover_local_piper_assets",
    "discover_gigaam_assets",
    "discover_tinyasr_assets",
    "discover_silero_vad_asset",
    "discover_denoiser_asset",
]
