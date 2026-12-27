/** Wire a single-user DSH profile to the local gateway without copying credentials. */
import { spawnSync } from 'node:child_process';
import { existsSync, lstatSync, mkdirSync, readFileSync, realpathSync,
  readdirSync, unlinkSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const [profile, runtime, action = 'connect'] = process.argv.slice(2);
const plugin = fileURLToPath(new URL('../', import.meta.url));
const home = path.resolve(process.env.DSH_HOME || path.join(homedir(), '.dsh'));
const name = 'dsh-seekmemory';

function stockPatch(old, block) {
  // Only replace a stock empty sequence. Leave arbitrary YAML and expressions alone.
  const lines = old.split(/\r?\n/);
  const content = lines.filter(line => line.trim() && !line.trim().startsWith('#'));
  if (content.length && (content.length !== 1 || content[0].trim() !== '[]')) {
    throw Error('DSH 已有自定义补丁，未改动。请按 adapters/dsh/README.md 手动合并。');
  }
  const prefix = lines.filter(line => line.trim().startsWith('#')).join('\n');
  return (prefix ? prefix + '\n' : '') + block;
}

// A backup is usable only when replaying our exact installation yields today's files.
function restore({ profile, pkg, patch, link, block, checkOnly }) {
  if (!lstatSync(link, { throwIfNoEntry: false })?.isSymbolicLink()
      || !existsSync(link) || realpathSync(link) !== realpathSync(plugin)) {
    throw Error('此配置没有链接当前源码，未卸载。');
  }
  const root = path.join(home, 'seekmemory-backups');
  const current = readFileSync(pkg, 'utf8');
  const config = readFileSync(patch, 'utf8');
  for (const item of readdirSync(root).sort().reverse()) {
    if (!item.startsWith('profile-' + profile + '-') || !/^\d{4}-\d{2}-\d{2}T/.test(item.slice(profile.length + 9))) continue;
    const dir = path.join(root, item);
    const original = readFileSync(path.join(dir, 'package.json'), 'utf8');
    const base = JSON.parse(original);
    base.dependencies ??= {};
    base.dsh ??= {};
    base.dsh.profile ??= {};
    base.dsh.profile.bundles ??= [];
    if (name in base.dependencies || base.dsh.profile.bundles.includes(name)) continue;
    base.dependencies[name] = 'link:' + path.resolve(plugin).replace(/\\/g, '/');
    base.dsh.profile.bundles.push(name);
    if (JSON.stringify(base, null, 2) + '\n' !== current) continue;
    const previous = path.join(dir, 'cordis.patch.yml');
    const old = existsSync(previous) ? readFileSync(previous, 'utf8') : null;
    if (stockPatch(old ?? '', block) !== config) continue;
    if (checkOnly) return;
    const save = (file, text) => {
      const tmp = file + '.restore-' + process.pid;
      writeFileSync(tmp, text, { flag: 'wx', mode: 0o600 });
      renameSync(tmp, file);
    };
    save(pkg, original);
    if (old === null) unlinkSync(patch);
    else save(patch, old);
    unlinkSync(link);
    console.log('已恢复 DSH 配置并移除源码链接。记忆库和备份已保留。');
    return;
  }
  throw Error('配置已更改或无匹配备份，未卸载。请手动核对。');
}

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
  if ([dir, pkg, patch, path.dirname(link)].some(p => lstatSync(p, { throwIfNoEntry: false })?.isSymbolicLink())) {
    throw Error('配置目录或文件是符号链接，请手动核对。');
  }
  const old = existsSync(patch) ? readFileSync(patch, 'utf8') : '';
  const block = [
    '- id: dsh-seekmemory',
    '  config:',
    '    runtimePath: ' + JSON.stringify(runtime),
    '    subjectMode: fixed',
    "    subjectKey: 'loopback:default'",
    '',
  ].join('\n');
  if (action === 'check' || action === 'uninstall') {
    return restore({ profile, pkg, patch, link, block, checkOnly: action === 'check' });
  }
  if (action !== 'connect') throw Error('未知操作。');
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

  const next = stockPatch(old, block);
  process.umask(0o077);
  const backup = path.join(home, 'seekmemory-backups');
  mkdirSync(backup, { recursive: true, mode: 0o700 });
  const tmp = patch + '.seekmemory-' + process.pid;
  writeFileSync(tmp, next, { flag: 'wx', mode: 0o600 });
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
