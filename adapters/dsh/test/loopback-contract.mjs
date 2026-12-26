import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { setTimeout as pause } from 'node:timers/promises';
import test from 'node:test';
import { normalize } from '../src/config.js';
import { KernelClient } from '../src/kernel-client.js';
import { RuntimeBridge, runtimeInput } from '../src/runtime-bridge.js';

const python = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const cli = fileURLToPath(new URL('../../../scripts/serve.py', import.meta.url));
const contract = fileURLToPath(new URL('../scripts/check-kernel-contract.mjs', import.meta.url));
const smoke = fileURLToPath(new URL('../scripts/smoke-contract.mjs', import.meta.url));

async function waitForEndpoint(read, status, { now = () => performance.now(), sleep = pause } = {}) {
  const deadline = now() + 10_000;
  while (now() < deadline) {
    const failure = status();
    if (failure) throw new Error(failure);
    let endpoint;
    try {
      endpoint = JSON.parse(read());
    } catch (error) {
      // Never echo malformed runtime.json contents or process output (credentials).
      if (error.code !== 'ENOENT' && !(error instanceof SyntaxError)) {
        throw new Error('Cannot read loopback discovery file');
      }
      await sleep(25);
      continue;
    }
    if (endpoint?.host_contract !== 1) throw new Error('Unexpected loopback host_contract (expected 1)');
    if (!Number.isInteger(endpoint.port) || endpoint.port <= 0 || endpoint.port > 65535) {
      throw new Error('Invalid loopback endpoint port');
    }
    return;
  }
  throw new Error('Loopback endpoint not published within 10 seconds');
}

async function startKernel(t) {
  const dir = mkdtempSync(path.join(tmpdir(), 'seekmemory-loopback-contract-'));
  const child = spawn(python, [cli, '--data-dir', dir, '--port', '0', '--quiet'], {
    stdio: 'ignore', windowsHide: true,
  });
  let failure;
  child.once('error', () => { failure = 'Loopback process could not start'; });
  const closed = new Promise(resolve => child.once('close', (code, signal) => {
    failure ||= 'Loopback exited before readiness (code=' + code + ', signal=' + signal + ')';
    resolve();
  }));
  t.after(async () => {
    child.kill();
    const force = setTimeout(() => child.kill('SIGKILL'), 2000);
    await closed;
    clearTimeout(force);
    rmSync(dir, { recursive: true, force: true });
  });
  const runtimePath = path.join(dir, 'runtime.json');
  await waitForEndpoint(() => readFileSync(runtimePath, 'utf8'), () => failure);
  return runtimePath;
}

test('discovery tolerates slow startup and distinguishes exit, timeout and incompatible endpoints', async () => {
  let elapsed = 0;
  const clock = { now: () => elapsed, sleep: async ms => { elapsed += ms; } };
  const running = () => null;
  await waitForEndpoint(() => elapsed < 3500 ? '{' : '{"host_contract":1,"port":1234}', running, clock);
  assert.ok(elapsed >= 3500);
  await assert.rejects(waitForEndpoint(() => '', () => 'early exit code=7', clock), /early exit code=7/);
  await assert.rejects(waitForEndpoint(() => '', running, clock), /not published/);
  await assert.rejects(waitForEndpoint(() => '{"host_contract":2}', running, clock), /host_contract/);
  await assert.rejects(waitForEndpoint(() => '{"host_contract":1}', running, clock), /port/);
});

test('real loopback commits a task but reports unextracted recall as incomplete',
  { timeout: 35_000 }, async (t) => {
    const runtimePath = await startKernel(t);
    const checked = spawnSync(process.execPath, [contract, '--runtime', runtimePath, '--subject', 'loopback:default'], {
      encoding: 'utf8', timeout: 10_000, windowsHide: true,
    });
    assert.equal(checked.status, 0, checked.stdout + checked.stderr);
    assert.match(checked.stdout, /ALL PASS/);
    const observed = spawnSync(process.execPath, [smoke, '--runtime', runtimePath, '--subject', 'loopback:default'], {
      encoding: 'utf8', timeout: 10_000, windowsHide: true,
    });
    assert.equal(observed.status, 2, observed.stdout + observed.stderr);
    assert.match(observed.stdout, /INCOMPLETE/);
    assert.doesNotMatch(observed.stdout, /ALL PASS/);
  });


