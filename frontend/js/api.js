/** Fetch JSON from a BolDukaan endpoint with the usual fetch options. */
export async function api(path, init) {
  const response = await fetch(path, init);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = [data?.detail, data?.error].find((value) => typeof value === 'string');
    const error = new Error(message ?? `Server error ${response.status}.`);
    error.status = response.status;
    throw error;
  }
  return data;
}

export const endpoints = {
  state: () => api('/api/state'),
  config: () => api('/api/config'),
  command: (text, { source, language, id }) => api('/api/command', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, source, language, id }),
  }),
  reset: () => api('/api/reset', { method: 'POST' }),
};
