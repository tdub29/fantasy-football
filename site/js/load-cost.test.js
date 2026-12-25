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

// account.js: a refresh that reuses scored weeks must equal one that fetches them all.
async function scoredWeeks() {
  const src = read('js/account.js'), boot = /\n  boot\(root\);/;
  assert.match(src, boot);
  const win = {};
  vm.runInNewContext(src.replace(boot, '\n  root.create = createAccounts;'),
    { window: win, setTimeout, clearTimeout, AbortController, DOMException });
  const n = 12, ids = Array.from({ length: n }, (_, i) => i + 1);
  const live = { week: 16, scored: 14, bump: 0, swap: 0, down: 0 };
  let clock = 1e12, calls = [];
  const answer = path => {
    if (path === '/state/nfl') return { season: '2026', league_season: '2026', week: live.week };
    if (path === '/user/u') return { user_id: 'u', username: 'u' };
    if (path.includes('/leagues/nfl/')) return [1, 2, 3, 4].map(i => ({ league_id: `L${i}`, name: `L${i}`, season: '2026', status: 'in_season',
      total_rosters: n, roster_positions: ['QB'], scoring_settings: {}, settings: { type: 2, playoff_week_start: 15, last_scored_leg: live.scored } }));
    if (path.endsWith('/users')) return ids.map(i => ({ user_id: `o${i}`, display_name: `T${i}` }));
    if (path.endsWith('/rosters')) return ids.map(i => ({ roster_id: i, owner_id: i === 1 ? 'u' : `o${i}`, players: [`p${i}`],
      settings: { wins: i, losses: live.scored - i, fpts: 1000 + i + live.bump } }));
    if (/\/(drafts|traded_picks)$/.test(path)) return [];
    const w = Number(path.split('/matchups/')[1]);
    if (w === live.down) return null;
    // `swap` is a pairing edit to that week.
    const order = w === live.swap ? [1, 3, 2, ...ids.slice(3)] : ids;
    return order.map((id, k) => ({ roster_id: id, matchup_id: (k >> 1) + 1, points: 100 + id + live.bump }));
  };
  const fetchFn = async url => {
    const path = url.split('/v1')[1], body = answer(path);
    calls.push(path);
    return { ok: body !== null, status: body === null ? 404 : 200, json: async () => structuredClone(body) };
  };
  const make = store => win.create({ now: () => clock, fetchFn,
    storage: { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: k => store.delete(k) } });
  const store = new Map();
  await make(store).connect('u');
  // One page load: a new instance from the saved snapshot, against a full pull of the same data.
  const load = async () => {
    const A = make(store), B = make(new Map(store));
    calls = [];
    await A.refresh({ force: true });
    const reused = calls;
    calls = [];
    await B.refresh({ force: true, full: true });
    const strip = ({ settled, ...rest }) => JSON.stringify(rest);
    return { same: strip(A.S.snap) === strip(B.S.snap), requests: reused.length, full: calls.length,
      weeks: reused.filter(p => p.startsWith('/league/L1/matchups/')).map(p => Number(p.split('/').pop())).sort((a, b) => a - b) };
  };
  clock += 6e5;
  assert.deepEqual(await load(), { same: true, requests: 23, full: 79, weeks: [16] });
  live.bump = 3.5;                       // stat correction to scored weeks: totals still move
  assert.deepEqual(await load(), { same: true, requests: 23, full: 79, weeks: [16] });
  live.swap = 3;                         // pairing edit to a scored week: lands once the day is up
  assert.equal((await load()).same, false);
  clock += 24 * 36e5;
  assert.deepEqual(await load(), { same: true, requests: 79, full: 79, weeks: [...ids, 13, 14, 16] });

  // Mid-season: in-progress, future and finished-but-unscored weeks are always fetched.
  store.clear();
  Object.assign(live, { week: 8, scored: 6, bump: 0, swap: 0 });
  await make(store).connect('u');
  const open = [7, 8, 9, 10, 11, 12, 13, 14];
  assert.deepEqual((await load()).weeks, open);
  live.swap = 9;                         // pairing edit to a future week
  const next = await load();
  assert.deepEqual([next.same, next.weeks], [true, open]);
  live.scored = 7;                       // week 7 was last pulled before it was scored: pull it once more
  assert.deepEqual((await load()).weeks, open);
  assert.deepEqual((await load()).weeks, open.slice(1));
  // A week that failed to load is never treated as settled.
  store.clear();
  live.down = 2;
  await make(store).connect('u');
  live.down = 0;
  const healed = await load();
  assert.deepEqual([healed.same, healed.weeks], [true, [2, ...open.slice(1)]]);
}

// app.js: a card opened before its data arrives waits, then opens once with every file read.
async function lateData() {
  const app = read('js/app.js').replace(/\r\n/g, '\n'), index = read('index.html');
  const cut = (from, to) => { const a = app.indexOf(from), b = app.indexOf(to, a); assert(a >= 0 && b > a, from); return app.slice(a, b); };
  const src = cut('  const _seasonLoads = {};', '  const loadAdvancedSeason') + cut('  let _cardOpens = 0;', '  window.openPlayerDetail');
  const start = () => {
    const window = { PLAYERS: { 1: { id: '1' }, 2: { id: '2' } } }, opened = [], tags = [];
    const document = { createElement: () => ({ remove() {} }), head: { appendChild: t => tags.push(t) }, body: { appendChild: m => opened.push(m) } };
    const location = { hash: '#a' };
    const api = new Function('window', 'document', 'location', 'rankIndex', 'norm', 'sleeperIdForFuzzy', 'playerModal',
      `${src}; return { LATE_DATA, CARD_DATA, openPlayerDetail };`)(window, document, location,
      () => ({ bySleeperId: new Map(), byName: new Map() }), x => x, () => null,
      (name) => [name, ...['HISTORY', 'CONTEXT', 'CONTRACTS', 'KTC_HISTORY'].filter(k => window[k])]);
    const arrive = t => { vm.runInNewContext(read(t.src), { window }); t.onload(); };
    return { ...api, window, opened, tags, location, arrive };
  };
  const all = ['HISTORY', 'CONTEXT', 'CONTRACTS', 'KTC_HISTORY'];
  let s = start();
  for (const f in s.LATE_DATA) assert(!index.includes(`src="data/${f}`), `${f} must not block first paint`);
  s.openPlayerDetail('A', '1');
  s.openPlayerDetail('B', '2');
  assert.deepEqual([s.opened.length, s.tags.length], [0, 4], 'waits, and asks for each file once');
  s.tags.forEach(s.arrive);
  await settle();
  assert.deepEqual(s.opened, [['B', ...all]], 'only the last click opens, with every section');
  s.openPlayerDetail('A', '1');
  assert.deepEqual(s.opened[1], ['A', ...all], 'opens at once when the data is in');
  s = start();
  s.openPlayerDetail('A', '1');
  s.tags.slice(1).forEach(s.arrive);
  s.tags[0].onerror();
  await settle();
  assert.deepEqual(s.opened, [['A', ...all.slice(1)]], 'a failed file only drops its own section');
  s = start();
  s.openPlayerDetail('A', '1');
  s.location.hash = '#b';
  s.tags.forEach(s.arrive);
  await settle();
  assert.equal(s.opened.length, 0, 'no card over a page the reader moved on to');
}

(async () => {
  await serviceWorker();
  await lateData();
  await scoredWeeks();
  console.log('load-cost: ok');
})().catch(e => { console.error(e); process.exit(1); });
