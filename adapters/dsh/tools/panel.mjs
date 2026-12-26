/** Ephemeral, local-only status viewer. Never opens the memory database. */
import { randomBytes } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { fileURLToPath } from 'node:url';
import { snapshot } from '../src/diagnostics.js';

export async function createPanel(runtimePath) {
  const prefix = '/' + randomBytes(24).toString('hex') + '/';
  const page = readFileSync(new URL('./panel.html', import.meta.url));
  const script = readFileSync(new URL('./panel-client.js', import.meta.url));
  let authority, cached, expires = 0;
  const server = createServer(async (req, res) => {
    res.setHeader('Cache-Control', 'no-store');
    res.setHeader('Referrer-Policy', 'no-referrer');
    res.setHeader('X-Content-Type-Options', 'nosniff');
    res.setHeader('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'");
    const reject = code => res.writeHead(code).end();
    if (req.headers.host !== authority || (req.headers.origin && req.headers.origin !== 'http://' + authority)
        || req.headers['sec-fetch-site'] === 'cross-site') return reject(403);
    if (req.method !== 'GET') return reject(405);
    if (req.url === prefix) return res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }).end(page);
    if (req.url === prefix + 'app.js') return res.writeHead(200, { 'Content-Type': 'text/javascript' }).end(script);
    if (req.url !== prefix + 'snapshot') return reject(404);
    if (Date.now() >= expires) {
      expires = Date.now() + 2000;
      cached = snapshot(runtimePath).catch(() => ({ state: 'bad_json' }));
    }
    res.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify(await cached));
  });
  await new Promise((resolve, reject) => server.once('error', reject).listen(0, '127.0.0.1', resolve));
  authority = '127.0.0.1:' + server.address().port;
  return { server, url: 'http://' + authority + prefix };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const panel = await createPanel(process.argv[2]);
  console.log(panel.url);
  process.stdin.on('end', () => { panel.server.closeAllConnections(); panel.server.close(); }).resume();
}
