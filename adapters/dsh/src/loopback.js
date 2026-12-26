import { Agent, request } from 'node:http';

// Keep authenticated traffic off the host's global proxy/dispatcher. node:http
// never follows redirects. Neither a runtime file nor a response can select a host.
const local = new Agent({ keepAlive: true });

export function loopbackRequest(port, pathname, { method = 'GET', headers, body, signal } = {}) {
  return new Promise((resolve, reject) => {
    const number = Number(port);
    if (!Number.isInteger(number) || number < 1 || number > 65535) {
      reject(new Error('invalid loopback port'));
      return;
    }
    const req = request({
      agent: local, hostname: '127.0.0.1', port: number, path: pathname, method,
      headers: { ...headers, 'X-SeekMemory-Platform': 'dsh' },
      signal: signal ?? AbortSignal.timeout(5000),
    }, (res) => {
      // Legacy kernels sometimes declared a JSON body for an empty extraction plan.
      // A 204 has no payload. Never reuse a socket with unexpected trailing bytes.
      if (res.statusCode === 204) {
        resolve({ status: 204, text: '' });
        if (Number(res.headers['content-length']) > 0 || res.headers['transfer-encoding']) res.destroy();
        else res.resume();
        return;
      }
      const chunks = [];
      res.on('data', chunk => chunks.push(chunk));
      res.once('error', reject);
      res.once('end', () => resolve({ status: res.statusCode, text: Buffer.concat(chunks).toString('utf8') }));
    });
    req.once('error', reject);
    req.end(body);
  });
}
