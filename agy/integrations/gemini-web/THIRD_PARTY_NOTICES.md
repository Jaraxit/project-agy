# Third-Party Notices — Gemini Web Composer & Tailscale Bridge Integration

This directory (`integrations/gemini-web/`) integrates the **optional** **Gemini Web Composer & Tailscale Bridge Mod** from [`Vumb-VibeCoder/Antigravity-gemini-but-website`](https://github.com/Vumb-VibeCoder/Antigravity-gemini-but-website) (MIT License), trimmed to core code (`src/`, `engine/`, `plugins/tailscale-bridge/`, `scripts/`, excluding large media demos/wallpapers).

## MIT License Attributions

- **Gemini Web Composer & Tailscale Bridge Mod (`Antigravity-gemini-but-website`):**
  Copyright (c) 2026 **Asa** (`Vumb-VibeCoder`) — [GitHub Repository](https://github.com/Vumb-VibeCoder/Antigravity-gemini-but-website) (MIT License)
- **Original Base Theme Engine (`antigravity-custom-theme-mod` — Tawa Rust Edition):**
  Copyright (c) 2026 **furinamikuvn (Nukumizu)** — [GitHub Repository](https://github.com/furinamikuvn/antigravity-custom-theme-mod) (MIT License)
- **Original Upstream Project (`antigravity-custom-theme-skill`):**
  Copyright (c) 2026 **giakiet22102006** — [GitHub Repository](https://github.com/giakiet22102006/antigravity-custom-theme-skill) (MIT License)
- **Antigravity Custom Theme Contributors** (MIT License)

See [LICENSE](LICENSE) for the full MIT License text.

## Local Changes Made by Project AGY

- Removed machine-specific workspace paths from the bridge, tools and sync hook.
- Excluded large media assets (`themes/*.mp4`, `themes/user_media/*`, `docs/*.mp4`, `docs/*.webp`) to keep Project AGY lightweight.
- Added optional installer script `Install Gemini Web.ps1` and made the integration opt-in (`modules.geminiWeb: false` by default).
- Use the Vanilla preset and load the composer without a custom wallpaper or overlays.
- Adjust toolbar placement for Russian labels and translate history headers and common bridge messages into English.
