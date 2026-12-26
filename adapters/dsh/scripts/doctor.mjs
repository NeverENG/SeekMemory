#!/usr/bin/env node
/** Read-only Gateway checks. Print only fixed messages, validated counts and dates. */
import { homedir } from 'node:os';
import path from 'node:path';
import { normalize } from '../src/config.js';
import { KernelClient } from '../src/kernel-client.js';

const usage = '用法  node scripts/doctor.mjs [--runtime 文件路径 | --data-dir 内核目录]';
const help = {
  no_runtime_file: '找不到 runtime.json。请先启动本机 Gateway，再用 --runtime 指定插件配置中的 runtimePath。',
  bad_runtime_file: 'runtime.json 格式无效。请重启 Gateway 重新生成，勿手动复制令牌。',
  kernel_down: '连接失败。请检查 Gateway 是否运行及 runtimePath 是否指向当前实例。',
  timeout: '请求超时。请稍后重试并检查 Gateway 队列和资源占用。',
  http_401: '鉴权失败。请确认插件和 Gateway 使用同一份最新的 runtime.json。',
  contract_mismatch: '契约版本不匹配。请更新适配器或 Gateway 至兼容版本。',
  http_503: '服务尚未就绪。请等待 Gateway 完成启动后重试。',
};

function fail(reason) {
  console.error('检查未通过  ' + (help[reason] ?? '响应异常。请检查本机 Gateway 版本、服务状态和配置。'));
  return 1;
}

const count = value => Number.isSafeInteger(value) && value >= 0;
const amount = value => count(value) ? String(value) : '未知';

function activity(data) {
  if (data?.gateway?.ready !== true || !Array.isArray(data?.platforms)) {
    return fail(data?.gateway?.ready === false ? 'http_503' : 'bad_json');
  }
  const queue = data.gateway.queue;
  console.log('Gateway 请求队列  ' + amount(queue?.depth) + '/' + amount(queue?.max));
  const row = data.platforms.find(item => item?.platform === 'dsh');
  if (!row) {
    console.log('本次启动后暂无 DSH 活动。请在 DSH 发一条消息后重试，仍为空请核对插件加载和 runtimePath。');
    return 0;
  }
  if (!['ok', 'error'].includes(row.health) || !count(row.requests) || !count(row.errors)
      || !Number.isFinite(row.last_seen_at) || row.last_seen_at < 0 || row.last_seen_at > 8.64e12) {
    return fail('bad_json');
  }
  console.log('DSH 最近业务请求  ' + new Date(row.last_seen_at * 1000).toISOString()
    + '  HTTP ' + amount(row.last_status) + (row.health === 'ok' ? ' 成功' : ' 失败'));
  const labels = { requests: '请求', errors: '请求失败', captures: '捕获', recalls: '召回',
    deliveries: '交付', host_errors: '宿主错误', extractions: '抽取提交' };
  console.log('本次启动后  ' + Object.entries(labels).map(([key, label]) => label + ' ' + amount(row[key])).join('  '));
  if (row.health === 'error') {
    console.error(row.last_status === 403 ? '请核对 DSH 的 subjectKey 与内核 owner_umo。'
      : '请核对 DSH 插件配置和 Gateway 服务状态，在 DSH 重试后再检查。');
    return 1;
  }
  return 0;
}

async function main(args) {
  if (args.length === 1 && args[0] === '--help') {
    console.log(usage);
    return 0;
  }
  if (args.length && (args.length !== 2 || !['--runtime', '--data-dir'].includes(args[0]) || !args[1].trim())) {
    console.error(usage);
    return 2;
  }
  const file = args[0] === '--runtime' ? args[1] : path.join(args[1] || path.join(homedir(), '.seekmemory', 'kernel'), 'runtime.json');
  const client = new KernelClient(normalize({ runtimePath: path.resolve(file) }));
  const health = await client.health();
  if (!health.ok) return fail(health.reason);
  if (health.data?.ok !== true || health.data.ready === false) return fail('http_503');
  console.log('本机 Gateway 可达，契约匹配。');
  const status = await client.status();
  if (!status.ok) return fail(status.reason);
  if (!status.data || typeof status.data !== 'object' || Array.isArray(status.data)) return fail('bad_json');
  const pending = status.data.progress?.pending;
  console.log('鉴权通过。内核待抽取消息  ' + amount(pending));
  if (count(pending) && pending > 0) {
    console.log('若长期积压，请核对宿主抽取配置 extractEnabled、llmProvider 和 llmModel。');
  }
  if (status.data.ledger_valid === false) {
    console.error('账本校验未通过，请保留备份并检查内核数据。');
  }
  const platforms = await client.platforms();
  if (platforms.reason === 'http_404') {
    console.log('此版 Gateway 暂无 /platforms。可继续使用基础功能，升级后再查看 DSH 活动。');
  } else if (!platforms.ok) {
    return fail(platforms.reason);
  } else if (activity(platforms.data) !== 0) {
    return 1;
  }
  return status.data.ledger_valid === false ? 1 : 0;
}

process.exitCode = await main(process.argv.slice(2)).catch(() => fail('exception'));
