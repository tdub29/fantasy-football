// The 2027 mock-draft consensus is a projection: every pre-draft capital rating built from it
// carries projected: true, sits apart from the drafted ratings, and the card says "Projected".
// Run from the repo root: node site/js/mock-consensus.test.js
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

global.window = {};
for (const f of ['prospect-model.js', 'mock-consensus.js', 'capital-ratings.js']) require(path.join(__dirname, '..', 'data', f));
const { PROSPECT_MODEL: M, MOCK_CONSENSUS: MC, CAPITAL_RATINGS: CR } = window;
const college = new Map(M.college.map(r => [String(r.cid), r]));

// Consensus: 2027 class only, real sources, range holds the median.
assert.equal(MC.class, 2027);
const ids = new Set(MC.sources.map(s => s.id));
for (const [cid, c] of Object.entries(MC.players)) {
  assert.equal(college.get(cid).cls, 2027, `${cid}: 2027 class only`);
  assert(c.lo <= c.pick && (c.held || c.pick <= c.hi) && c.n === c.src.length, `${cid}: pick inside range, or held at a worse one`);
  assert(c.src.every(([id]) => ids.has(id)), `${cid}: every pick names a source that loaded`);
}

// Capital: projected block is flagged, keyed by college id, and fed by the consensus pick.
const P = CR.projected;
assert(P && P.class === 2027 && Object.keys(P.players).length, 'projected block missing');
for (const [cid, v] of Object.entries(P.players)) {
  assert.equal(v.projected, true, `${cid}: projected flag`);
  assert.equal(college.get(cid).cls, 2027, `${cid}: 2027 class only`);
  assert.equal(v.pick, MC.players[cid].pick, `${cid}: consensus pick`);
  assert(v.F1 >= 0 && v.F1 <= 100, `${cid}: F1 rating`);
}
assert(Object.values(CR.players).every(v => !('projected' in v)), 'drafted ratings carry no projected flag');

// Card: the 2027 card shows the projected round with its range and mock count; no consensus, no round.
const app = fs.readFileSync(path.join(__dirname, 'app.js'), 'utf8');
const start = app.indexOf('  // College prospect model (window.PROSPECT_MODEL)');
const end = app.indexOf('  // weather.js keys teams by nflverse code', start);
const h = (tag, attrs, ...kids) => ({ tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter(k => k != null && k !== false) });
const text = (n) => n == null ? '' : typeof n !== 'object' ? String(n) : n.kids.map(text).join(' ');
global.document = { createElementNS: (ns, tag) => ({ tag, attrs: {}, kids: [], setAttribute(k, v) { this.attrs[k] = v; }, append(...k) { this.kids.push(...k); } }) };
const { collegeProspectBlock } = new Function('h', 'window', 'gradeColor', `${app.slice(start, end)}; return { collegeProspectBlock };`)(h, window, () => '#000');
const card = (id) => text(collegeProspectBlock(college.get(id)));
const all = Object.entries(MC.players);
const [cid, c] = all.find(([, x]) => x.n > 1 && x.lo < x.hi && !x.miss && !x.held);
assert.match(card(cid), new RegExp(`Proj\\. round +R\\d +picks ${c.lo}-${c.hi}, ${c.n} mocks`), card(cid));
assert(!card(cid).includes('Mock note'), 'no note when every deeper mock lists him');

// A mock that left him out is named on the card, and a held pick says so.
for (const [id, x] of all.filter(([, x]) => x.miss || x.held)) {
  if (x.miss) assert(card(id).includes(`Left out by ${x.miss.length} other mock`), card(id));
  if (x.held) assert(card(id).includes(`before a mock dropped him (${x.held})`), card(id));
}
delete window.MOCK_CONSENSUS;
assert(!card(cid).includes('Proj. round'), 'no data file: no projected round, no crash');

console.log('mock-consensus.test.js: all assertions passed');
