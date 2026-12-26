/** Only return fixed states and validated numbers to presentation code. */
import { normalize } from './config.js';
import { KernelClient } from './kernel-client.js';

const number = value => Number.isSafeInteger(value) && value >= 0 ? value : null;
const reasons = new Set(['no_runtime_file', 'bad_runtime_file', 'kernel_down', 'timeout',
  'http_401', 'http_503', 'contract_mismatch']);
const failure = reason => ({ state: reasons.has(reason) ? reason : 'bad_json' });

export async function snapshot(runtimePath) {
  const client = new KernelClient(normalize({ runtimePath }));
  const health = await client.health();
  if (!health.ok) return failure(health.reason);
  if (health.data?.ok !== true || health.data.ready === false) return failure('http_503');
  const status = await client.status();
  if (!status.ok) return failure(status.reason);
  if (!status.data || typeof status.data !== 'object' || Array.isArray(status.data)) return failure();
  const summary = { pending: number(status.data.progress?.pending), ledgerInvalid: status.data.ledger_valid === false };
  const platforms = await client.platforms();
  if (platforms.reason === 'http_404') return { ...summary, state: 'legacy' };
  if (!platforms.ok) return { ...summary, ...failure(platforms.reason) };
  const { gateway, platforms: rows } = platforms.data ?? {};
  if (gateway?.ready !== true || !Array.isArray(rows)) {
    return { ...summary, ...failure(gateway?.ready === false ? 'http_503' : 'bad_json') };
  }
  summary.depth = number(gateway.queue?.depth);
  summary.max = number(gateway.queue?.max);
  const row = rows.find(item => item?.platform === 'dsh');
  if (!row) return { ...summary, state: 'idle' };
  if (!['ok', 'error'].includes(row.health) || number(row.requests) === null || number(row.errors) === null
      || !Number.isFinite(row.last_seen_at) || row.last_seen_at < 0 || row.last_seen_at > 8.64e12) {
    return { ...summary, ...failure() };
  }
  for (const key of ['requests', 'errors', 'captures', 'recalls', 'deliveries', 'host_errors', 'extractions', 'last_status']) {
    summary[key] = number(row[key]);
  }
  return { ...summary, state: row.health, last_seen_at: row.last_seen_at };
}
