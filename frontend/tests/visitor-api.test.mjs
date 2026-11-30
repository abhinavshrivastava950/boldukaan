import assert from 'node:assert/strict';
import { test } from 'node:test';
import { api } from '../js/api.js';

const visitorHeader = 'X-Boldukaan-Visitor';

function missingSession() {
  return Response.json({ detail: 'Open the app to start a fresh demo.' }, {
    status: 428, headers: { [visitorHeader]: 'required' },
  });
}

test('parallel initial reads share one visitor bootstrap', async (t) => {
  let ready = false;
  let starts = 0;
  t.mock.method(globalThis, 'fetch', async (path, init) => {
    if (path !== '/api/visitor') return ready ? Response.json({ path }) : missingSession();
    starts++;
    assert.equal(init.method, 'POST');
    assert.equal(init.headers[visitorHeader], 'start');
    await Promise.resolve();
    ready = true;
    return new Response(null, { status: 204 });
  });

  assert.deepEqual(await Promise.all([api('/api/state'), api('/api/config')]),
    [{ path: '/api/state' }, { path: '/api/config' }]);
  assert.equal(starts, 1);
});

test('an expired session never resends a write into a fresh shop', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => missingSession());
  await assert.rejects(api('/api/command', { method: 'POST' }), { status: 428 });
  assert.equal(fetch.mock.callCount(), 1);
});
