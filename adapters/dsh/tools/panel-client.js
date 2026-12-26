const el = id => document.getElementById(id);
const show = (id, value) => { el(id).textContent = value ?? '—'; };
const states = {
  ok: ['网关在线，DSH 最近请求成功', '鉴权已通过。'],
  idle: ['网关在线，等待 DSH 活动', '在 DSH 发一条消息。若仍无活动，请核对适配器和连接路径。'],
  error: ['网关在线，DSH 最近请求失败', '请检查 DSH 插件配置并重试。'],
  legacy: ['网关在线，活动统计不可用', '当前版本未提供平台统计。'],
  no_runtime_file: ['未发现本机网关', '另开启动菜单，按回车启动网关。若已运行，请核对数据目录。'],
  kernel_down: ['网关连接中断', '请检查网关进程是否正在运行。'],
  http_401: ['鉴权失败', '请核对数据目录，确保适配器使用当前网关生成的连接文件。'],
  contract_mismatch: ['版本不兼容', '请更新网关或 DSH 适配器。'],
  http_503: ['网关尚未就绪', '等待启动完成后将自动更新。'],
  timeout: ['网关响应超时', '请检查本机负载。'],
  offline: ['面板服务已断开', '请重新打开启动菜单，选择图形面板。'],
};
function render(data) {
  const [title, hint] = states[data.state] ?? ['连接检查失败', '请检查网关版本和连接文件。'];
  document.body.classList.toggle('warn', !['ok', 'idle'].includes(data.state) || data.ledgerInvalid);
  show('state', title);
  el('warning').hidden = !data.ledgerInvalid;
  show('hint', data.last_status === 403 ? '请核对适配器与网关的单用户主体配置。' :
    hint + (data.pending > 0 ? ' 若积压持续，请检查宿主的模型和自动抽取配置。' : ''));
  for (const key of ['pending', 'requests', 'errors', 'captures', 'extractions', 'recalls', 'deliveries']) {
    show(key, data[key]);
  }
  show('queue', data.depth != null && data.max != null ? data.depth + ' / ' + data.max : null);
  show('last', data.last_seen_at != null ? '最近请求 ' + new Date(data.last_seen_at * 1000).toLocaleString()
    + ' · HTTP ' + (data.last_status ?? '—') : '暂无请求时间');
  show('updated', '检查于 ' + new Date().toLocaleTimeString() + ' · 每 3 秒刷新');
}
async function refresh() {
  if (el('refresh').disabled) return;
  el('refresh').disabled = true;
  try {
    const res = await fetch('snapshot', { signal: AbortSignal.timeout(8000) });
    if (!res.ok) throw Error();
    render(await res.json());
  } catch { render({ state: 'offline' }); }
  finally { el('refresh').disabled = false; }
}
el('refresh').onclick = refresh;
setInterval(() => { if (!document.hidden) refresh(); }, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
refresh();
