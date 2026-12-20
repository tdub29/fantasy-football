// Live matchup win probability and the game-day feed. The odds must never re-project
// points already scored, a finished player adds nothing, one NFL player is one draw in
// every league he starts in, ties count half, a play is counted once and Sleeper wins
// every disagreement, and the poller backs off and pauses as specified.
const assert = require('node:assert/strict');
const LW = require('./live-watch.js');

const snapOf = (players, matchups) => ({ players, matchups });
const side = (pts, starters) => ({ pts, starters });

// --- game clock -> share left
assert.equal(LW.fracLeft({ state: 'post', done: true }), 0, 'final');
assert.equal(LW.fracLeft(null), 0, 'bye: no game, nothing left');
assert.equal(LW.fracLeft({ state: 'pre' }), 1, 'not started');
assert.equal(LW.fracLeft({ state: 'in', period: 3, clock: 450 }), 0.375, 'Q3 7:30 left');
assert.equal(LW.fracLeft({ state: 'in', period: 5, clock: 360 }), 0.1, 'overtime: its own clock left, against a 60-minute game');

// --- a finished player contributes 0 remaining; scored points are not re-projected
{
  const players = { A: { pos: 'WR', f: 0 }, B: { pos: 'WR', f: 0 } };
  const r = LW.simulate(snapOf(players, [{ id: 'm', leagueId: 'L', sides: [side(31.4, [{ pid: 'A', mean: 20 }]), side(30, [{ pid: 'B', mean: 25 }])] }]), { sims: 500 });
  const m = r.matchups.m;
  assert.deepEqual(m.proj, [31.4, 30], 'projected final of a finished game is what was scored');
  assert.equal(m.win, 1, 'a decided game is certain');
  assert(m.margins.every(x => x === 140), 'every draw lands on the real margin');
  assert.equal(m.swing.A, 0, 'a finished player has no swing');
}
{
  // Halftime with 6 scored and a 16-point pregame mean: final is 6 + 8 on average, never 6 + 16.
  const players = { A: { pos: 'RB', f: 0.5 } };
  const r = LW.simulate(snapOf(players, [{ id: 'm', leagueId: 'L', sides: [side(6, [{ pid: 'A', mean: 16 }]), side(14, [])] }]), { sims: 20000, seed: 3 });
  assert.equal(r.matchups.m.proj[0], 14, 'scored 6 plus half of 16');
  const mean = r.matchups.m.margins.reduce((t, x) => t + x, 0) / 20000 / 100;
  assert(Math.abs(mean) < 0.25, `mean margin should be about 0 (6+8 vs 14), got ${mean}`);
  assert(r.matchups.m.margins.every(x => x >= -800), 'a live player never loses points already scored');
  assert(r.matchups.m.swing.A > 0.5, 'my live player above his mean wins far more often');
}

// --- right skew and the stated sd: remaining = mean * gamma factor with sd cv*sqrt(f)
{
  const r = LW.rng(9), xs = [];
  for (let i = 0; i < 40000; i++) xs.push(LW.drawFactor('WR', 0.25, r));
  const mu = xs.reduce((t, x) => t + x, 0) / xs.length;
  const sd = Math.sqrt(xs.reduce((t, x) => t + (x - mu) ** 2, 0) / xs.length);
  assert(Math.abs(mu - 0.25) < 0.01, `factor mean ${mu}`);
  assert(Math.abs(sd - 0.7 * 0.5) < 0.012, `factor sd ${sd}, expected cv*sqrt(f) = 0.35`);
  const sorted = xs.slice().sort((a, b) => a - b);
  assert(sorted[20000] < mu, 'median below mean: right skewed');
  assert(xs.every(x => x >= 0), 'no negative remaining points');
}

