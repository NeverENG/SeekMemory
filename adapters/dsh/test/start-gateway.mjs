import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { setTimeout as pause } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { normalize } from '../src/config.js';
import { KernelClient } from '../src/kernel-client.js';

const python = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const cli = fileURLToPath(new URL('../../../scripts/start_gateway.py', import.meta.url));

test('one-command gateway wires DSH, reopens the same database and refuses foreign subjects',
  { timeout: 30000 }, async t => {
    const dir = mkdtempSync(path.join(tmpdir(), 'seek memory-'));
    const profile = path.join(dir, 'profiles', 'web');
    const db = path.join(dir, 'kernel');
    const env = { ...process.env, DSH_HOME: dir, HOME: dir, USERPROFILE: dir, XDG_CONFIG_HOME: dir };
    const args = ['-IBS', cli, '--data-dir', db, '--connect-dsh'];
    mkdirSync(profile, { recursive: true });
    const pkg = path.join(profile, 'package.json');
    const patch = path.join(profile, 'cordis.patch.yml');
    writeFileSync(pkg, '{}');

    let child, stopped;
    const stop = async () => {
      if (child?.exitCode === null && !child.signalCode) child.kill();
      await stopped;
    };
    t.after(async () => { await stop(); rmSync(dir, { recursive: true, force: true }); });
    const custom = '- id: other\n';
    writeFileSync(patch, custom);
    const first = spawnSync(python, args, { env, cwd: dir, timeout: 5000 });
    assert.equal(first.status, 1);
    assert.equal(readFileSync(pkg, 'utf8'), '{}');
    assert.equal(readFileSync(patch, 'utf8'), custom);
    writeFileSync(patch, '# default\n[]\n');
    const start = async () => {
      child = spawn(python, args, { env, cwd: dir, stdio: 'ignore' });
      stopped = new Promise(resolve => child.once('close', resolve));
      const deadline = Date.now() + 10000;
      const file = path.join(db, 'runtime.json');
      while (Date.now() < deadline && child.exitCode === null) {
        if (existsSync(file)) {
          const text = readFileSync(patch, 'utf8');
          const runtimePath = JSON.parse(text.match(/runtimePath: (.+)/)[1]);
          assert.equal(runtimePath, realpathSync(file));
          assert.match(text, /subjectMode: fixed/);
          const subjectKey = text.match(/subjectKey: '(.+)'/)[1];
          const client = new KernelClient(normalize({ runtimePath, subjectKey }));
          if ((await client.health()).ok) return { client, subjectKey };
        }
        await pause(40);
      }
      assert.fail('gateway did not become ready');
    };
    const { client, subjectKey } = await start();
    assert.equal((await client.status()).ok, true);
    assert.equal((await client.capture({ subject_key: 'other', text: 'no' })).reason, 'http_403');
    const text = '我周六去西湖骑车';
    const speaker = 'user(demo)';
    const captured = await client.capture({ subject_key: subjectKey, speaker, text });
    assert.equal(captured.ok, true);
    const plan = (await client.plan(subjectKey)).data;
    const fact = { level: 'fact', text, about: 'other', subject_kind: 'speaker',
      subject_id: speaker, evidence_source_ids: [captured.data.source_id], confidence: 1 };
    const result = await client.commit({ taskId: plan.task_id, chatResponse: { text: JSON.stringify([fact]) } });
    assert.equal(result.data.written, 1);
    const before = readFileSync(patch, 'utf8');
    await stop();
    const reopened = await start();
    const recall = await reopened.client.recall({ subjectKey, speaker, query: '周六去哪里骑车？' });
    assert.match(recall.data.block, /西湖/);
    assert.equal(readFileSync(patch, 'utf8'), before);
    assert.deepEqual(JSON.parse(readFileSync(pkg)).dsh.profile.bundles, ['dsh-seekmemory']);
    const status = spawnSync(python, [...args.slice(0,-1), '--status'], { env, cwd: dir, encoding: 'utf8' });
    assert.equal(status.status, 0);
    assert.match(status.stdout, /web.*已接入/);
    assert.match(status.stdout, /鉴权通过/);
    await stop();
    writeFileSync(patch, custom);
    const rejected = spawnSync(python, args, { env, cwd: dir, timeout: 5000 });
    assert.equal(rejected.status, 1);
    assert.equal(readFileSync(patch, 'utf8'), custom);
    const uninstall = () => spawnSync(python, [...args.slice(0,-1), '--uninstall'], { env, cwd: dir, timeout: 5000 });
    assert.notEqual(uninstall().status, 0);
    assert.equal(readFileSync(patch, 'utf8'), custom);
    writeFileSync(patch, before);
    assert.equal(uninstall().status, 0);
    assert.equal(readFileSync(pkg, 'utf8'), '{}');
    assert.equal(readFileSync(patch, 'utf8'), '# default\n[]\n');
    assert.equal(existsSync(path.join(profile, 'node_modules/dsh-seekmemory')), false);
    assert.ok(existsSync(path.join(db, 'memory.db')));
  });
