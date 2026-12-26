# Security Policy / Политика безопасности

## Never Commit Secrets / Не коммитьте секреты
Never commit the following files or values:
- `data/config.json` (contains `pairingToken` and local paths)
- `data/history.json`, `data/tasks.json`, `data/logs/`, `data/screenshots/`
- `android/keystore.properties`, `android/*.jks`, `android/local.properties`
- Personal API keys (`GEMINI_API_KEY`, cloud TTS keys, tokens)

## Built-in Safety Boundaries
- `pc_run_admin` uses official Windows UAC (`Start-Process -Verb RunAs`) — never bypasses UAC.
- Bridge/Desktop servers authenticate via random CSPRNG pairing tokens.
- Passwords, payments, and CAPTCHAs are never bypassed or automated.

## Reporting a Vulnerability
Since this repository is currently private, open a private issue or contact the repository owner (`@Jaraxit`) directly.
