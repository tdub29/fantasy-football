// College prospects open a card built from their own model record, and that card leads with
// what differs player to player, not the round curve every player at a draft-only position shares.
// Run from the repo root: node site/js/prospect-cards.test.js
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const app = fs.readFileSync(path.join(__dirname, 'app.js'), 'utf8');
global.window = {};
for (const f of ['prospect-model.js', 'prospect-cut-model.js', 'prospect-sf-qb.js', 'rookie-slots.js', 'capital-ratings.js', 'mock-consensus.js']) require(path.join(__dirname, '..', 'data', f));
const M = window.PROSPECT_MODEL;
assert(M && M.college.length, 'prospect-model.js missing');

const start = app.indexOf('  // College prospect model (window.PROSPECT_MODEL)');
const end = app.indexOf('  // weather.js keys teams by nflverse code', start);
assert(start >= 0 && end > start, 'prospect model block missing');

const h = (tag, attrs, ...kids) => ({ tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter(k => k != null && k !== false),
  appendChild(n) { this.kids.push(n); }, set innerHTML(_) { this.kids = []; } });
const text = (n) => n == null ? '' : typeof n !== 'object' ? String(n) : n.kids.map(text).join(' ');
const find = (n, pred, out = []) => {
  if (n && typeof n === 'object') { if (pred(n)) out.push(n); n.kids.forEach(k => find(k, pred, out)); }
  return out;
};
const main = { kids: [], set innerHTML(_) { this.kids = []; }, appendChild(n) { this.kids.push(n); } };
const calls = [];
let league = null;
const svgNode = (tag) => ({ tag, attrs: {}, kids: [], setAttribute(k, v) { this.attrs[k] = v; }, append(...k) { this.kids.push(...k); } });
const env = {
  h, window, routeLeague: () => league, isLeagueHidden: () => false, $: () => main, gradeColor: (v) => `g${Math.floor(v)}`, navigate: () => {}, appendTable: (host, tbl) => host.kids.push(tbl),
  pmFold: (title, meta, node) => h('details', null, title, meta, node), breadcrumbs: () => null, pageHeader: () => null, tabBar: () => null,
  openPlayerDetail: (...a) => calls.push(['nfl', ...a]),
  playerModal: (...a) => { calls.push(['modal', ...a]); return null; },
  document: { body: { appendChild: () => {} }, createElementNS: (_, tag) => svgNode(tag) },
  playerShot: () => null, tablePlayerName: (name, pos, id, { tag, ...attrs }) => h(tag, attrs, name),
  history: { replaceState: (...a) => calls.push(['replace', ...a]) },
};
const { collegeProspectBlock, prospectModelBlock, viewProspects, pmPct, pmDraftSlots, pmSlotLabel } = new Function(...Object.keys(env),
  `${app.slice(start, end)}; return { collegeProspectBlock, prospectModelBlock, viewProspects, pmPct, pmDraftSlots, pmSlotLabel };`)(...Object.values(env));

// Every college player at every position and class gets a card, from his own record. A chance needs a
// mock pick to read the draft-slot curve at; without one the card says so and shows no number.
const HIT = { QB: 12, TE: 12, RB: 24, WR: 24 };
const mocked = window.CAPITAL_RATINGS.projected;
let priced = 0;
for (const r of M.college) {
  const t = text(collegeProspectBlock(r));
  assert(t.includes(`(${r.cls} eligible)`), `${r.n}: eligibility`);
  const chance = new RegExp(`${r.p}${HIT[r.p]} chance +<?[\\d.]+%`);
  if (mocked.players[r.cid]) { assert.match(t, chance, `${r.n}: his own top-finish chance`); priced++; }
  else {
    assert.doesNotMatch(t, chance, `${r.n}: no chance without a draft slot`);
    assert.match(t, r.cls === mocked.class ? /Prospect score +· +not in mocks/ : /Prospect score +· +no mock/, r.n);
  }
  assert(!/Sleeper/.test(t), `${r.n}: no Sleeper identity on a college card`);
}
assert(priced > 0, 'no college player carries a mock pick');
assert(new Set(M.college.map(r => r.cls)).size >= 2, 'both the next class and later classes are covered');

