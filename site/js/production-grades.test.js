// Production grades on the prospect card: a percentile against drafted players at the position
// since 2010, a letter from bands in code, and the sample size, for the metrics public play-by-play
// computes; the model's other stats grade against its own drafted players. No value, no grade, never a zero.
// Run from the repo root: node site/js/production-grades.test.js
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const app = fs.readFileSync(path.join(__dirname, 'app.js'), 'utf8');
global.window = {};
for (const f of ['prospect-model.js', 'production-grades.js']) require(path.join(__dirname, '..', 'data', f));
const M = window.PROSPECT_MODEL, G = window.PRODUCTION_GRADES;
assert(M && G, 'prospect-model.js or production-grades.js missing');

const start = app.indexOf('  // College prospect model (window.PROSPECT_MODEL)');
const end = app.indexOf('  // weather.js keys teams by nflverse code', start);
assert(start >= 0 && end > start, 'prospect model block missing');
const h = (tag, attrs, ...kids) => ({ tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter(k => k != null && k !== false) });
const text = (n) => n == null ? '' : typeof n !== 'object' ? String(n) : n.kids.map(text).join(' ');
const find = (n, pred, out = []) => {
  if (n && typeof n === 'object') { if (pred(n)) out.push(n); n.kids.forEach(k => find(k, pred, out)); }
  return out;
};
const svgNode = (tag) => ({ tag, attrs: {}, kids: [], setAttribute(k, v) { this.attrs[k] = v; }, append(...k) { this.kids.push(...k); } });
const { pmPctile, pmGrade, collegeProspectBlock, prospectModelBlock } = new Function('h', 'window', 'gradeColor', 'document', 'pmFold', 'routeLeague',
  `${app.slice(start, end)}; return { pmPctile, pmGrade, collegeProspectBlock, prospectModelBlock };`)(
  h, window, () => 'c', { createElementNS: (_, tag) => svgNode(tag) }, (title, meta, node) => h('details', null, title, meta, node), () => null);

// One percentile function: mid-rank ties, and direction flips for lower-is-better metrics.
assert.equal(pmPctile([1, 2, 2, 3], 2), 50);
assert.equal(pmPctile([1, 2, 3, 4], 4), 88);
assert.equal(pmPctile([1, 2, 3, 4], 4, true), 13);
assert.equal(pmPctile([1, 2, 3, 4], 1, true), 88);
assert.equal(pmPctile([5, 5, 5], 5), 50);
assert.equal(pmPctile([5, 5, 5], 5, true), 50);
assert.equal(pmPctile([1, 2, 3], null), null);
assert.equal(pmPctile([], 2), null);
// The two directions mirror each other (each side rounds a half up, so a tie can sum to 101).
for (const v of [0, 1, 2.5, 4, 9]) assert(Math.abs(pmPctile([1, 2, 3, 4], v) + pmPctile([1, 2, 3, 4], v, true) - 100) <= 1);

// Bands: Dynasty Domain's letter map on the rounded decile; the reference size is the sample shown.
const ref = window.PRODUCTION_GRADES.ref.WR.dom;
assert.equal(pmGrade('WR', 'dom', ref[ref.length - 1]).g, 'A+');
assert.equal(pmGrade('WR', 'dom', ref[0]).g, 'F');
assert.equal(pmGrade('WR', 'dom', ref[0]).n, ref.length);
G.ref.X = { dom: Array.from({ length: 100 }, (_, i) => i + 1) };   // value v sits at percentile v - 0.5
assert.deepEqual([100, 95, 94, 85, 84, 55, 54, 5, 4, 1].map(v => pmGrade('X', 'dom', v).g),
  ['A+', 'A+', 'A', 'A', 'B+', 'B-', 'C+', 'D', 'F', 'F']);
