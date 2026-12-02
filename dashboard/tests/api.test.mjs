import test from 'node:test';
import assert from 'node:assert/strict';
import { ApiClient } from '../src/api.ts';

function fixture() {
  let now = 100, batch = 'one', fail = false;
  const calls = [], changes = [];
  const fetcher = async path => {
    calls.push(path);
    return new Response(JSON.stringify(fail ? { detail: 'Temporarily offline' } : { snapshot: { batch_id: batch }, value: path }), { status: fail ? 503 : 200 });
  };
  const client = new ApiClient(fetcher, () => now, () => changes.push(batch));
  return { client, calls, changes, advance: ms => now += ms, publish: v => batch = v, fail: v => fail = v };
}

test('revisiting pages and filters reuses cached responses', async () => {
  const { client, calls } = fixture();
  const first = await client.request('dashboard?grain=monthly');
  await client.request('datasets');
  assert.equal(await client.request('dashboard?grain=monthly'), first);
  assert.equal(calls.length, 3); // metadata, dashboard, catalog
});

test('native browser fetch receives its global receiver', async () => {
  const client = new ApiClient(function () {
    assert.equal(this, globalThis);
    return Promise.resolve(new Response(JSON.stringify({ snapshot: { batch_id: 'one' } })));
  });
  assert.equal((await client.request('snapshot')).snapshot.batch_id, 'one');
});

test('all cache entries expire with the shared 60-second publication check', async () => {
  const f = fixture();
  await f.client.request('dashboard');
  f.advance(59_000);
  await f.client.request('dashboard?grain=quarterly');
  f.publish('two');
  f.advance(1_001);
  assert.equal((await f.client.request('dashboard?grain=quarterly')).snapshot.batch_id, 'two');
  assert.equal(f.calls.filter(p => p === '/api/snapshot').length, 2);
  assert.equal(f.calls.filter(p => p.includes('quarterly')).length, 2);
});

test('Refresh checks publication before reloading the active response', async () => {
  const f = fixture();
  await f.client.request('dashboard');
  f.publish('two');
  await f.client.refresh();
  const result = await f.client.request('dashboard');
  assert.equal(result.snapshot.batch_id, 'two');
  assert.deepEqual(f.calls.slice(-2), ['/api/snapshot?refresh=true', '/api/dashboard']);
  assert.equal(f.changes.length, 0); // Refresh's owner explicitly reloads the view.
});

test('observing a newer batch clears previously visited pages', async () => {
  const f = fixture();
  await f.client.request('dashboard');
  f.publish('two');
  await f.client.request('datasets/fact_billing/rows');
  assert.equal(f.client.peek('dashboard'), undefined);
  assert.deepEqual(f.changes, ['two']);
  assert.equal((await f.client.request('dashboard')).snapshot.batch_id, 'two');
});

test('failed requests are never cached', async () => {
  const f = fixture();
  await f.client.request('snapshot');
  f.fail(true);
  await assert.rejects(f.client.request('dashboard'), /Temporarily offline/);
  f.fail(false);
  await f.client.request('dashboard');
  assert.equal(f.calls.filter(p => p === '/api/dashboard').length, 2);
});

test('response cache is bounded to 50 entries with LRU eviction', async () => {
  const f = fixture();
  await f.client.request('dashboard?period=first');
  for (let i = 0; i < 50; i++) await f.client.request(`dashboard?period=${i}`);
  assert.equal(f.client.peek('dashboard?period=first'), undefined);
  assert.ok(f.client.peek('dashboard?period=49'));
  assert.equal([...Array(50).keys()].filter(i => f.client.peek(`dashboard?period=${i}`)).length, 50);
});

test('concurrent callers share requests and cancellation does not cancel other subscribers', async () => {
  let release;
  let calls = 0;
  const client = new ApiClient(async () => {
    calls++;
    return new Promise(resolve => release = () => resolve(new Response(JSON.stringify({ snapshot: { batch_id: 'one' } }))));
  });
  const controller = new AbortController();
  const first = client.request('snapshot', controller.signal);
  const second = client.request('snapshot');
  controller.abort();
  await assert.rejects(first, { name: 'AbortError' });
  release();
  assert.equal((await second).snapshot.batch_id, 'one');
  assert.equal(calls, 1);
});

test('a pre-refresh in-flight response cannot repopulate the cache', async () => {
  const waiting = [];
  const client = new ApiClient(async path => new Promise(resolve => waiting.push({ path, resolve })));
  const old = client.request('snapshot');
  const fresh = client.refresh();
  waiting[1].resolve(new Response(JSON.stringify({ snapshot: { batch_id: 'two' } })));
  await fresh;
  waiting[0].resolve(new Response(JSON.stringify({ snapshot: { batch_id: 'one' } })));
  await assert.rejects(old, { name: 'AbortError' });
  assert.equal(client.peek('snapshot').snapshot.batch_id, 'two');
});
