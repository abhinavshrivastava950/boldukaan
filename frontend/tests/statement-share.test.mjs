import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

const origin = 'https://boldukaan.example';
const manifest = JSON.parse(readFileSync(new URL('../manifest.json', import.meta.url), 'utf8'));
const worker = readFileSync(new URL('../sw.js', import.meta.url), 'utf8');

function harness() {
  const handlers = new Map();
  const stored = new Map();
  const urlOf = (key) => typeof key === 'string' ? key : key.url;
  const cache = {
    keys: async () => [...stored.keys()].map((url) => new Request(url)),
    match: async (key) => stored.get(urlOf(key))?.clone(),
    delete: async (key) => stored.delete(urlOf(key)),
    put: async (key, value) => stored.set(urlOf(key), value.clone()),
  };
  runInNewContext(worker, { self: { location: new URL(origin), addEventListener: handlers.set.bind(handlers) },
    caches: { open: async () => cache }, crypto, URL, URLSearchParams, Blob, File, Response });
  return {
    stored,
    async share(body) {
      const request = new Request(origin + manifest.share_target.action, { method: 'POST', body });
      Object.defineProperty(request, 'mode', { value: 'navigate' });
      let response;
      handlers.get('fetch')({ request, respondWith: (result) => { response = result; } });
      const result = await response;
      assert.equal(result.status, 303);
      return new URL(result.headers.get('location'));
    },
  };
}

test('share target stages one CSV for review in Galla without putting its contents in the URL', async () => {
  const { share, stored } = harness();
  const csv = 'timestamp,amount,reference\n2026-11-30T00:00:00,151.00,DEMO1511';
  assert.equal(manifest.share_target.enctype, 'multipart/form-data');
  const form = new FormData();
  form.set(manifest.share_target.params.files[0].name, new File([csv], 'bank.csv', { type: 'text/csv' }));
  const url = await share(form);
  assert.equal(url.searchParams.get('view'), 'galla');
  const id = new URLSearchParams(url.hash.slice(1)).get('statement');
  assert.match(id, /^[0-9a-f-]{36}$/);
  assert(!url.href.includes('DEMO1511'));
  const staged = stored.get(`${origin}/.shared-upi-statement/${id}`);
  assert.equal(await staged.text(), csv);
  assert(Number(staged.headers.get('X-Share-Expires')) > Date.now());
});

test('shares still accept SMS text and reject multiple and oversized files', async () => {
  const { share, stored } = harness();
  const text = new FormData();
  text.set('text', 'You received INR 151');
  assert.equal(new URLSearchParams((await share(text)).hash.slice(1)).get('share'), 'You received INR 151');
  const file = new File(['reference'], 'bank.csv', { type: 'text/csv' });
  const multiple = new FormData();
  multiple.append('statement', file);
  multiple.append('statement', file);
  assert.equal((await share(multiple)).hash, '#share-error=1');
  const large = new FormData();
  large.set('statement', new File(['x'.repeat(310_000)], 'large.csv'));
  assert.equal((await share(large)).hash, '#share-error=1');
  assert.equal(stored.size, 0);
});
