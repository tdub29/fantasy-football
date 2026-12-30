// The Career table's position finish and its season-in-progress row, read straight from the data files.
// Run from the repo root: node site/js/career-table.test.js
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
global.window = {};
for (const f of ['history.js', 'advanced.js', 'idp-xstats.js']) require(path.join(__dirname, '..', 'data', f));
const app = fs.readFileSync(path.join(__dirname, 'app.js'), 'utf8');
const start = app.indexOf('  const careerPos = '), end = app.indexOf('  function historyBlock(', start);
assert(start >= 0 && end > start, 'career helpers missing');
const { careerPos, careerFinish, currentSeasonRow } = new Function(`${app.slice(start, end)}; return { careerPos, careerFinish, currentSeasonRow };`)();
const season = (id, year) => window.HISTORY[id].recent.find(r => r.year === year);

assert.deepEqual(['SS', 'DE', 'ILB', 'WR'].map(careerPos), ['DB', 'DL', 'LB', 'WR']);
// Published PPR finishes: Bijan Robinson was RB9 in 2023 and RB3 in 2024.
for (const [y, want] of [['2023', 9], ['2024', 3]]) assert.equal(careerFinish('RB', y, season('9509', y).fp_ppr), want, y);
assert.equal(careerFinish('QB', '2018', 200), null, 'years the file does not hold in full are not ranked');
const now = currentSeasonRow('9509', 'RB'), A = window.ADVANCED;
assert.equal(now.year, String(A.season));
const i = A.logFields.indexOf('car');
assert.equal(now.carries, A.players['9509'].wk.reduce((n, w) => n + w[i], 0));
assert.equal(currentSeasonRow('nobody', 'RB'), null);
console.log('career-table tests passed');
