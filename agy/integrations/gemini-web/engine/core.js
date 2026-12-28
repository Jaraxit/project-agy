(() => {
    "use strict";
    const THEMES = /*__THEMES_PLACEHOLDER__*/{};
    void THEMES;
    // Remove any previously injected theme overlays / wallpapers / snow canvases
    ["agy-theme-style","agy-custom-theme-style","agy-boot-hud","agy-starfield-canvas","agy-bg-layer","agy-bg-video","agy-bg-poster","agy-reveal-canvas","agy-studio-modal","agy-theme-trigger"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.remove();
    });
    window.__AGY_VANILLA_MODE__ = true;
    const base = window.__AGY_MEDIA_BASE_URL__
        ? String(window.__AGY_MEDIA_BASE_URL__).replace(/\/+$/, "")
        : "";
    if (!base) return;
    if (document.getElementById("agy-lazy-gemini_web_composer")) return;
    const s = document.createElement("script");
    s.id = "agy-lazy-gemini_web_composer";
    s.src = `${base}/engine/gemini_web_composer.js?v=${Date.now()}`;
    s.async = true;
    (document.head || document.documentElement).appendChild(s);
})();
