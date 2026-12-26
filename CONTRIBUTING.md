# Contributing / Как вносить правки

1. Keep `agy/` (full RTX/CUDA + `Silero v5`) and `agystorm/` (CPU-only + `Piper Irina` + zero `xhigh`) cleanly separated.
2. **No `xhigh` in `agystorm/`:** every model default and fallback in `agystorm/` must remain `gemini-helium-low` (or empty string `""`).
3. **Zero personal paths or tokens:** run a quick grep before committing and never force-add ignored files (`data/`, `models/`, `*.jks`, `keystore.properties`).
4. Before opening a PR, run syntax checks and unit tests:
   ```powershell
   python -m compileall -q agy agystorm
   cd agy
   python -m unittest core.test_core nevada.test_nevada -v
   ```
5. Preserve clear actor attribution (`Antigravity` / `Nevada` / `AgyDive` / `AgyDive (tester)`).
