const visitorHeader = 'X-Boldukaan-Visitor';
let visitorStartup;

function startVisitor() {
  if (!visitorStartup) {
    const start = async () => {
      const response = await fetch('/api/visitor', { method: 'POST', headers: { [visitorHeader]: 'start' } });
      if (!response.ok) throw new Error('Demo dukaan nahi khuli.');
    };
    // Serialize a first visit across tabs as well as parallel requests in this page.
    visitorStartup = (navigator.locks ? navigator.locks.request('boldukaan-visitor', start) : start())
      .finally(() => { visitorStartup = undefined; });
  }
  return visitorStartup;
}

/** Fetch JSON from a BolDukaan endpoint with the usual fetch options. */
export async function api(path, init) {
  let response = await fetch(path, init);
  if ((!init?.method || init.method === 'GET') && response.status === 428
      && response.headers.get(visitorHeader) === 'required') {
    await startVisitor();
    response = await fetch(path, init);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = [data?.detail, data?.error].find((value) => typeof value === 'string');
    const error = new Error(message ?? `Server error ${response.status}.`);
    error.status = response.status;
    throw error;
  }
  return data;
}

export function post(path, body, { key } = {}) {
  key ??= Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('');
  const headers = { 'Idempotency-Key': key };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  return api(path, { method: 'POST', headers, body: JSON.stringify(body) });
}

export const endpoints = {
  state: (signal) => api('/api/state', { cache: 'no-store', signal }),
  config: (signal) => api('/api/config', { cache: 'no-store', signal }),
  command: (text, { source, language, id, pendingId }) => api('/api/command', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, source, language, id, pending_id: pendingId }),
  }),
  reset: () => api('/api/reset', { method: 'POST' }),
};