// One target everywhere (Trevor, 2026-10-11): the two top-finish chances, QB and TE at 6 and 12,
// RB and WR at 12 and 24. No odds at fixed picks, and no capital, profile or tier score.
const titles = (n) => find(n, x => x.attrs && x.attrs.title).map(x => x.attrs.title).join(' ');
for (const [p, c0, c1] of [['QB', 6, 12], ['TE', 6, 12], ['RB', 12, 24], ['WR', 12, 24]]) {
  const card = collegeProspectBlock(M.college.find(r => r.p === p));
  // The note that pre-draft accuracy is unvalidated belongs on the card; a pre-draft number does not.
  const all = (text(card) + titles(card)).replace('Pre-draft accuracy unvalidated', '');
  assert(all.includes(`${p}${c0} / ${p}${c1} = top-${c0} / top-${c1} ${p} PPR/G season`), p);
  assert.doesNotMatch(all, /If drafted|Capital|Profile %|College %|Pre-draft|hit rate|early-declare/, p);
}

// Table rows open the right card, by keyboard button or row click, for every position and class
// filter. The Class select is exactly All classes, the last 5 and last 10 drafted classes plus future,
// Future classes and each upcoming year (Trevor, 2026-10-05; the presets 2026-10-12). Future classes is the default; All classes adds every drafted class, whose rows open
// the NFL card. Legacy routes: 'next' and 'later' land on the matching year, 'rookies' and a drafted
// year on All classes.
const years = [...new Set(M.college.map(r => r.cls))].sort((a, b) => a - b);
const nfl = Object.values(M.nfl);
for (const pos of ['ALL', 'QB', 'RB', 'WR', 'TE']) {
  const at = (r) => pos === 'ALL' || r.p === pos;
  for (const mode of [undefined, 'all', 'future', 'next', 'later', 'rookies', String(M.season), ...years.map(String)]) {
    calls.length = 0;
    viewProspects(pos, mode);
    const hist = mode === 'all' || mode === 'rookies' || mode === String(M.season);
    const replaced = calls.filter(c => c[0] === 'replace').map(c => c[3]);
    if (mode === 'rookies' || mode === String(M.season)) assert.deepEqual(replaced, [`#prospects/${pos}/all`], `${pos} ${mode}: lands on All classes`);
    if (!mode || years.includes(Number(mode))) assert.deepEqual(replaced, [], `${pos} ${mode}: address kept`);
    const sel = find({ attrs: {}, kids: main.kids }, n => n.tag === 'select' && n.attrs['aria-label'] === 'Filter by draft class');
    assert.equal(sel.length, 1);
    const opts = find(sel[0], n => n.tag === 'option');
    assert.deepEqual(opts.map(o => text(o)), ['All classes', 'Last 5 + future', 'Last 10 + future', 'Future classes', ...years.map(String)], `${pos} ${mode}: class options`);
    assert.equal(opts.filter(o => o.attrs.selected === '').map(o => o.attrs.value).join(),
      hist ? 'all' : mode === 'next' ? String(M.season + 1) : mode === 'later' ? String(M.season + 2) : years.includes(Number(mode)) ? mode : 'future');
    const buttons = find({ attrs: {}, kids: main.kids }, n => n.tag === 'button' && /player-name-button/.test(n.attrs.class || ''));
    const rows = find({ attrs: {}, kids: main.kids }, n => n.tag === 'tr' && n.attrs.onclick);
    assert.equal(buttons.length, rows.length, `${pos} ${mode}: one name button per row`);
    const up = M.college.filter(at).length;
    if (hist) assert.equal(rows.length, up + nfl.filter(at).length, `${pos} ${mode}: every class, history included`);
    if (!mode || mode === 'future') assert.equal(rows.length, up, `${pos} ${mode}: upcoming only`);
    // Each table row opens its own card: drafted players the NFL card, college players their own.
    calls.length = 0;
    rows.forEach(r => r.attrs.onclick());
    buttons.forEach(b => b.attrs.onclick({ stopPropagation() {} }));
    assert.equal(calls.length, rows.length * 2);
    const want = mode === 'next' ? M.season + 1 : mode === 'later' ? M.season + 2 : Number(mode);
    for (const [kind, name, a, b, rec] of calls) {
      if (kind === 'nfl') {
        assert(hist, `${pos} ${mode}: drafted rows only under All classes`);
        assert.equal(M.nfl[a].n, name); if (pos !== 'ALL') assert.equal(M.nfl[a].p, pos);
        continue;
      }
      assert.equal(kind, 'modal');
      assert.equal(a, null); assert.equal(b, null);
      assert.equal(rec.n, name);
      assert(rec.cls > M.season, `${name}: upcoming class`);
      if (pos !== 'ALL') assert.equal(rec.p, pos, `${name}: right position`);
      if (years.includes(want)) assert.equal(rec.cls, want, `${name}: right class`);
    }
    if (hist) {
      const heads = find({ attrs: {}, kids: main.kids }, n => n.tag === 'th').map(text);
      assert(['Class', 'Pick', 'Best', 'Career best'].every(x => heads.some(t => t.startsWith(x))), `${pos} ${mode}: drafted rows are marked`);
      // One Pick column holds both: the name's title carries the real pick, and college rows wear a Future tag.
      assert.equal(find({ attrs: {}, kids: main.kids }, n => n.attrs.class === 'name-cell' && /\d{4} pick \d+$/.test(n.attrs.title)).length, nfl.filter(at).length, `${pos} ${mode}: drafted rows carry their pick`);
      assert.equal(find({ attrs: {}, kids: main.kids }, n => n.attrs.class === 'prm-future-tag').length, up, `${pos} ${mode}: college rows are tagged Future`);
    }
    assert.equal(find({ attrs: {}, kids: main.kids }, n => n.tag === 'table').length, rows.length ? 1 : 0, `${pos} ${mode}: one table`);
    // No explanation block above the table (Trevor, 2026-10-04): header, filters, then the board.
    assert.equal(find({ attrs: {}, kids: main.kids }, n => /prm-notes/.test(n.attrs.class || '')).length, 0, `${pos} ${mode}: no notes block`);
  }
}

