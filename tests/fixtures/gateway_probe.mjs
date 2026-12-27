// Probe only the extracted adapter, including the module graph loaded by DSH.
import assert from 'node:assert/strict';
import { readFileSync, realpathSync } from 'node:fs';
import path from 'node:path';
import { createInterface } from 'node:readline';
import { pathToFileURL } from 'node:url';

const profile = path.resolve('profiles/web');
const plugin = path.join(profile, 'node_modules/dsh-seekmemory');
const lines = createInterface({ input: process.stdin });
let url;
for await (const line of lines) {
  if (line.startsWith('http://127.0.0.1:')) {
    url = new URL(line);
    break;
  }
}
process.stdin.destroy();
assert.ok(url?.hash.startsWith('#launch='), 'Dashboard launch was not requested');
assert.equal(realpathSync(plugin), realpathSync(path.join(process.argv[2], 'adapters/dsh')));
const load = name => import(pathToFileURL(path.join(plugin, 'src', name + '.js')).href);
assert.equal((await load('index')).name, 'dsh-seekmemory');
const { normalize } = await load('config');
const { KernelClient } = await load('kernel-client');
const patch = readFileSync(path.join(profile, 'cordis.patch.yml'), 'utf8');
const runtimePath = JSON.parse(patch.match(/runtimePath: (.+)/)[1]);
const subjectKey = patch.match(/subjectKey: '(.+)'/)[1];
assert.equal(runtimePath, realpathSync('.seekmemory/kernel/runtime.json'));

async function request(route, token, expected = 200) {
  const headers = { Origin: url.origin };
  if (token) headers.Authorization = 'Bearer ' + token;
  const response = await fetch(url.origin + route, {
    headers, redirect: 'error', signal: AbortSignal.timeout(5000),
    ...(route === '/api/launch' ? { method: 'POST', body: '{}' } : {}),
  });
  assert.equal(response.status, expected, route);
  return route === '/' ? response.text() : response.json();
}

assert.ok((await request('/')).includes('assets/app.js'));
await request('/api/activity', null, 401);
const ticket = url.hash.slice('#launch='.length);
const { token } = await request('/api/launch', ticket);
await request('/api/launch', ticket, 401);
assert.equal((await request('/api/manage/status', token)).ready, true);
const client = new KernelClient(normalize({ runtimePath, subjectKey }));
assert.equal((await client.capture({ subject_key: subjectKey, text: 'fixture' })).ok, true);
const activity = await request('/api/activity', token);
assert.equal(activity.dsh.captures, 1);
assert.equal(activity.pending, 1);
