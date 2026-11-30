// Mid-week title odds. A player whose NFL game is final counts his actual points with no
// noise; one in progress counts actual points plus his projection for the time left, with
// noise on that remainder only; one not yet kicked off is simulated as before. With no
// game kicked off the run must equal the run with no live data at all.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const root = `${__dirname}/..`;
const ctx = { window: {} };
for (const f of ['leagues.js', 'projections.js', 'players.js', 'weekly-rankings.js', 'schedule.js']) {
  vm.runInNewContext(fs.readFileSync(`${root}/data/${f}`, 'utf8'), ctx);
}
const app = fs.readFileSync(`${__dirname}/app.js`, 'utf8');
const cut = (a, b) => {
  const i = app.indexOf(a), j = app.indexOf(b, i);
  assert(i >= 0 && j > i, `slice failed: ${a}`);
  return app.slice(i, j);
};
// Same slices as title-odds.test.js and trade-sim.js.
const H = new Function('window',
  `${cut('  const CURRENT_SEASON', '  // Position aging curves')}
   function rosterOwnedPicks() { return []; }
   ${cut('function isDynastyLeague(lg)', '  // The league whose format defines VOR replacement')}
   function rosSettings() { return {}; }
   ${cut('  function rosCacheKey(lg) {', '  // Replacement level on the SAME rest-of-season basis')}
   ${cut('function offenseStarterCount', '  // Starting-lineup strength')}
   ${cut('function projUnitData()', 'function buildWhatIfTray')}
   return { championshipOdds, simWeek, gameLeft, simKey };`
)(ctx.window);

// --- game clock -> share of the game left
assert.equal(H.gameLeft(['post', 4, 0, true]), 0, 'final');
assert.equal(H.gameLeft(['post', 5, 270, true]), 0, 'final in overtime');
assert.equal(H.gameLeft(['in', 3, 450, false]), 0.375, 'Q3 7:30 left: 1350 of 3600 seconds');
assert.equal(H.gameLeft(['in', 2, 0, false]), 0.5, 'halftime');
assert.equal(H.gameLeft(['pre', 0, 0, false]), 1, 'not started');
assert.equal(H.gameLeft(undefined), 1, 'bye or no scoreboard row');

// --- one team-week: finished, live and unstarted players
const mk = (pid, pos, mean, live) => ({ pid, name: pid, pos, mean, nflTeam: pid, sd: mean * 0.5, hazard: 0,
  weekly: null, startOut: 0, questionable: false, mult: 1, bye: 0, outUntil: 0, v: mean,
  key: H.simKey(1, pid), e: 0, got: 0, mv: 0, stamp: 0, live });
const done = mk('DONE', 'QB', 20, { pts: 31.4, left: 0 });     // final: 31.4, nothing to come
const going = mk('LIVE', 'RB', 16, { pts: 6, left: 0.5 });      // halftime with 6
const later = mk('LATER', 'WR', 14, null);                       // kicks off tonight
const benched = mk('BENCH', 'WR', 40, { pts: 50, left: 0 });     // final, on the bench: cannot come in
const slots = [{ pos: 'QB', flex: false }, { pos: 'RB', flex: false }, { pos: 'WR', flex: false }];
const lk = { week: 12, open: [slots[2]], locked: [done, going], bench: [benched], fixed: 0 };
const pool = [benched, done, going, later];
const rest = [], late = [];
for (let s = 0; s < 6000; s++) {
  const score = H.simWeek(pool, slots, 12, s, H.simKey(1, 'team'), 12, null, lk);
  assert.equal(done.got, 31.4, 'a finished game has zero variance');
  assert(going.got >= 6, 'a live game never loses what is already scored');
  assert.notEqual(benched.got, 50, 'a locked bench player never starts');
  assert(score >= 37.4, 'played points are not scaled by the team shock');
  rest.push(going.got - 6); late.push(later.got);
}
const m = a => a.reduce((t, x) => t + x, 0) / a.length;
const sd = a => Math.sqrt(m(a.map(x => (x - m(a)) ** 2)));
assert(Math.abs(m(rest) - 8) < 0.4, `live remainder mean should be half of 16, got ${m(rest)}`);
assert(Math.abs(sd(rest) - 8 * Math.SQRT1_2) < 0.6, `live remainder sd should be 8*sqrt(0.5), got ${sd(rest)}`);
assert(Math.abs(m(late) - 14) < 0.5 && Math.abs(sd(late) - 7) < 0.7, `unstarted game unchanged, got ${m(late)} / ${sd(late)}`);
// Outside the live week the same pool simulates exactly as with no live data.
const a1 = H.simWeek(pool, slots, 13, 7, 99, 12, null, lk);
const a2 = H.simWeek(pool, slots, 13, 7, 99, 12, null, null);
assert.equal(a1, a2, 'the lock applies to the live week only');

// --- whole league: pre-kickoff equals no live data; a final blowout decides the week
const lg = ctx.window.LEAGUES.find(l => l.short_name === 'Password is taco');
const run = (league) => H.championshipOdds(league, { sims: 300, seed: 11 });
const base = run({ ...lg, live_week: undefined });
const first = base.meta.first;
const teams = new Set(Object.values(ctx.window.PLAYERS).map(p => p.team).filter(Boolean));
const pre = Object.fromEntries([...teams].map(t => [t, ['pre', 0, 0, false]]));
const rostersPre = Object.fromEntries(lg.rosters.map(r => [r.roster_id, { starters: r.starters || [], pts: {} }]));
const strip = res => res.map(({ roster, ...o }) => o);
const atKickoff = run({ ...lg, live_week: { week: first, games: pre, rosters: rostersPre } });
// Clocks with no scores (a failed matchups read) must not lock anyone at zero.
const fin0 = Object.fromEntries([...teams].map(t => [t, ['post', 4, 0, true]]));
assert.deepEqual(strip(run({ ...lg, live_week: { week: first, games: fin0, rosters: {} } })), strip(base),
  'no scores on file: no lock');
assert.deepEqual(strip(atKickoff), strip(base), 'no game kicked off: identical to the old run');
assert.equal(atKickoff.meta.liveWeek, first);

const me = lg.rosters.find(r => r.is_me), opp = me.opponent_roster_id;
if (opp != null && base.find(o => o.isMe).weekWin != null) {
  const fin = Object.fromEntries([...teams].map(t => [t, ['post', 4, 0, true]]));
  const pts = Object.fromEntries((me.starters || []).filter(p => p && p !== '0').map(p => [p, 100]));
  const rosters = { ...rostersPre, [me.roster_id]: { starters: me.starters, pts } };
  const blown = run({ ...lg, live_week: { week: first, games: fin, rosters } });
  assert.equal(blown.find(o => o.isMe).weekWin, 1, 'every game final and I scored 100 a starter: the week is won');
  assert.equal(blown.find(o => o.rosterId === opp).weekWin, 0);
}
console.log(`live-week: ok (league check ${opp != null && base.find(o => o.isMe).weekWin != null ? 'ran' : 'skipped'})`);