test('real DSH loopback runtime keeps legacy Source identity and disclosed context',
  { timeout: 35_000 }, async (t) => {
    const runtimePath = await startKernel(t);
    const { config } = normalize({ runtimePath, captureTimeoutMs: 2000, recallTimeoutMs: 2000 });
    const client = new KernelClient({ config });
    const bridge = new RuntimeBridge(client);
    t.after(() => bridge.stop());
    const health = await client.health();
    assert.equal(health.data.runtime_contract, 1);
    assert.equal(health.data.runtime_gate_enabled, false);
    const subject = 'loopback:default';
    const sessionId = 'dsh-live-session';
    const eventTime = Date.parse('2026-11-05T00:00:00.000Z') / 1000;
    const input = runtimeInput({ sessionId, value: 'hello?', speakerId: subject,
      privateChat: true, eventTime, receivedAt: eventTime, eventId: 'live-u1' });
    const accepted = await bridge.event('accept_user', subject, { input, event_id: 'live-u1' });
    assert.equal(accepted.ok, true);
    assert.equal(accepted.data.decision.action, 'reply');
    assert.equal(accepted.data.turn_id, 'live-u1');
    const legacy = await client.capture({ subject_key: subject, session: sessionId,
      role: 'user', text: input.text, msg_id: 'live-u1', at: new Date(eventTime * 1000).toISOString() });
    assert.equal(legacy.ok, true);
    assert.equal(legacy.data.source_id, accepted.data.source_id);
    const reply = await bridge.event('record_reply', subject, {
      session_id: sessionId, text: 'hi', speaker_id: 'assistant', turn_id: 'live-a1',
      reply_to: accepted.data.source_id, at: '2026-11-05T00:00:05.000Z', recall_ids: [],
    });
    assert.equal(reply.ok, true);
    const oldReply = await client.capture({ subject_key: subject, session: sessionId, role: 'assistant',
      speaker: 'assistant', text: 'hi', msg_id: 'live-a1', at: '2026-11-05T00:00:05.000Z',
      reply_to: accepted.data.source_id });
    assert.equal(oldReply.data.source_id, reply.data.assistant_source_id);
    const context = await bridge.context(subject, { sessionId, value: 'hello?',
      speakerId: subject, privateChat: true, budgetChars: 2, k: 1 });
    assert.equal(context.ok, true);
    assert.equal(typeof context.data.text, 'string');
    assert.equal(typeof context.data.info, 'object');
    const foreign = await bridge.event('accept_user', 'other-owner', { input, event_id: 'forged' });
    assert.equal(foreign.ok, false);
    assert.equal(foreign.attempted, true);
    assert.equal(foreign.reason, 'http_403');
  });

test('DSH does not report an oversized capture as saved and accepts the next message',
  { timeout: 35_000 }, async (t) => {
    const runtimePath = await startKernel(t);
    const { config } = normalize({ runtimePath, captureTimeoutMs: 8000, recallTimeoutMs: 8000 });
    const client = new KernelClient({ config });
    const denied = await client.capture({ subject_key: 'loopback:default', role: 'user',
      session: 'dsh-ingress', msg_id: 'too-large', text: '中'.repeat(1_400_000) });
    assert.equal(denied.ok, false, 'oversized input cannot be acknowledged as persisted');
    assert.ok(['http_413', 'kernel_down'].includes(denied.reason),
      'early close with unread upload may surface as a connection reset, never a saved Source');
    const accepted = await client.capture({ subject_key: 'loopback:default', role: 'user',
      session: 'dsh-ingress', msg_id: 'next-valid', text: '正常消息' });
    assert.equal(accepted.ok, true, JSON.stringify(accepted));
    assert.ok(accepted.data.source_id);
    const pending = await client.plan('loopback:default');
    assert.equal(pending.ok, true);
    assert.deepEqual(pending.data.source_ids, [accepted.data.source_id],
      'rejected input must not appear among persisted extraction evidence');
  });

test('diagnostic reads real platform counts without adding synthetic activity', { timeout: 35_000 }, async t => {
  const runtimePath = await startKernel(t);
  const client = new KernelClient(normalize({ runtimePath }));
  const doctor = fileURLToPath(new URL('../scripts/doctor.mjs', import.meta.url));
  const check = () => {
    const result = spawnSync(process.execPath, [doctor, '--runtime', runtimePath], {
      encoding: 'utf8', timeout: 10_000, windowsHide: true,
    });
    assert.equal(result.status, 0, result.stdout + result.stderr);
    return result.stdout;
  };
  assert.match(check(), /暂无 DSH/);
  assert.equal((await client.recall({ query: 'hello', subjectKey: 'loopback:default' })).ok, true);
  assert.match(check(), /请求 1.*召回 1/);
  assert.match(check(), /请求 1.*召回 1/);
});
