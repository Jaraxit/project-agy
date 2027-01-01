"use strict";

const { app, BrowserWindow, Menu, Tray, shell, nativeImage } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const http = require("http");
const path = require("path");

// AgyHub serves local UI assets at stable URLs across upgrades.
// Avoid restoring an earlier release from Chromium's HTTP cache.
app.commandLine.appendSwitch("disable-http-cache");

const PROJECT_ROOT = path.resolve(__dirname, "..");
const CONFIG_PATH = path.join(PROJECT_ROOT, "data", "config.json");
const START_VBS = path.join(PROJECT_ROOT, "Start Project AGY.vbs");
const ICON_PATH = path.join(__dirname, "icon.png");
const ICON_STORM_PATH = path.join(__dirname, "icon-storm.png");

function readAppVersion() {
  try {
    const initPath = path.join(PROJECT_ROOT, "core", "__init__.py");
    if (fs.existsSync(initPath)) {
      const txt = fs.readFileSync(initPath, "utf8");
      const m = txt.match(/__version__\s*=\s*["']([^"']+)["']/);
      if (m && m[1]) return m[1];
    }
  } catch {}
  return "2.4.7.2";
}
const APP_VERSION = readAppVersion();

let mainWindow = null;
let tray = null;
let isQuitting = false;

function readConfig() {
  try {
    if (fs.existsSync(CONFIG_PATH)) {
      const rawText = fs.readFileSync(CONFIG_PATH, "utf8").replace(/^\uFEFF/, "");
      const raw = JSON.parse(rawText);
      return raw && typeof raw === "object" ? raw : {};
    }
  } catch {}
  return {};
}

function getHubInfo() {
  const cfg = readConfig();
  const rawPort = Number(cfg.port);
  const port = Number.isInteger(rawPort) && rawPort > 0 && rawPort <= 65535 ? rawPort : 8765;
  const theme = String(cfg.theme || cfg.edition || "agy").toLowerCase() === "agystorm" ? "agystorm" : "agy";
  const accent = theme === "agystorm" ? "#7A14FF" : "#E61C1D";
  return { port, url: `http://127.0.0.1:${port}/`, healthUrl: `http://127.0.0.1:${port}/health`, theme, accent };
}

function checkHealth(url, timeoutMs = 1500) {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout: timeoutMs }, (res) => {
      res.resume();
      resolve(res.statusCode >= 200 && res.statusCode < 300);
    });
    req.on("timeout", () => {
      req.destroy();
      resolve(false);
    });
    req.on("error", () => resolve(false));
  });
}

function spawnBackendIfAvailable(theme) {
  try {
    const scriptName = theme === "agystorm" ? "Start Project AGYstorm.vbs" : "Start Project AGY.vbs";
    const vbsPath = path.join(PROJECT_ROOT, scriptName);
    const chosen = fs.existsSync(vbsPath) ? vbsPath : START_VBS;
    if (process.platform === "win32" && fs.existsSync(chosen)) {
      const child = spawn("wscript.exe", [chosen], {
        cwd: PROJECT_ROOT,
        detached: true,
        stdio: "ignore",
      });
      child.on("error", () => {});
      child.unref();
      return true;
    }
  } catch {}
  return false;
}

function splashHtml(accent, message) {
  const safeMsg = String(message || "Starting Project AGY...").replace(/[<>&]/g, "");
  return (
    "data:text/html;charset=utf-8," +
    encodeURIComponent(
      `<!DOCTYPE html><html><head><meta charset="utf-8"><style>` +
        `body{margin:0;height:100vh;display:grid;place-items:center;background:#050507;color:#F7F5F4;font-family:'Segoe UI',system-ui,sans-serif;}` +
        `.box{text-align:center;display:flex;flex-direction:column;align-items:center;gap:14px;}` +
        `.logo{width:56px;height:56px;border-radius:16px;background:${accent};color:#050507;font-weight:900;font-size:18px;display:grid;place-items:center;box-shadow:0 12px 32px ${accent}55;}` +
        `.spin{width:22px;height:22px;border:2.5px solid rgba(255,255,255,.15);border-top-color:${accent};border-radius:50%;animation:s .8s linear infinite;}` +
        `@keyframes s{to{transform:rotate(360deg)}}` +
        `.sub{font-size:13px;color:#9D9696;}` +
        `</style></head><body><div class="box"><div class="logo">AGY</div>` +
        `<strong>AgyHub <span style="opacity:.6;font-weight:500;font-size:12px">v${APP_VERSION}</span></strong><div class="spin"></div><div class="sub">${safeMsg}</div></div></body></html>`
    )
  );
}