// --- one draw per NFL player shared across leagues
{
  // The same player starts for me in two leagues scored differently (mean 10 vs 20);
  // nothing else is random, so his two margins must move in lockstep, 2x apart.
  const players = { S: { pos: 'TE', f: 1 } };
  const snap = snapOf(players, [
    { id: 'a', leagueId: 'L1', sides: [side(0, [{ pid: 'S', mean: 10 }]), side(10, [])] },
    { id: 'b', leagueId: 'L2', sides: [side(0, [{ pid: 'S', mean: 20 }]), side(20, [])] }]);
  const r = LW.simulate(snap, { sims: 4000, seed: 5 });
  // Up to a draw or two landing on a hundredth-of-a-point tie after rounding.
  const near = (x, y, msg) => assert(Math.abs(x - y) <= 2 / 4000, `${msg}: ${x} vs ${y}`);
  near(r.matchups.a.win, r.matchups.b.win, 'shared draw: same event decides both leagues');
  // And with a fresh seed the two leagues still agree: correlation is structural, not luck.
  const r2 = LW.simulate(snap, { sims: 4000, seed: 77 });
  near(r2.matchups.a.win, r2.matchups.b.win, 'shared draw, second seed');
  // Independent draws would agree only by chance: about 0.1 apart is typical at 0.4.
  // Mine in one league, against me in the other: exactly opposite outcomes.
  const snap2 = snapOf(players, [
    { id: 'a', leagueId: 'L1', sides: [side(0, [{ pid: 'S', mean: 10 }]), side(10, [])] },
    { id: 'b', leagueId: 'L2', sides: [side(10, []), side(0, [{ pid: 'S', mean: 10 }])] }]);
  const r3 = LW.simulate(snap2, { sims: 4000, seed: 5 });
  assert(Math.abs(r3.matchups.a.win + r3.matchups.b.win - 1) < 1e-9, 'split player: one league gains what the other loses');
  assert(r3.matchups.a.swing.S > 0 && r3.matchups.b.swing.S < 0, 'swing signs follow the side');
}

// --- common random numbers: a change to one player moves only his own draws
{
  const players = {};
  const starters = (pre, n) => Array.from({ length: n }, (_, i) => { players[`${pre}${i}`] = { pos: ['QB', 'RB', 'WR', 'TE'][i % 4], f: 0.5 }; return { pid: `${pre}${i}`, mean: 12 }; });
  const snap = snapOf(players, [
    { id: 'A', leagueId: 'L1', sides: [side(40, starters('a', 9)), side(43, starters('b', 9))] },
    { id: 'B', leagueId: 'L2', sides: [side(50, starters('c', 9)), side(50, starters('d', 9))] }]);
  const base = LW.simulate(snap, { sims: 4000, seed: 7 });
  // League B's player goes final: matchup A shares nobody with B, so its odds and every draw are identical.
  const fin = JSON.parse(JSON.stringify(snap));
  fin.players.c3.f = 0;
  const r = LW.simulate(fin, { sims: 4000, seed: 7 });
  assert.equal(r.matchups.A.win, base.matchups.A.win, 'unrelated matchup unchanged when another league moves');
  assert.deepEqual(Array.from(r.matchups.A.margins), Array.from(base.matchups.A.margins), 'same draws, not just the same rate');
  // Clock drift alone (every live share down 0.004, one poll): a small move, not Monte Carlo noise.
  const drift = JSON.parse(JSON.stringify(snap));
  for (const p of Object.values(drift.players)) p.f = 0.496;
  const d = LW.simulate(drift, { sims: 4000, seed: 7 });
  assert(Math.abs(d.matchups.A.win - base.matchups.A.win) < 0.003, `clock-only drift moved win by ${d.matchups.A.win - base.matchups.A.win}`);
}

// --- ties count half, counterfactual reads the same draws
{
  const players = {};
  const r = LW.simulate(snapOf(players, [{ id: 't', leagueId: 'L', sides: [side(100.5, []), side(100.5, [])] }]), { sims: 100 });
  assert.equal(r.matchups.t.win, 0.5, 'a dead tie is half a win');
  assert.equal(LW.winAfter(r.matchups.t.margins, 0.01), 1, 'one hundredth of a point breaks it');
  assert.equal(LW.winAfter(r.matchups.t.margins, -6), 0, 'a TD against me loses it');
  assert.equal(LW.winAfter(Int32Array.from([-100, 0, 0, 100]), 0), 0.5, 'half credit for each tied draw');
}

// --- counterfactual events use each league's scoring
{
  const taco = { pass_td: 4, pass_yd: 0.04 }, six = { pass_td: 6, pass_yd: 0.05 };
  assert.equal(LW.eventPoints('QB', taco)[0].pts, 4);
  assert.equal(LW.eventPoints('QB', six)[0].pts, 6);
  assert.equal(LW.eventPoints('TE', { rec: 1, rec_yd: 0.1, bonus_rec_te: 0.5 })[1].pts, 3.5, 'TE premium on a 20-yard catch');
  assert.equal(LW.eventPoints('LB', { idp_sack: 3 })[0].pts, 3, 'IDP sack in yuH-style scoring');
  assert.equal(LW.eventPoints('K', {})[0].label, 'a 40-49 yard field goal');
  assert.equal(LW.eventPoints('QB', { pass_yd: 0.04 }, true)[0].pts, 0, 'strict: a key the league leaves out scores 0, like leagueScorePoints signed in');
  assert.equal(LW.eventPoints('QB', { pass_yd: 0.04 })[0].pts, 4, 'not strict: shared default');
}

