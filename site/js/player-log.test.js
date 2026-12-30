// Player card game log: one row per week, whatever happened that week.
const assert = require('node:assert/strict');
const fs = require('node:fs');

const app = fs.readFileSync(`${__dirname}/app.js`, 'utf8').replace(/\r\n/g, '\n');
const s = app.indexOf('  // ---- player game log'), e = app.indexOf('  // ---- end player game log', s);
assert(s >= 0 && e > s, 'player game log block missing');
const build = new Function(`${app.slice(s, e)}\nreturn buildPlayerLog;`)();

// week -> [team, opponent]; the home team is listed first.
const games = { 1:[['OLD', 'AAA'], ['BBB', 'NEW']], 2:[['AAA', 'OLD']], 3:[['OLD', 'BBB'], ['NEW', 'AAA']], 4:[['NEW', 'BBB'], ['AAA', 'OLD']],
  5:[['BBB', 'OLD']], 6:[['NEW', 'AAA']], 7:[['BBB', 'NEW']] };
const sched = {};
for (const [wk, list] of Object.entries(games)) for (const [home, away] of list) {
  (sched[home] ||= new Map()).set(+wk, { week:+wk, opp:away, home:true });
  (sched[away] ||= new Map()).set(+wk, { week:+wk, opp:home, home:false });
}
const schedOf = t => sched[t] || null;
const brief = log => log.slice(0, 7).map(w => [w.week, w.kind, w.opp, w.game?.home]);

const stay = build(new Map([[1, { opp:'BBB', pts:9 }], [4, { opp:'BBB' }]]), 'NEW', schedOf, 6);
assert.deepEqual(brief(stay), [[1, 'played', 'BBB', false], [2, 'bye', undefined, undefined], [3, 'out', 'AAA', true],
  [4, 'played', 'BBB', true], [5, 'bye', undefined, undefined], [6, 'out', 'AAA', true], [7, 'next', 'BBB', false]],
  'played, bye, missed and upcoming weeks');
assert.equal(stay.length, 18, 'every week has a row');
assert.equal(stay[0].row.pts, 9, 'a played week carries his stats');

const moved = build(new Map([[1, { opp:'AAA' }], [3, { opp:'BBB' }], [6, { opp:'AAA' }]]), 'NEW', schedOf, 6);
assert.deepEqual(brief(moved), [[1, 'played', 'AAA', true], [2, 'out', 'AAA', false], [3, 'played', 'BBB', true],
  [4, 'out', 'AAA', false], [5, 'out', 'BBB', false], [6, 'played', 'AAA', true], [7, 'next', 'BBB', false]],
  'a traded player keeps his old team through his last game there');

assert.deepEqual(brief(build(new Map([[1, { opp:'AAA' }], [2, { opp:null }]]), 'OLD', schedOf, 2)).slice(0, 2),
  [[1, 'played', 'AAA', true], [2, 'played', 'AAA', false]], 'a week with snaps but no box score takes its opponent from the schedule');
assert.deepEqual(brief(build(new Map([[3, { opp:'BBB' }]]), 'FA', schedOf, 6)).map(w => w[0]), [1, 2, 3], 'a free agent has no upcoming games');
assert.deepEqual(build(new Map(), 'FA', schedOf, 6), [], 'no team and no games is an empty log');
console.log('player-log: ok');