function errorHtml(accent, url) {
  const safeUrl = String(url).replace(/[<>&"']/g, "");
  return (
    "data:text/html;charset=utf-8," +
    encodeURIComponent(
      `<!DOCTYPE html><html><head><meta charset="utf-8"><style>` +
        `body{margin:0;height:100vh;display:grid;place-items:center;background:#050507;color:#F7F5F4;font-family:'Segoe UI',system-ui,sans-serif;}` +
        `.box{max-width:440px;text-align:center;padding:28px;border-radius:16px;background:#0e0d11;border:1px solid ${accent}44;}` +
        `button{margin-top:16px;padding:9px 18px;border-radius:10px;border:none;background:${accent};color:#fff;font-weight:700;cursor:pointer;}` +
        `p{color:#9D9696;font-size:13px;line-height:1.5;}` +
        `</style></head><body><div class="box"><h2>AgyHub Offline</h2>` +
        `<p>Project AGY server is not responding at <code>${safeUrl}</code>.<br/>Start <b>Start Project AGY.bat</b> or press Retry.</p>` +
        `<button onclick="location.href='${safeUrl}'">Retry</button></div></body></html>`
    )
  );
}

function resolveIcon(theme) {
  const preferred = theme === "agystorm" && fs.existsSync(ICON_STORM_PATH) ? ICON_STORM_PATH : ICON_PATH;
  if (fs.existsSync(preferred)) {
    return nativeImage.createFromPath(preferred);
  }
  return undefined;
}

function createTray(hub) {
  if (process.argv.includes("--no-tray") || tray) return;
  const img = resolveIcon(hub.theme);
  if (!img || img.isEmpty()) return;
  try {
    tray = new Tray(img.resize({ width: 16, height: 16 }));
    tray.setToolTip(`AgyHub v${APP_VERSION} — Project AGY`);
    const menu = Menu.buildFromTemplate([
      {
        label: "Open AgyHub",
        click: () => {
          if (mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.show();
            mainWindow.focus();
          }
        },
      },
      {
        label: "Reload",
        click: () => {
          if (mainWindow && !mainWindow.isDestroyed()) {
            const curHub = getHubInfo();
            mainWindow.loadURL(curHub.url).catch(() => {
              if (mainWindow && !mainWindow.isDestroyed()) {
                mainWindow.loadURL(errorHtml(curHub.accent, curHub.url)).catch(() => {});
              }
            });
          }
        },
      },
      { type: "separator" },
      {
        label: "Quit AgyHub Window",
        click: () => {
          isQuitting = true;
          app.quit();
        },
      },
    ]);
    tray.setContextMenu(menu);
    tray.on("click", () => {
      if (!mainWindow || mainWindow.isDestroyed()) return;
      if (mainWindow.isMinimized()) mainWindow.restore();
      if (mainWindow.isVisible()) mainWindow.focus();
      else mainWindow.show();
    });
  } catch {}
}

async function waitForBackend(hub, maxWaitMs = 15000) {
  if (await checkHealth(hub.healthUrl, 1200)) return true;
  spawnBackendIfAvailable(hub.theme);
  const start = Date.now();
  while (Date.now() - start < maxWaitMs) {
    await new Promise((r) => setTimeout(r, 600));
    if (await checkHealth(hub.healthUrl, 1200)) return true;
  }
  return false;
}

async function createMainWindow() {
  const hub = getHubInfo();
  const icon = resolveIcon(hub.theme);
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 940,
    minHeight: 620,
    title: `AgyHub v${APP_VERSION} — Project AGY`,
    backgroundColor: "#050507",
    autoHideMenuBar: true,
    icon,
    titleBarStyle: process.platform === "win32" ? "hidden" : "default",
    titleBarOverlay:
      process.platform === "win32"
        ? { color: "#09090d", symbolColor: "#F7F5F4", height: 34 }
        : undefined,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  const allowedInternalUrls = new Set();
  const loadInternalDataUrl = async (dataUrl) => {
    allowedInternalUrls.add(dataUrl);
    try {
      await mainWindow.loadURL(dataUrl);
    } finally {
      setTimeout(() => allowedInternalUrls.delete(dataUrl), 5000);
    }
  };
  const allowedOrigin = new URL(hub.url).origin;
  const isLocalOrigin = (rawUrl) => {
    try {
      return new URL(rawUrl).origin === allowedOrigin;
    } catch {
      return false;
    }
  };
  const openSafeExternal = (rawUrl) => {
    try {
      const p = new URL(rawUrl).protocol;
      if (p === "http:" || p === "https:") {
        shell.openExternal(rawUrl).catch(() => {});
      }
    } catch {}
  };

  const attachGuards = (wc) => {
    wc.setWindowOpenHandler(({ url }) => {
      if (isLocalOrigin(url)) return { action: "allow" };
      openSafeExternal(url);
      return { action: "deny" };
    });
    const guardNavigation = (event, url) => {
      if (isLocalOrigin(url) || allowedInternalUrls.has(url)) return;
      event.preventDefault();
      openSafeExternal(url);
    };
    wc.on("will-navigate", guardNavigation);
    wc.on("will-redirect", guardNavigation);
    wc.on("did-create-window", (childWin) => attachGuards(childWin.webContents));
  };
  attachGuards(mainWindow.webContents);

  mainWindow.webContents.on("before-input-event", (event, input) => {
    if (input.type !== "keyDown") return;
    if (input.key === "F5" || (input.control && input.key.toLowerCase() === "r")) {
      mainWindow.webContents.reloadIgnoringCache();
      event.preventDefault();
    } else if (input.key === "F12") {
      mainWindow.webContents.toggleDevTools();
      event.preventDefault();
    } else if (input.control && input.key.toLowerCase() === "q") {
      isQuitting = true;
      app.quit();
      event.preventDefault();
    }
  });

  mainWindow.on("close", (event) => {
    if (!isQuitting && tray && !process.argv.includes("--no-tray")) {
      event.preventDefault();
      mainWindow.hide();
    }
  });

  createTray(hub);

  const online = await checkHealth(hub.healthUrl, 1000);
  if (online) {
    try {
      await mainWindow.loadURL(hub.url);
      return;
    } catch {
      if (mainWindow && !mainWindow.isDestroyed()) {
        await loadInternalDataUrl(errorHtml(hub.accent, hub.url)).catch(() => {});
      }
      return;
    }
  }

  await loadInternalDataUrl(splashHtml(hub.accent, "Launching Project AGY backend...")).catch(() => {});
  const ready = await waitForBackend(hub, 15000);
  if (mainWindow && !mainWindow.isDestroyed()) {
    try {
      if (ready) await mainWindow.loadURL(hub.url);
      else await loadInternalDataUrl(errorHtml(hub.accent, hub.url));
    } catch {
      await loadInternalDataUrl(errorHtml(hub.accent, hub.url)).catch(() => {});
    }
  }
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
  });

  app.whenReady().then(createMainWindow).catch(() => {
    app.quit();
  });

  app.on("before-quit", () => {
    isQuitting = true;
  });

  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") app.quit();
  });
}
