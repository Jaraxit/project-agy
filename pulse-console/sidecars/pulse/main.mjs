/**
 * Antigravity Sidecar entrypoint for Pulse Console.
 * Strictly read-only: serves static UI + GET /api/stream + GET /api/health.
 * Sends strict no-store headers so Antigravity's webview never serves stale UI assets.
 */
import { SidecarApp, Response } from 'sidecar_sdk';
import { getStaticAsset, handleHealth, handleStream, resolveAppDataDirs } from './backend.mjs';

const NO_CACHE = {
  'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0',
  Pragma: 'no-cache',
  Expires: '0',
};

const app = new SidecarApp();

console.log(`[pulse-console] app data dirs: ${resolveAppDataDirs().join(', ') || '(none yet)'}`);

app.page('/', () => {
  const asset = getStaticAsset('/');
  return asset
    ? new Response(asset.body, { contentType: asset.contentType, headers: NO_CACHE })
    : new Response('Not found', { status: 404, headers: NO_CACHE });
});

for (const route of ['/styles.css', '/app.js']) {
  app.api(route, () => {
    const asset = getStaticAsset(route);
    return asset
      ? new Response(asset.body, { contentType: asset.contentType, headers: NO_CACHE })
      : new Response('Not found', { status: 404, headers: NO_CACHE });
  }, 'GET');
}

app.api('/api/health', () => new Response(JSON.stringify(handleHealth()), {
  contentType: 'application/json; charset=utf-8',
  headers: NO_CACHE,
}), 'GET');

app.api('/api/stream', (data) => new Response(JSON.stringify(handleStream(data || {}, app.config.conversationId || '')), {
  contentType: 'application/json; charset=utf-8',
  headers: NO_CACHE,
}), 'GET');

app.run();