// Rookie model cards stay reachable from the NFL player card.
assert.match(app, /prospectModelBlock\(sleeper\)/);
assert(Object.keys(M.nfl).length > 0, 'rookie model records still ship');
assert.match(app, /function playerModal\(name, ranked, sleeper, college = null\)/);
assert.match(app, /college \? collegeProspectBlock\(college\) : prospectModelBlock\(sleeper\)/);
assert.match(app, /\(college \? \[\] : activeExpertSources\(\)\)/);
assert.match(app, /college \? null : playerInfoBlock\(name, sleeper\)/);   // no namesake video intel

console.log('prospect-cards.test.js: all assertions passed');

// Card face (2026-10-10): hero band with logo and class rank, bio cells with listed size,
// a grades panel of bars and letters.
require(path.join(__dirname, '..', 'data', 'college-bio.js'));
require(path.join(__dirname, '..', 'data', 'prospect.js'));
for (const p of ['QB', 'RB', 'WR']) {
  const r = M.college.find(x => x.p === p && x.cls === 2027 && window.COLLEGE_BIO.players[x.cid]);
  const card = collegeProspectBlock(r);
  const head = find(card, n => n.attrs.class === 'prm-head')[0];
  assert(head, `${p} card has no header`);
  const t = text(head);
  assert.match(t, new RegExp(`Class rank ${p}[0-9]+ of [0-9]+ \\(2027\\)`), t);
  assert(find(head, n => n.tag === 'img').length, `${p} header lost the school logo`);
  const all = text(card);
  assert.match(all, /Height \d'\d+" +Weight \d+ lb/, all);
  assert(!/age today/.test(all) && !/NaN|undefined|Infinity/.test(all), all);
  assert(!/Draft-capital rating/.test(all), `${p}: no empty capital tile on a college card`);
  const grades = find(card, n => n.attrs.class === 'prm-grade');
  assert(grades.length >= 3, `${p}: grades panel`);
  assert(grades.every(g => /^[A-F][+-]?$|^·$/.test(text(g.kids[3]))), `${p}: letter per grade row`);
}

// Drafted players: hit or miss, best finish, and the rung reached, lit once.
const sid = (want) => Object.keys(M.nfl).find(id => M.nfl[id].out && want(M.nfl[id].out));
for (const [id, verdict] of [[sid(o => o[0] && o[2] <= 12), 'Hit'], [sid(o => !o[0] && o[2] > 40), 'No hit']]) {
  const me = M.nfl[id], card = prospectModelBlock({ id });
  assert.equal(text(find(card, n => /prm-verdict/.test(n.attrs.class || ''))[0]), verdict, me.n);
  assert.match(text(card), new RegExp(`Best finish, yrs [\\d-]+ ${me.p}${me.out[2]} `), me.n);
  const lit = find(card, n => /prm-bucket on/.test(n.attrs.class || '')).map(text);
  const cuts = { QB:[6, 12], TE:[6, 12], RB:[12, 24], WR:[12, 24] }[me.p];
  assert.deepEqual(lit, [verdict === 'Hit' ? `Top ${cuts.find(c => me.out[2] <= c)}` : `Below top ${cuts[1]}`], me.n);
}

// Superflex QB line: superflex leagues only, linked drafted QBs only, rounded to 5, never over 90%, and never
// below the card's own top-12 chance beyond rounding.
const sfLine = (id) => (text(prospectModelBlock({ id })).match(/Superflex: (under|about) (\d+)% chance/) || []).slice(1);
const qbs = Object.keys(M.nfl).filter(id => M.nfl[id].p === 'QB');
league = { is_superflex: false };
assert(qbs.every(id => !sfLine(id).length), 'no superflex line in a 1QB league');
league = { is_superflex: true };
let shown = 0;
for (const id of qbs) {
  const [word, v] = sfLine(id), me = M.nfl[id];
  if (me.nocfb) assert(!v, `${me.n}: untested population`);
  if (!v) continue;
  shown++;
  const top12 = Number(text(prospectModelBlock({ id })).match(/QB12 chance +(\d+)%/)[1]);
  assert(v % 5 === 0 && v <= 90 && (word === 'about' || v === '5'), `${me.n}: ${word} ${v}`);
  assert(Number(v) + 3 >= Math.min(90, top12), `${me.n}: top-24 ${v} under top-12 ${top12}`);
}
assert(shown > 60, `superflex line on ${shown} QBs`);
for (const p of ['RB', 'WR', 'TE']) assert(!sfLine(Object.keys(M.nfl).find(id => M.nfl[id].p === p)).length, `${p}: QB only`);
league = null;
// Mock draft: one slot per mocked player in every format, quarterbacks rise in superflex and tight ends in TEP.
{
  const cls = M.college.filter(r => r.cls === mocked.class), n = cls.filter(r => mocked.players[r.cid]).length;
  const S = Object.fromEntries(Object.keys(window.ROOKIE_SLOTS.slots).map(f => [f, pmDraftSlots(cls, f)]));
  for (const f in S) assert.deepEqual([...S[f].values()], Array.from({ length:n }, (_, i) => i + 1), f);
  const mean = (f, p) => { const v = cls.filter(r => r.p === p && S[f].has(r.cid)).map(r => S[f].get(r.cid)); return v.reduce((a, b) => a + b, 0) / v.length; };
  assert(mean('sf', 'QB') < mean('1qb', 'QB'), 'superflex lifts quarterbacks');
  for (const f of ['1qb', 'sf']) assert(mean(`${f}_tep`, 'TE') < mean(f, 'TE'), `${f}: TEP lifts tight ends`);
  assert.deepEqual([1, 3, 12, 13].map(pmSlotLabel), ['1.01', '1.03', '1.12', '2.01']);
}
console.log('prospect-cards.test.js: card face assertions passed');
