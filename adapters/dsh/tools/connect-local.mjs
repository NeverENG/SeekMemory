/** Wire a single-user DSH profile to the local gateway without copying credentials. */
import { spawnSync } from 'node:child_process';
import { existsSync, lstatSync, mkdirSync, readFileSync, realpathSync,
  renameSync, rmSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const [profile, runtime] = process.argv.slice(2);
const plugin = fileURLToPath(new URL('../', import.meta.url));
const home = path.resolve(process.env.DSH_HOME || path.join(homedir(), '.dsh'));
const name = 'dsh-seekmemory';

function connect() {
  const [major, minor] = process.versions.node.split('.').map(Number);
  if (major < 22 || (major === 22 && minor < 16)) throw Error('需要 Node.js 22.16+。');
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]*$/.test(profile || '') || !runtime || !path.isAbsolute(runtime)) {
    throw Error('请指定 DSH 配置名称和绝对 runtime.json 路径。');
  }
  const dir = path.join(home, 'profiles', profile);
  const pkg = path.join(dir, 'package.json');
  const patch = path.join(dir, 'cordis.patch.yml');
  const link = path.join(dir, 'node_modules', name);
  if (!existsSync(pkg)) throw Error('没有找到此 DSH 配置。请先启动对应的宿主创建配置。');
  const old = existsSync(patch) ? readFileSync(patch, 'utf8') : '';
  const block = [
    '- id: dsh-seekmemory',
    '  config:',
    '    runtimePath: ' + JSON.stringify(runtime),
    '    subjectMode: fixed',
    "    subjectKey: 'loopback:default'",
    '',
  ].join('\n');
  const manifest = JSON.parse(readFileSync(pkg, 'utf8'));
  const bundles = manifest.dsh?.profile?.bundles ?? [];
  if (!Array.isArray(bundles)) throw Error('无法识别 DSH bundles 配置，未修改。');
  const installed = bundles.includes(name);
  const entry = lstatSync(link, { throwIfNoEntry: false });
  if (entry || installed || manifest.dependencies?.[name] || old.includes(name)) {
    if (installed && old.endsWith(block) && existsSync(link) && realpathSync(link) === realpathSync(plugin)) {
      console.log('DSH 已配置同一本机网关。');
      return;
    }
    throw Error('已有 DSH 适配器或自定义连接，请按适配器说明核对并手动合并。');
  }

  // Only replace a stock empty sequence. Leave arbitrary YAML and expressions alone.
  const lines = old.split(/\r?\n/);
  const content = lines.filter(line => line.trim() && !line.trim().startsWith('#'));
  if (content.length && (content.length !== 1 || content[0].trim() !== '[]')) {
    throw Error('DSH 已有自定义补丁，未改动。请按 adapters/dsh/README.md 手动合并。');
  }
  const prefix = lines.filter(line => line.trim().startsWith('#')).join('\n');
  process.umask(0o077);
  const backup = path.join(home, 'seekmemory-backups');
  mkdirSync(backup, { recursive: true, mode: 0o700 });
  const tmp = patch + '.seekmemory-' + process.pid;
  writeFileSync(tmp, (prefix ? prefix + '\n' : '') + block, { flag: 'wx', mode: 0o600 });
  try {
    const result = spawnSync(process.execPath, [
      path.join(plugin, 'tools/install-profile.mjs'), '--plugin', plugin, '--profile', profile,
      '--backup-dir', backup, '--rollback-dir', backup,
    ], { stdio: 'inherit' });
    if (result.status !== 0) throw Error('DSH 安装未完成，请检查备份。');
    if ((existsSync(patch) ? readFileSync(patch, 'utf8') : '') !== old) {
      throw Error('安装期间配置发生变化。请从备份核对 package.json，未覆盖补丁。');
    }
    renameSync(tmp, patch);
  } finally {
    rmSync(tmp, { force: true });
  }
  console.log('已写入单用户 DSH 连接配置。网关启动后请重启对应宿主。');
}

try {
  connect();
} catch (error) {
  console.error(error instanceof SyntaxError ? 'DSH 配置格式异常。' : error.message);
  process.exitCode = 1;
}
