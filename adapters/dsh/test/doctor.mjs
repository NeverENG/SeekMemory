import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { createServer, get } from 'node:http';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { normalize } from '../src/config.js';
import { KernelClient } from '../src/kernel-client.js';

const cli = fileURLToPath(new URL('../scripts/doctor.mjs', import.meta.url));
const token = 'SYNTHETIC_DO_NOT_PRINT';
const row = { platform: 'dsh', requests: 5, captures: 2, recalls: 1, deliveries: 1,
  host_errors: 0, extractions: 1, errors: 0, health: 'ok', last_status: 200, last_seen_at: 1800000000 };

async function listen(t, handler) {
  const server = createServer(handler);
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => { server.closeAllConnections(); server.close(); });
  return server.address().port;
}

async function fixture(t, options = {}) {
  const dir = mkdtempSync(path.join(tmpdir(), 'dsh 测试 '));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const calls = [];
  const port = await listen(t, (req, res) => {
    calls.push([req.method, req.url, req.headers['x-seekmemory-platform'], req.headers.authorization === 'Bearer ' + token]);
    let reply = {};
    if (req.url === '/healthz') {
      reply = { ok: true, host_contract: 1, ready: true, version: token };
    } else if (req.url === '/status') {
      res.statusCode = options.status ?? 200;
      if (options.redirect) res.setHeader('Location', options.redirect);
      reply = { progress: { pending: 3 }, message: token };
    } else if (req.url === '/platforms') {
      res.statusCode = options.platformStatus ?? 200;
      reply = { gateway: { ready: true, queue: { depth: 0, max: 8 } }, platforms: options.rows ?? [row] };
    }
    res.end(JSON.stringify(reply));
  });
  const file = path.join(dir, 'runtime.json');
  writeFileSync(file, JSON.stringify({ port, token, host: 'invalid.example' }));
  const run = (args = ['--runtime', file], env = {}) => new Promise(resolve => {
    execFile(process.execPath, [cli, ...args], { timeout: 5000, env: { ...process.env, ...env } },
      (error, stdout, stderr) => resolve({ code: error?.code ?? 0, output: stdout + stderr }));
  });
  return { dir, file, calls, run };
}

test('doctor reads exactly three local probes with no body or credential output', async t => {
  const ctx = await fixture(t);
  const { code, output } = await ctx.run(['--data-dir', ctx.dir]);
  assert.equal(code, 0);
  assert.match(output, /捕获 2.*召回 1.*交付 1/);
  assert.match(output, /待抽取消息  3/);
  assert.ok(!output.includes(token));
  assert.deepEqual(ctx.calls, ['/healthz', '/status', '/platforms'].map(route => ['GET', route, 'dsh', true]));
});

test('old kernel, unused DSH, rejected credentials and rejected subjects are distinct', async t => {
  for (const [options, expected, status] of [
    [{ platformStatus: 404 }, /升级后/, 0],
    [{ rows: [{ ...row, platform: 'qq' }] }, /暂无 DSH/, 0],
    [{ status: 401 }, /鉴权失败/, 1],
    [{ rows: [{ ...row, health: 'error', last_status: 403 }] }, /subjectKey/, 1],
    [{ rows: [{ ...row, health: token }] }, /响应异常/, 1],
  ]) {
    const { code, output } = await (await fixture(t, options)).run();
    assert.equal(code, status);
    assert.match(output, expected);
    assert.ok(!output.includes(token));
  }
});

test('does not send tokens to proxies, redirects or arbitrary runtime port strings', async t => {
  let contacted = false;
  const sink = await listen(t, (_req, res) => { contacted = true; res.end(); });
  const proxy = 'http://127.0.0.1:' + sink;
  const ctx = await fixture(t, { status: 307, redirect: proxy });
  const { code, output } = await ctx.run(undefined, {
    NODE_USE_ENV_PROXY: '1', HTTP_PROXY: proxy, http_proxy: proxy, NO_PROXY: '', no_proxy: '',
  });
  assert.equal(code, 1);
  assert.ok(!output.includes(token));
  assert.equal(ctx.calls.length, 2);
  writeFileSync(ctx.file, JSON.stringify({ port: '1@127.0.0.1:' + sink, token }));
  assert.equal((await ctx.run()).code, 1);
  assert.equal(contacted, false);
});

test('every business route carries the same DSH label', async t => {
  const ctx = await fixture(t);
  const client = new KernelClient(normalize({ runtimePath: ctx.file }));
  for (const result of await Promise.all([
    client.capture({}), client.runtimeEvent({}), client.runtimeContext({}),
    client.recall({}), client.persona('subject'), client.plan('subject'), client.commit({}),
  ])) assert.equal(result.ok, true);
  assert.equal(ctx.calls.length, 7);
  assert.ok(ctx.calls.every(call => call[2] === 'dsh' && call[3]));
});

test('legacy 204 with a JSON body is treated as an empty plan and the next call succeeds', async t => {
  const port = await listen(t, (req, res) => {
    if (req.url.startsWith('/extract/plan')) {
      res.socket.end('HTTP/1.1 204 No Content\r\nContent-Length: 2\r\n\r\n{}');
    } else {
      res.end('{"ok":true,"host_contract":1}');
    }
  });
  const ctx = await fixture(t);
  writeFileSync(ctx.file, JSON.stringify({ port, token }));
  const client = new KernelClient(normalize({ runtimePath: ctx.file }));
  assert.deepEqual(await client.plan('owner'), { ok: true, data: null });
  assert.equal((await client.health()).ok, true);
});

test('browser panel exposes only aggregate diagnostics and rejects foreign or write requests', async t => {
  const { createPanel } = await import('../tools/panel.mjs');
  for (const [options, expected] of [[{}, 'ok'], [{ rows: [] }, 'idle'], [{ status: 401 }, 'http_401'],
    [{ platformStatus: 404 }, 'legacy'],
    [{ rows: [{ ...row, health: 'error', last_status: 403 }] }, 'error']]) {
    const ctx = await fixture(t, options);
    const panel = await createPanel(ctx.file);
    t.after(() => { panel.server.closeAllConnections(); panel.server.close(); });
    const home = await fetch(panel.url);
    assert.equal(home.status, 200);
    assert.match(home.headers.get('content-security-policy'), /frame-ancestors 'none'/);
    assert.equal(home.headers.get('cache-control'), 'no-store');
    assert.ok(!(await home.text()).includes(token));
    const url = panel.url + 'snapshot';
    assert.equal((await fetch(url, { method: 'POST' })).status, 405);
    assert.equal((await fetch(url, { headers: { Origin: 'https://example.org' } })).status, 403);
    const rejected = await new Promise((resolve, reject) => {
      get(url, { headers: { Host: 'example.org' } }, res => {
        res.resume();
        resolve(res.statusCode);
      }).on('error', reject);
    });
    assert.equal(rejected, 403);
    assert.equal((await fetch(new URL('/snapshot', url))).status, 404);
    assert.equal(ctx.calls.length, 0);
    const data = await (await fetch(url)).json();
    assert.equal(data.state, expected);
    assert.ok(!JSON.stringify(data).includes(token));
    if (expected === 'ok') {
      assert.equal(data.captures, 2);
      assert.equal(data.pending, 3);
    }
  }
});