// --- plays: parse, dedupe by id, void and deleted plays, Sleeper reconciliation
{
  const p = LW.parsePlay('(Shotgun) B.Purdy pass short right to C.McCaffrey for 50 yards, TOUCHDOWN. E.Pineiro extra point is GOOD.');
  assert.deepEqual(p.stats['B.Purdy'], { pass_yd: 50, pass_td: 1 });
  assert.deepEqual(p.stats['C.McCaffrey'], { rec: 1, rec_yd: 50, rec_td: 1 });
  assert.deepEqual(LW.parsePlay('O.Hampton up the middle to SF 7 for 7 yards (M.Sigle).').stats, { 'O.Hampton': { rush_yd: 7, rush_td: 0 } });
  assert.deepEqual(LW.parsePlay('J.Herbert up the middle to LAC 30 for no gain (N.Bosa).').stats, { 'J.Herbert': { rush_yd: 0, rush_td: 0 } });
  assert.equal(LW.parsePlay('B.Purdy pass incomplete deep right to G.Kittle. PENALTY on SF-V.Lowe, Offensive Holding, 10 yards - No Play.').kind, 'void');
  assert.equal(LW.parsePlay('B.Purdy pass incomplete short left to D.Samuel.').kind, 'incomplete');

  const names = { 'c.mccaffrey': 'CMC', 'b.purdy': 'BP' };
  let sleeper = { CMC: 10, BP: 12 };
  const ctx = now => ({ now, resolve: abbr => names[LW.espnKey(abbr)] || null, sleeperPts: pid => sleeper[pid] });
  const score = (pid, s) => (s.rec || 0) + (s.rec_yd || 0) * 0.1 + (s.rec_td || 0) * 6 + (s.pass_yd || 0) * 0.04 + (s.pass_td || 0) * 4;
  const td = { id: '1', text: 'B.Purdy pass short right to C.McCaffrey for 50 yards, TOUCHDOWN.', teamId: '25' };
  // Same play twice in one payload and again next poll: counted once.
  let store = LW.mergePlays(new Map(), [td, td], ctx(0));
  store = LW.mergePlays(store, [td], ctx(1000));
  assert.equal(store.size, 1, 'deduped by ESPN play id');
  let pend = LW.pendingPoints(store, pid => sleeper[pid], score, 1000);
  assert.equal(Math.round(pend.CMC * 10) / 10, 12, 'provisional 1 + 5 + 6 for CMC before Sleeper catches up');
  // Sleeper posts the play: its total moves, the estimate drops, nothing double counts.
  sleeper = { CMC: 22, BP: 18 };
  pend = LW.pendingPoints(store, pid => sleeper[pid], score, 2000);
  assert.deepEqual(pend, {}, 'Sleeper caught up: provisional estimate retired');
  // Reversed on review: the same id comes back void and earns nothing.
  sleeper = { CMC: 10, BP: 12 };
  const fresh = LW.mergePlays(new Map(), [td], ctx(0));
  const flipped = LW.mergePlays(fresh, [{ ...td, text: td.text + ' The Replay Official reviewed the pass completion and the play was REVERSED.' }], ctx(500));
  assert.deepEqual(LW.pendingPoints(flipped, pid => sleeper[pid], score, 600), {}, 'reversed play earns no estimate');
  // Deleted from the feed: gone.
  assert.equal(LW.mergePlays(fresh, [], ctx(700)).size, 0, 'a play ESPN removed is dropped');
  // A stat correction lowers Sleeper: shown value is Sleeper's, the stale estimate expires.
  sleeper = { CMC: 9, BP: 12 };
  assert.equal(LW.pendingPoints(fresh, pid => sleeper[pid], score, 800).CMC, undefined, 'correction: Sleeper total stands alone');
  assert.equal(LW.pendingPoints(fresh, pid => sleeper[pid], score, 200000).BP, undefined, 'an estimate Sleeper never confirms expires');
  // A play ESPN dates 10 minutes back (backfill, or a game already final) is never pending.
  sleeper = { CMC: 22, BP: 18 };
  const old = LW.mergePlays(new Map(), [{ ...td, wallclock: new Date(Date.now() - 600000).toISOString() }], { ...ctx(Date.now()), sleeperPts: pid => sleeper[pid] });
  assert.deepEqual(LW.pendingPoints(old, pid => sleeper[pid], score, Date.now()), {}, 'old play: Sleeper already has it');
  // Sleeper moved after the play happened but before we first saw it: its total may
  // already include the play, so no estimate rides on top of it.
  sleeper = { CMC: 22, BP: 18 };
  const late = LW.mergePlays(new Map(), [{ ...td, wallclock: new Date(5000).toISOString() }], ctx(9000));
  assert.equal(Math.round(LW.pendingPoints(late, pid => sleeper[pid], score, 9000, undefined, () => 0).CMC), 12, 'no later Sleeper move: still pending');
  assert.deepEqual(LW.pendingPoints(late, pid => sleeper[pid], score, 9000, undefined, () => 7000), {}, 'Sleeper moved after the play: dropped');
  // An unmapped name is kept visible, not silently dropped.
  const un = LW.mergePlays(new Map(), [{ id: '9', text: 'Z.Nobody up the middle for 4 yards.', teamId: '1' }], ctx(0));
  assert.equal(un.get('9').players['Z.Nobody'].pid, null, 'unmapped player kept with a null id');
}

