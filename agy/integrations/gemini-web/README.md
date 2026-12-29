# Gemini Web · Project AGY

## English

**Gemini Web is off by default.** The AgyHub switch saves your preference. Installing or stopping the separate bridge is a manual step. If you use Gemini Web, prompts, synced conversation context and selected attachments can be sent to Google Gemini.

1. Install Node.js. The Composer also requires Rust/Cargo and Windows build tools. Close Antigravity before launching the integration.
2. In PowerShell, open this folder and run `& ".\Install Gemini Web.ps1" -BuildRust`. The installer copies the plugin to the Antigravity plugin directory and registers a `PreInvocation` history hook. Add `-SkipHook` to skip registration. Omitting `-BuildRust` installs only the plugin.
3. After the build, run `start-antigravity-mod.bat`. This starts the Composer loader, the bridge on `127.0.0.1:8788` and Antigravity with a local debugging port. Sign in to Gemini in the dedicated browser profile. Only share content you intend to send to Gemini.
4. To return to the standard launch, close the bridge and loader and open Antigravity normally. Turning off the AgyHub preference does not remove a previously registered hook.

**Standalone scripts & repo artifacts:**
- `agy-theme.bat` — manual CLI/daemon launcher wrapper for `target\release\agy-theme.exe` and `agy-theme-daemon.exe`.
- `scripts/install-win.ps1` / `scripts/install-unix.sh` — standalone upstream installers that build the Rust release binaries and run the initial payload build.
- `dist/*.js` — intentionally kept tracked as prebuilt fallback bundles served by `src/media.rs` and checked by `src/installer.rs` when Rust is not rebuilt locally; regenerate via `agy-theme build` after editing `engine/*.js`.
- `plugins/tailscale-bridge/hooks.json` — bridge lifecycle hook array (`pre_tool`/`post_tool`/`on_error`/`pre_turn`/`post_turn`, empty `[]` by default). The `PreInvocation` context-sync hook (`bin/sync_context_hook.mjs`) is registered separately into `~/.gemini/config/hooks.json` by `scripts/sync_plugin.ps1`.
- Default `plugins/tailscale-bridge/policy.json` mode is `request-review` (least-privilege confirmation for state-changing commands).

## Русский

**Gemini Web по умолчанию выключен.** Переключатель AgyHub сохраняет выбор. Мост устанавливается и останавливается отдельно. При работе с Gemini Web запросы, синхронизированный контекст разговора и выбранные вложения могут передаваться в Google Gemini.

1. Установите Node.js. Для Composer также нужны Rust/Cargo и средства сборки Windows. Перед запуском интеграции закройте Antigravity.
2. Откройте эту папку в PowerShell и выполните `& ".\Install Gemini Web.ps1" -BuildRust`. Установщик копирует плагин в каталог плагинов Antigravity и регистрирует обработчик `PreInvocation` для истории. Чтобы пропустить регистрацию, добавьте `-SkipHook`. Без `-BuildRust` установится только плагин.
3. После сборки запустите `start-antigravity-mod.bat`. Откроются загрузчик Composer, мост на `127.0.0.1:8788` и Antigravity с локальным портом отладки. Войдите в Gemini в отдельном профиле браузера. Выбирайте только те материалы, которые готовы отправить в Gemini.
4. Чтобы вернуться к обычному запуску, закройте мост и загрузчик и откройте Antigravity привычным способом. Отключение настройки AgyHub не удаляет ранее зарегистрированный обработчик.

[MIT](LICENSE) · [Credits and changes / Авторы и изменения](THIRD_PARTY_NOTICES.md) · [Upstream / Исходный проект](https://github.com/Vumb-VibeCoder/Antigravity-gemini-but-website)
