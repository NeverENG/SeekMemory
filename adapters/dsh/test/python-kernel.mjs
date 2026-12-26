import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { setTimeout as pause } from 'node:timers/promises';

const python = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const cli = fileURLToPath(new URL('../../../scripts/serve.py', import.meta.url));

export async function waitForEndpoint(read, status, { now = () => performance.now(), sleep = pause } = {}) {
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

export async function startKernel(t) {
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