// --- poll cadence, backoff, pause and coalescing
{
  assert.equal(LW.nextDelay({ anyLive: true, errors: 0 }), 15000, '15s while a game is on');
  assert.equal(LW.nextDelay({ anyLive: false, errors: 0 }), 300000, '5 min otherwise');
  assert.equal(LW.nextDelay({ anyLive: true, errors: 1 }), 30000, 'first error doubles');
  assert.equal(LW.nextDelay({ anyLive: true, errors: 3 }), 120000);
  assert.equal(LW.nextDelay({ anyLive: true, errors: 9 }), 300000, 'backoff caps at 5 min');
  assert.equal(LW.nextDelay({ anyLive: true, errors: 0, hidden: true }), null, 'hidden: no timer');

  (async () => {
    const timers = [];
    let calls = 0, fail = false, release;
    const run = () => { calls++; if (fail) return Promise.reject(new Error('503')); return new Promise(res => { release = () => res({ anyLive: true }); }); };
    const poller = LW.createPoller({ run, setTimer: (fn, d) => { timers.push(d); return timers.length; }, clearTimer: () => {} });
    poller.start();
    const a = poller.tick(), b = poller.tick();
    assert.equal(a, b, 'a tick during a fetch joins it');
    await Promise.resolve(); await Promise.resolve();
    assert.equal(calls, 1, 'coalesced into one request');
    release(); await a;
    assert.equal(timers.at(-1), 15000, 'live game: next poll in 15s');
    fail = true;
    await poller.tick();
    assert.equal(poller.state.errors, 1);
    assert.equal(timers.at(-1), 30000, 'error: backed off');
    await poller.tick();
    assert.equal(timers.at(-1), 60000, 'second error: doubled again');
    const n = timers.length;
    poller.setHidden(true);
    assert.equal(timers.length, n, 'hidden: nothing scheduled');
    assert.equal(poller.state.delay, null);
    fail = false;
    const back = poller.setHidden(false);
    assert(back && typeof back.then === 'function', 'visible again: refresh right away');
    await Promise.resolve(); await Promise.resolve();
    release(); await back;
    assert.equal(poller.state.errors, 0, 'success clears the backoff');
    assert.equal(timers.at(-1), 15000);
    // refresh() during a fetch queues exactly one more run after it (a game picked mid-poll).
    const c0 = calls;
    const first = poller.tick();
    poller.refresh(); poller.refresh();
    await Promise.resolve(); await Promise.resolve();
    release();
    await Promise.resolve(); await Promise.resolve(); await Promise.resolve(); await Promise.resolve();
    assert.equal(calls, c0 + 2, 'one queued run after the in-flight one');
    release(); await first;
    poller.stop();
    assert.equal(poller.state.delay, null, 'stopped: no timer');

    // Snapshot keys: equal inputs, equal key; any score change, new key.
    const s1 = { players: { A: { pos: 'WR', f: 0.5 } }, matchups: [{ id: 'm', sides: [side(1, []), side(2, [])] }] };
    assert.equal(LW.snapKey(s1), LW.snapKey(JSON.parse(JSON.stringify(s1))));
    assert.notEqual(LW.snapKey(s1), LW.snapKey({ ...s1, matchups: [{ id: 'm', sides: [side(1.1, []), side(2, [])] }] }));
    console.log('live-watch.test.js: ok');
  })().catch(e => { console.error(e); process.exit(1); });
}
