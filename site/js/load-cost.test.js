// Load-cost shortcuts must not change what the site ends up with.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const read = f => fs.readFileSync(`${__dirname}/../${f}`, 'utf8');
const settle = () => new Promise(r => setTimeout(r, 20));

// sw.js: an unchanged ETag skips the cache write; a changed or missing one still writes.
async function serviceWorker() {
  const store = new Map(), handlers = {};
  let puts = 0, next;
  const cache = {
    match: async r => store.get(r.url)?.clone(),
    put: async (r, resp) => { puts++; store.set(r.url, new Response(await resp.text(), { headers: resp.headers })); },
  };
  const self = { location: { origin: 'https://x' }, addEventListener: (k, f) => { handlers[k] = f; } };
  vm.runInNewContext(read('sw.js'), { self, URL, fetch: async () => next.clone(),
    caches: { open: async () => cache, match: r => cache.match(r) } });
  const hit = async (body, etag) => {
    next = new Response(body, { headers: etag ? { ETag: etag } : {} });
    let out;
    handlers.fetch({ request: { method: 'GET', url: 'https://x/a.js' }, respondWith: p => { out = p; } });
    const text = await (await out).text();
    await settle();
    assert.equal(text, body, 'the page always gets the network body');
    assert.equal(await store.get('https://x/a.js').clone().text(), body, 'the offline copy is current');
    return puts;
  };
  assert.equal(await hit('one', '"1"'), 1);
  assert.equal(await hit('one', '"1"'), 1, 'unchanged file is not rewritten');
  assert.equal(await hit('two', '"2"'), 2, 'changed file is rewritten');
  assert.equal(await hit('three'), 3, 'no ETag always writes');
  assert.equal(await hit('three'), 4, 'no ETag always writes');
}

(async () => {
  await serviceWorker();
  console.log('load-cost: ok');
})().catch(e => { console.error(e); process.exit(1); });