delete G.ref.X;
// A stat with no public reference grades against the model's own drafted rows, and says so.
const comps = Object.values(M.nfl).filter(r => r.p === 'QB' && Number.isFinite(r.st?.comp));
const comp = pmGrade('QB', 'comp', 0.7);
assert.equal(comp.n, comps.length);
assert.match(comp.src, /^QBs the model scored, drafted \d{4}-\d{4}$/);
assert.equal(comp.pct, pmPctile(comps.map(r => r.st.comp), 0.7));
assert.equal(pmGrade('QB', 'ypc', 5), null, 'a stat nobody at the position has gets no grade');
assert.equal(pmGrade('WR', 'dom', null), null);
// A younger breakout grades higher.
assert(pmGrade('WR', 'ba', 19).pct > pmGrade('WR', 'ba', 22).pct);

// Only dominator, breakout age and RB YPC have a public drafted reference; QB has none.
assert.deepEqual(Object.keys(G.ref).sort(), ['QB', 'RB', 'TE', 'WR']);
assert.deepEqual(G.ref.QB, {});
assert.deepEqual(Object.keys(G.ref.RB).sort(), ['ba', 'dom', 'ypc']);
for (const p of ['WR', 'TE']) assert.deepEqual(Object.keys(G.ref[p]).sort(), ['ba', 'dom']);

// A graded row's title: the letter, his percentile, the sample size and who he is ranked against.
const TITLE = /Grade ([ABCDF][+-]?): \d+(?:st|nd|rd|th) percentile against (\d+) \w+s (drafted|the model scored)/;
// label -> { letter shown, title } for each row of the card's Grades panel.
const grades = (card) => Object.fromEntries(find(card, n => n.attrs.class === 'prm-grade')
  .map(t => [text(t.kids[0]), { letter: text(t.kids[3]), title: t.attrs.title }]));
const PFF = /\b(YPRR|YAC|YCO|MTF|BTT|TWP)\b|missed tackle|big-time|turnover-worthy|adj(usted)? comp/i;   // \b: Koyack is not YAC
const cards = [
  ...M.college.map(r => [r, collegeProspectBlock(r), G.ypc.college[r.cid]]),
  ...Object.entries(M.nfl).filter(([, r]) => r.st).map(([id, r]) => [r, prospectModelBlock({ id }), G.ypc.nfl[id]]),
];
let graded = 0;
for (const [r, card, ypc] of cards) {
  const g = grades(card), all = text(card) + find(card, n => n.attrs.title).map(n => n.attrs.title).join(' ');
  assert.doesNotMatch(all, PFF, `${r.n}: a PFF metric leaked onto the card`);
  const want = r.p === 'QB' ? {} : { Dominator: r.st.dom, 'Breakout age': r.ba, YPC: r.p === 'RB' ? ypc : undefined };
  for (const [label, v] of Object.entries(want)) {
    if (v == null) { assert(!(label in g), `${r.n}: ${label} shown with no value`); continue; }
    const key = { Dominator:'dom', 'Breakout age':'ba', YPC:'ypc' }[label];
    const m = TITLE.exec(g[label]?.title || '');
    assert(m, `${r.n}: ${label} has no grade (${g[label]?.title})`);
    assert.equal(m[3], 'drafted', `${r.n}: ${label} ranks against the public drafted reference`);
    assert.equal(Number(m[2]), G.ref[r.p][key].length, `${r.n}: ${label} sample size`);
    assert.equal(m[1], pmGrade(r.p, key, v).g, `${r.n}: ${label} letter`);
    assert.equal(g[label].letter, m[1], `${r.n}: ${label} letter shown`);
    graded++;
  }
  // Every other stat has no public reference, so its row must say it ranks against the model's own players.
  for (const label of Object.keys(g)) if (!(label in want)) {
    const m = TITLE.exec(g[label].title);
    assert(m && m[3] === 'the model scored', `${r.n}: ${label} reference (${g[label].title})`);
    assert.equal(g[label].letter, m[1], `${r.n}: ${label} letter shown`);
  }
}
assert(graded > 1000, `only ${graded} grades rendered`);

console.log(`production-grades.test.js: all assertions passed (${graded} grades on ${cards.length} cards)`);
