// Live matchup math for What to Look For: remaining-points Monte Carlo, counterfactual
// events, ESPN play parsing and reconciliation, and the game-day poll schedule.
// Pure (no DOM, no fetch) so node tests and the odds worker load the same file.
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.LiveWatch = api;
})(typeof self !== 'undefined' ? self : this, function () {
  // Coefficient of variation of one player's full-game fantasy points, by position.
  // ASSUMPTIONS, set before any backtest and not fitted to it: weekly PPR scoring is
  // right-skewed with sd roughly half to three quarters of the mean for skill players,
  // tighter for QBs and kickers. Remaining points are a gamma process in game time,
  // so a player with a share f of his game left has mean m*f and sd cv*m*sqrt(f).
  const POS_CV = { QB: 0.45, RB: 0.65, WR: 0.7, TE: 0.75, K: 0.55, DEF: 0.8, DL: 0.75, LB: 0.55, DB: 0.65 };
  const DEFAULT_CV = 0.7;
  const posGroup = pos => {
    const p = String(pos || '').toUpperCase();
    if (POS_CV[p]) return p;
    if (['DE', 'DT', 'EDGE', 'IDL', 'NT'].includes(p)) return 'DL';
    if (['CB', 'S', 'SS', 'FS'].includes(p)) return 'DB';
    if (['ILB', 'OLB', 'MLB'].includes(p)) return 'LB';
    if (p === 'DST') return 'DEF';
    return p;
  };
  const cvOf = pos => POS_CV[posGroup(pos)] || DEFAULT_CV;

  // Share of an NFL game still to play: 1 before kickoff, 0 once final or on a bye
  // (no game). Overtime counts its own clock against a regulation game, so a 10:00
  // overtime has 600/3600 left. game = { state, period, clock, done }.
  function fracLeft(game) {
    if (!game) return 0;
    if (game.done || game.state === 'post') return 0;
    if (game.state !== 'in') return 1;
    const period = Number(game.period) || 1;
    const left = (period > 4 ? 0 : (4 - period) * 900) + (Number(game.clock) || 0);
    return Math.min(1, Math.max(0, left / 3600));
  }

  function rng(seed) {
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6D2B79F5) >>> 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function normal(r) {
    let u = 0;
    while (u === 0) u = r();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * r());
  }
  // gamma(shape, 1) as gamma(shape + 1) * u^(1/shape) for EVERY shape, Marsaglia-Tsang
  // underneath. One code path, with u drawn first, keeps a draw smooth as the shape
  // (share left) shrinks; switching methods at shape 1 made clock ticks jump the odds.
  function gamma(shape, r) {
    if (shape <= 0) return 0;
    const u = r() || 1e-12;
    return mtGamma(shape + 1, r) * Math.pow(u, 1 / shape);
  }
  function mtGamma(shape, r) {
    const d = shape - 1 / 3, c = 1 / Math.sqrt(9 * d);
    for (;;) {
      let x, v;
      do { x = normal(r); v = 1 + c * x; } while (v <= 0);
      v = v * v * v;
      const u = r();
      if (u < 1 - 0.0331 * x * x * x * x) return d * v;
      if (Math.log(u) < 0.5 * x * x + d * (1 - v + Math.log(v))) return d * v;
    }
  }

  // One shared draw per NFL player per simulation: a gamma factor with mean f (share of
  // his game left) and sd cv*sqrt(f). His remaining points in ANY league are that
  // league's full-game mean times this factor, so the same big game lands in every
  // league he starts in and cross-league outcomes stay dependent.
  function drawFactor(pos, f, r) {
    if (!(f > 0)) return 0;
    const k = 1 / (cvOf(pos) ** 2);
    return gamma(k * f, r) / k;
  }

  const cents = x => Math.round(x * 100);
  const strHash = s => {
    let h = 0x811c9dc5;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193); }
    return h >>> 0;
  };
  // murmur3 finalizer: spreads (player, sim) into an unrelated seed.
  const mix = h => { h ^= h >>> 16; h = Math.imul(h, 0x85ebca6b); h ^= h >>> 13; h = Math.imul(h, 0xc2b2ae35); return (h ^ (h >>> 16)) >>> 0; };

  // snap: { players: { pid: { pos, f } },
  //         matchups: [{ id, leagueId, sides: [mine, opp] }] } with each side
  //         { pts: points already scored (Sleeper), starters: [{ pid, mean }] }.
  // mean is the full-game pregame mean in that league's scoring. Already-scored points
  // are never re-projected: only mean * f is added on top of them.
  function simulate(snap, opts = {}) {
    const sims = opts.sims || 8000, seed = opts.seed || 1;
    const pids = Object.keys(snap.players || {});
    // Common random numbers: each player's draw in sim s comes from its own stream keyed
    // by (seed, pid, s), so changing one player's share left or position moves only his
    // own draws. One shared stream let a change to any player shift every later draw.
    const pseed = pids.map(p => mix(strHash(p) ^ seed));
    const idx = new Map(pids.map((p, i) => [p, i]));
    const draws = new Float64Array(pids.length);
    const ms = (snap.matchups || []).map(m => {
      const sides = m.sides.map(s => ({
        pts: Number(s.pts) || 0,
        starters: (s.starters || []).map(x => ({ pid: String(x.pid), mean: Number(x.mean) || 0, i: idx.has(String(x.pid)) ? idx.get(String(x.pid)) : -1 })),
      }));
      // Swing: win rate when his draw beats its mean minus when it falls short.
      const swing = sides.map(s => s.starters.map(x => {
        const p = snap.players[x.pid];
        const live = p && p.f > 0 && x.mean > 0;
        return live ? { hiW: 0, hiN: 0, loW: 0, loN: 0, f: p.f } : null;
      }));
      return { m, sides, swing, margins: new Int32Array(sims), proj: sides.map(s => s.pts + s.starters.reduce((t, x) => {
        const p = snap.players[x.pid];
        return t + (p ? x.mean * p.f : 0);
      }, 0)) };
    });
    for (let s = 0; s < sims; s++) {
      for (let i = 0; i < pids.length; i++) {
        const p = snap.players[pids[i]];
        draws[i] = drawFactor(p.pos, p.f, rng(mix(pseed[i] ^ Math.imul(s + 1, 0x9E3779B1))));
      }
      for (const M of ms) {
        const tot = M.sides.map(side => side.pts + side.starters.reduce((t, x) => t + (x.i >= 0 && x.mean > 0 ? x.mean * draws[x.i] : 0), 0));
        const d = cents(tot[0]) - cents(tot[1]);
        M.margins[s] = d;
        const w = d > 0 ? 1 : d === 0 ? 0.5 : 0;
        M.sides.forEach((side, k) => side.starters.forEach((x, j) => {
          const sw = M.swing[k][j];
          if (!sw) return;
          if (draws[x.i] > sw.f) { sw.hiW += w; sw.hiN++; } else { sw.loW += w; sw.loN++; }
        }));
      }
    }
    const out = {};
    for (const M of ms) {
      const sorted = Int32Array.from(M.margins).sort();
      const swing = {};
      M.sides.forEach((side, k) => side.starters.forEach((x, j) => {
        const sw = M.swing[k][j];
        swing[x.pid] = sw && sw.hiN && sw.loN ? sw.hiW / sw.hiN - sw.loW / sw.loN : 0;
      }));
      out[M.m.id] = { id: M.m.id, leagueId: M.m.leagueId, win: winAfter(sorted, 0), proj: M.proj, margins: sorted, swing };
    }
    return { sims, matchups: out };
  }

  // Win probability with `delta` points added to my side, read off the sorted margin
  // draws (hundredths of a point). Ties count half.
  function winAfter(sorted, delta) {
    const n = sorted.length;
    if (!n) return 0.5;
    const t = -cents(delta);
    const lo = lowerBound(sorted, t), hi = lowerBound(sorted, t + 1);
    return (n - hi + 0.5 * (hi - lo)) / n;
  }
  function lowerBound(a, v) {
    let lo = 0, hi = a.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (a[mid] < v) lo = mid + 1; else hi = mid; }
    return lo;
  }

  // Normal approximation on the projected margin, the comparison model in the backtest.
  function normalWin(meanMargin, sd) {
    if (!(sd > 0)) return meanMargin > 0 ? 1 : meanMargin < 0 ? 0 : 0.5;
    return 0.5 * (1 + erf(meanMargin / (sd * Math.SQRT2)));
  }
  function erf(x) {
    const s = Math.sign(x), a = Math.abs(x), t = 1 / (1 + 0.3275911 * a);
    const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-a * a);
    return s * y;
  }

  // Two concrete events per position, scored with one league's rules (Sleeper keys).
  // strict mirrors leagueScorePoints signed in: a key the league leaves out scores 0;
  // otherwise the shared defaults apply. Yardage bonuses are not modelled.
  function eventPoints(pos, sc = {}, strict = false) {
    const g = (k, d) => (sc[k] != null ? Number(sc[k]) : strict ? 0 : d);
    const p = posGroup(pos);
    if (p === 'QB') return [
      { key: 'td', label: 'a passing TD', pts: g('pass_td', 4) },
      { key: 'y20', label: 'a 20-yard completion', pts: 20 * g('pass_yd', 0.04) }];
    if (p === 'RB') return [
      { key: 'td', label: 'a rushing TD', pts: g('rush_td', 6) },
      { key: 'y20', label: 'a 20-yard run', pts: 20 * g('rush_yd', 0.1) }];
    if (p === 'WR' || p === 'TE') return [
      { key: 'td', label: 'a receiving TD', pts: g('rec_td', 6) },
      { key: 'y20', label: 'a 20-yard catch', pts: g('rec', 1) + 20 * g('rec_yd', 0.1) + (p === 'TE' ? g('bonus_rec_te', 0) : 0) }];
    if (p === 'K') return [
      { key: 'td', label: 'a 40-49 yard field goal', pts: g('fgm_40_49', 4) },
      { key: 'y20', label: 'an extra point', pts: g('xpm', 1) }];
    if (p === 'DEF') return [
      { key: 'td', label: 'a defensive TD', pts: g('def_td', 6) },
      { key: 'y20', label: 'a sack', pts: g('sack', 1) }];
    return [
      { key: 'td', label: 'a sack', pts: g('idp_sack', 2) },
      { key: 'y20', label: 'a solo tackle', pts: g('idp_tkl_solo', 1) }];
  }

  // ---- ESPN plays
  // ESPN abbreviates players "F.Last" in play text. Parsed estimates are provisional:
  // only Sleeper's players_points ever feeds the odds.
  const NAME = "([A-Z][A-Za-z']*\\.(?:[A-Z][A-Za-z'.-]*)(?: (?:St\\. )?[A-Z][A-Za-z'-]+)?)";
  const YDS = '(?:for (-?\\d+) yards?|for no gain)';
  const RE_PASS = new RegExp(`${NAME} pass (?:[a-z]+ ){0,2}to ${NAME}.*?${YDS}`);
  const RE_INC = new RegExp(`${NAME} pass incomplete`);
  const RE_RUSH = new RegExp(`${NAME} (?:up the middle|left end|right end|left tackle|right tackle|left guard|right guard|scrambles[^.]*?|to [^.]*?)\\s*(?:to [^.]*?)?${YDS}`);
  const RE_INT = new RegExp(`${NAME} pass [^.]*?INTERCEPTED`);
  // A play ESPN wipes or flips on review: no estimate, Sleeper settles it.
  const VOID = /No Play|NULLIFIED|REVERSED|play was overturned/i;

  function parsePlay(text) {
    const t = String(text || '').replace(/^(\([^)]*\)\s*)+/, '');
    const td = /TOUCHDOWN/.test(t) && !/TOUCHDOWN NULLIFIED/i.test(t);
    if (VOID.test(t)) return { kind: 'void', stats: {} };
    const yards = m => (m == null ? 0 : Number(m));
    let m = RE_INT.exec(t);
    if (m) return { kind: 'int', stats: { [m[1]]: { pass_int: 1 } } };
    m = RE_PASS.exec(t);
    if (m) {
      const y = yards(m[3]);
      return { kind: 'pass', stats: {
        [m[1]]: { pass_yd: y, pass_td: td ? 1 : 0 },
        [m[2]]: { rec: 1, rec_yd: y, rec_td: td ? 1 : 0 } } };
    }
    if (RE_INC.test(t)) return { kind: 'incomplete', stats: {} };
    if (/ sacked /.test(t) || / kicks | punts |extra point|field goal/i.test(t)) return { kind: 'other', stats: {} };
    m = RE_RUSH.exec(t);
    if (m) return { kind: 'rush', stats: { [m[1]]: { rush_yd: yards(m[2]), rush_td: td ? 1 : 0 } } };
    return { kind: 'other', stats: {} };
  }
  // "Jaxon Smith-Njigba" -> "j.smith-njigba"; ESPN "J.Smith-Njigba" -> same.
  const abbrKey = (first, last) => `${String(first || '').trim().charAt(0)}.${String(last || '').trim()}`.toLowerCase().replace(/[^a-z.-]/g, '');
  const espnKey = s => String(s || '').toLowerCase().replace(/[^a-z.-]/g, '');

  // The latest summary is the authority on which plays exist: a play missing from it
  // was deleted, one now marked void earns nothing. Each id appears once; first-seen
  // time and the Sleeper total at that moment survive across polls.
  // prev: Map id -> play; plays: ESPN plays in order; sleeperPts(pid) -> current total.
  function mergePlays(prev, plays, ctx) {
    const next = new Map();
    for (const p of plays || []) {
      const id = String(p.id);
      if (!id || next.has(id)) continue;
      const parsed = parsePlay(p.text);
      const old = prev && prev.get(id);
      const players = {};
      for (const [abbr, stats] of Object.entries(parsed.stats)) {
        const pid = ctx.resolve(abbr, p.teamId);
        if (!pid) { players[abbr] = { pid: null, stats }; continue; }
        players[abbr] = { pid, stats, base: old?.players?.[abbr]?.base ?? ctx.sleeperPts(pid) };
      }
      next.set(id, { id, text: p.text, period: p.period, clock: p.clock, teamId: p.teamId, scoring: !!p.scoring,
        // ESPN's wallclock dates the play itself, so a backfilled or long-final play is
        // never read as fresh and shown on top of a Sleeper total that already has it.
        kind: parsed.kind, players, seenAt: old ? old.seenAt : ctx.now, at: old ? old.at : (Date.parse(p.wallclock) || ctx.now) });
    }
    return next;
  }
  // Estimated points still waiting on Sleeper, per player. A play stays pending until
  // Sleeper's total for that player moves off the value it had when the play arrived
  // (or `ttl` passes); after that Sleeper's own number includes it and the estimate is
  // dropped, so nothing is counted twice. A correction lands the same way. lastChange(pid)
  // is when his Sleeper total last moved: a move after the play happened (even before we
  // first saw the play) may already include it, so no estimate is shown on top.
  function pendingPoints(store, sleeperPts, score, now, ttl = 180000, lastChange = () => 0) {
    const out = {};
    for (const play of store.values()) {
      if (play.kind === 'void') continue;
      for (const x of Object.values(play.players)) {
        if (!x.pid) continue;
        const cur = sleeperPts(x.pid);
        const at = Math.min(play.seenAt, play.at ?? play.seenAt);
        if (cur !== x.base || now - at > ttl || (lastChange(x.pid) || 0) > at) continue;
        out[x.pid] = (out[x.pid] || 0) + score(x.pid, x.stats);
      }
    }
    return out;
  }

  // ---- poll schedule
  const FAST_MS = 15000, SLOW_MS = 300000;
  function nextDelay(st) {
    if (st.hidden) return null;
    const base = st.anyLive ? FAST_MS : SLOW_MS;
    if (!st.errors) return base;
    return Math.min(Math.max(base, SLOW_MS), base * 2 ** st.errors);
  }
  // run() resolves { anyLive }. One request at a time: a tick during a fetch joins it;
  // refresh() during a fetch queues one more run after it, for input that changed
  // after the fetch started (a game picked mid-poll).
  function createPoller({ run, setTimer = setTimeout, clearTimer = clearTimeout, onState = () => {} }) {
    const st = { anyLive: false, errors: 0, hidden: false, active: false, inflight: null, timer: null, lastOk: 0, lastError: null, again: false };
    const schedule = () => {
      if (st.timer) clearTimer(st.timer);
      st.timer = null;
      const d = st.active ? nextDelay(st) : null;
      if (d != null) st.timer = setTimer(tick, d);
      st.delay = d;
      onState(st);
    };
    function tick() {
      if (st.inflight) return st.inflight;
      st.inflight = Promise.resolve().then(run).then(res => {
        st.errors = 0; st.anyLive = !!(res && res.anyLive); st.lastOk = Date.now(); st.lastError = null;
      }, err => { st.errors++; st.lastError = err; }).then(() => {
        st.inflight = null;
        if (st.again && st.active && !st.hidden) { st.again = false; if (st.timer) clearTimer(st.timer); st.timer = null; return tick(); }
        st.again = false; schedule();
      });
      return st.inflight;
    }
    return {
      state: st,
      start() { if (st.active) return; st.active = true; tick(); },
      stop() { st.active = false; schedule(); },
      setHidden(hidden) {
        const was = st.hidden;
        st.hidden = !!hidden;
        if (!st.hidden && was && st.active) return tick();
        schedule();
      },
      tick,
      refresh() { if (st.inflight) { st.again = true; return st.inflight; } return tick(); },
    };
  }

  // Stable key for a snapshot: equal inputs give an equal key, so a poll that changed
  // nothing reuses the cached odds.
  function snapKey(snap) {
    const s = JSON.stringify(snap);
    let h = 0x811c9dc5;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193); }
    return (h >>> 0).toString(36) + ':' + s.length;
  }

  return { POS_CV, posGroup, cvOf, fracLeft, rng, gamma, drawFactor, simulate, winAfter, normalWin,
    eventPoints, parsePlay, abbrKey, espnKey, mergePlays, pendingPoints, nextDelay, createPoller, snapKey,
    FAST_MS, SLOW_MS };
});
