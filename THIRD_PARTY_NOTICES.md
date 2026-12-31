# Third-Party Notices

Project AGY incorporates or downloads the following open-source software and models. All trademarks remain the property of their respective owners.

## TinyASR & TinyLID
- **Source:** https://github.com/dkaraush/tinyasr
- **Models:** https://huggingface.co/TelegramMessenger/TinyASR (`models/en-ru-uk.tzf.gz`, `models/tinylid.bin.gz`)
- **License:** Apache License 2.0 (see `LICENSE` in the upstream repository).
- **Training Data Attribution:** TinyASR models were trained primarily on [YODAS v3](https://huggingface.co/datasets/espnet/yodas3) (ESPnet, CC BY 3.0).
- **Bundled Binary:** `agy/voice/bin/tinyasr.dll` (built from `dkaraush/tinyasr` with `--release --features c-api`, unmodified source).

## Silero VAD v5/v6
- **Source:** https://github.com/snakers4/silero-vad
- **Model:** `silero_vad.onnx` (v5/v6, downloaded on demand into `models/tinyasr/silero_vad_v5.onnx`)
- **License:** MIT License.

## Antigravity-gemini-but-website (Optional Gemini Web Integration)
- **Source:** https://github.com/Vumb-VibeCoder/Antigravity-gemini-but-website
- **Author:** `Vumb-VibeCoder`
- **License:** MIT License.

## Other On-Demand Speech Backends & Models
- **sherpa-onnx:** Apache License 2.0 (`https://github.com/k2-fsa/sherpa-onnx`)
- **GigaAM v3 (`gigaam`):** Sber GigaAM open model release (`https://github.com/salute-developers/GigaAM`)
- **faster-whisper / Whisper (`whisper_large_v3`, `whisper_turbo`):** MIT License (`https://github.com/SYSTRAN/faster-whisper`, OpenAI Whisper)
- **Silero TTS v5 (`silero_v5_ru`):** CC BY-NC 4.0 / upstream `snakers4/silero-models` license (`https://github.com/snakers4/silero-models`)
- **Piper TTS (`ru_RU-irina-medium`, `ru_RU-dmitri-medium`, `en_US-amy-medium`, `en_US-ryan-medium`):** MIT / upstream voice dataset licenses (`https://github.com/rhasspy/piper`)
