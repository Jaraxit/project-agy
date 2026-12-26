/**
 * Standalone loopback server for Pulse Console (e.g., second monitor or frameless browser window).
 * Usage: node standalone.mjs [--port 7799]
 */
import { createServer } from 'node:http';
import { getStaticAsset, handleHealth, handleStream, resolveAppDataDirs } from './backend.mjs';

const args = process.argv.slice(2);
const portIdx = args.indexOf('--port');
const requestedPort = portIdx >= 0 ? Number(args[portIdx + 1]) : Number(process.env.PULSE_PORT || 7799);
const HOST = '127.0.0.1';

const server = createServer((req, res) => {
  const url = new URL(req.url || '/', `http://${HOST}:${requestedPort}`);
  if (req.method !== 'GET') {
    res.writeHead(405, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ error: 'Method Not Allowed' }));
    return;
  }

  const asset = getStaticAsset(url.pathname);
  if (asset) {
    res.writeHead(200, {
      'Content-Type': asset.contentType,
      'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0',
      Pragma: 'no-cache',
      Expires: '0',
    });
    res.end(asset.body);
    return;
  }

  if (url.pathname === '/api/health') {
    res.writeHead(200, {
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0',
    });
    res.end(JSON.stringify(handleHealth()));
    return;
  }

  if (url.pathname === '/api/stream') {
    const params = Object.fromEntries(url.searchParams.entries());
    const payload = handleStream(params, process.env.ANTIGRAVITY_CONVERSATION_ID || '');
    res.writeHead(200, {
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0',
    });
    res.end(JSON.stringify(payload));
    return;
  }

  if (url.pathname === '/preload.js') {
    res.writeHead(200, { 'Content-Type': 'application/javascript' });
    res.end('// standalone mode');
    return;
  }

  res.writeHead(404);
  res.end('Not found');
});

function listen(port) {
  server.once('error', (err) => {
    if (err.code === 'EADDRINUSE' && port !== 0) {
      listen(0);
    } else {
      console.error('[pulse-console] failed to listen:', err);
      process.exit(1);
    }
  });
  server.listen(port, HOST, () => {
    const addr = server.address();
    console.log(`[pulse-console] standalone ready at http://${HOST}:${addr.port}`);
    console.log(`[pulse-console] watching app data: ${resolveAppDataDirs().join(', ') || '(none)'}`);
  });
}

listen(Number.isFinite(requestedPort) ? requestedPort : 7799);
