// Exact playoff scenarios (Standings, the "Scenarios" button on each row). The write-up claims
// clinches and eliminations, so every claim is checked against a brute force that
// enumerates every game and every weekly median split, seeding with a full sort.
//   node site/js/playoff-scenarios.test.js
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const root = `${__dirname}/..`;
const ctx = { window: {} };
for (const f of ['leagues.js', 'schedule.js']) vm.runInNewContext(fs.readFileSync(`${root}/data/${f}`, 'utf8'), ctx);
const app = fs.readFileSync(`${__dirname}/app.js`, 'utf8');
const cut = (a, b) => {
  const i = app.indexOf(a), j = app.indexOf(b, i);
  assert(i >= 0 && j > i, `slice failed: ${a}`);
  return app.slice(i, j);
};
const math = new Function(`${cut('  // Exact playoff paths', "  // One team's playoff scenarios")} return playoffScenarioMath;`)();
// One team's expansion with the real h() from app.js on a minimal DOM, read back as text.
function fakeDocument() {
  const el = tag => ({ tag, nodeType: 1, children: [], dataset: {}, style: { setProperty() {} }, attrs: {},
    setAttribute(k, v) { this.attrs[k] = v; }, hasAttribute(k) { return k in this.attrs; }, addEventListener() {},
    appendChild(c) { this.children.push(c); return c; },
    get textContent() { return (['p', 'li', 'div', 'tr'].includes(this.tag) ? '\n' : '') + this.children.map(c => c.textContent).join(''); } });
  return { createElement: el, createTextNode: t => ({ nodeType: 3, textContent: t }) };
}
const writeup = new Function('window', 'document',
  `${cut('  const h = (tag, props={}, ...children) => {', '  // A data file that failed to load')}
   ${cut('  // Exact playoff paths', '  function forecastPct')}
   ${cut('  function forecastPct', '  function projPosGroup')}
   return playoffScenarios;`);
const renderText = (lg, sched, remaining, median, team) => {
  const win = { FANTASY_SCHEDULE: { leagues: { [lg.id]: sched } } };
  const perWeek = median ? 2 : 1, scenarios = Array.from({ length: remaining.length * perWeek + 1 }, (_, gain) => ({ gain, p: 0.1, playoff: 0.5, bye: 0 }));
  const rows = new Map(lg.rosters.map(r => [r.roster_id, { playoff: 0.5, scenarios }]));
  const build = writeup(win, fakeDocument())({ ...lg, week: 13 }, { ok: true, remaining, median, perWeek, byes: 0, rows });
  return build(lg.rosters.find(r => r.team_name.trim() === team)).textContent;
};

// ---- brute force: every head-to-head result, every median split, full-sort seeding ----
function combos(arr, k) {
  if (!k) return [[]];
  return arr.flatMap((x, i) => combos(arr.slice(i + 1), k - 1).map(c => [x, ...c]));
}
function brute(lg, sched, remaining, median) {
  const rs = lg.rosters, n = rs.length, P = lg.playoff_teams, D = lg.divisions > 1 ? lg.divisions : 0;
  const B = (1 << Math.ceil(Math.log2(P))) - P, ids = rs.map(r => r.roster_id);
  const games = remaining.flatMap(w => Object.entries(sched.weeks[w]).filter(([a, b]) => +a < +b).map(([a, b]) => [+a, +b]));
  const splits = median ? remaining.map(() => combos(ids, n / 2)) : [];
  const seed = (F, x, worst) => {
    const ord = ids.slice().sort((a, b) => (F[b] - F[a]) || (a === x ? (worst ? 1 : -1) : b === x ? (worst ? -1 : 1) : a - b));
    const div = id => rs.find(r => r.roster_id === id).division, heads = [];
    if (D) for (const i of ord) if (!heads.some(j => div(j) === div(i))) heads.push(i);
    return heads.concat(ord.filter(i => !heads.includes(i))).indexOf(x);
  };
  const out = [];
  const finish = gains => {
    const F = {};
    for (const r of rs) F[r.roster_id] = r.wins + (r.ties || 0) / 2 + gains[r.roster_id];
    const st = {};
    for (const x of ids) {
      const w = seed(F, x, true), b = seed(F, x, false);
      st[x] = { in: w < P, out: b >= P, bye: w < B };
    }
    out.push({ gains: { ...gains }, F, st });
  };
  const walkMedian = (k, gains) => {
    if (k === splits.length) return finish(gains);
    for (const s of splits[k]) { s.forEach(id => gains[id]++); walkMedian(k + 1, gains); s.forEach(id => gains[id]--); }
  };
  for (let mask = 0; mask < 1 << games.length; mask++) {
    const gains = Object.fromEntries(ids.map(id => [id, 0]));
    games.forEach(([a, b], g) => { gains[mask >> g & 1 ? a : b]++; });
    median ? walkMedian(0, gains) : finish(gains);
  }
  return out;
}
// A path is a list of conditions: a record band (ge or le over the remaining results) or a
// relative one (the team's final record gt, eq or lt the rival's).
const holds = (path, w, x) => path.conds.every(c => c.rel
  ? (c.rel === 'gt' ? w.F[x] > w.F[c.id] : c.rel === 'eq' ? w.F[x] === w.F[c.id] : w.F[c.id] > w.F[x])
  : 'min' in c ? (c.min == null || w.gains[c.id] >= c.min) && (c.max == null || w.gains[c.id] <= c.max)
  : c.ge ? w.gains[c.id] >= c.wins : w.gains[c.id] <= c.wins);
const said = p => p.conds.map(c => c.text).join(' and ') + (p.note ? ` (${p.note})` : '');
// Every claim in res must hold in every brute-force world, and the paths must cover them all.
function crossCheck(label, lg, sched, remaining, median) {
  const res = math(lg, sched, remaining, median), worlds = brute(lg, sched, remaining, median);
  assert(res, `${label}: math returned null`);
  for (const r of lg.rosters) {
    const id = r.roster_id, allIn = worlds.every(w => w.st[id].in), allOut = worlds.every(w => w.st[id].out);
    assert.equal(res.clinched.some(c => c.id === id), allIn, `${label}: ${r.team_name} clinch status`);
    assert.equal(res.eliminated.includes(r.team_name.trim()), allOut, `${label}: ${r.team_name} elimination status`);
    const c = res.clinched.find(c => c.id === id);
    if (c) assert.equal(c.bye, worlds.every(w => w.st[id].bye), `${label}: ${r.team_name} bye status`);
  }
  for (const b of res.bubble) {
    const yes = [...b.clinch, ...b.inIf], x = b.id, T = b.byRecord.length - 1, msg = s => `${label}: ${b.name} ${s}`;
    for (const w of worlds) {
      const s = w.st[x];
      for (const p of yes) if (holds(p, w, x)) assert(s.in, msg(`"${said(p)}" is not a clinch`));
      for (const p of b.elim) if (holds(p, w, x)) assert(s.out, msg(`"${said(p)}" does not eliminate`));
      for (const p of b.tie) if (holds(p, w, x)) {
        assert(!s.out && !s.in, msg(`"${said(p)}" is not a points-only world`));
      }
      if (s.in) assert(yes.some(p => holds(p, w, x)), msg('clinching world not covered'));
      if (s.out) assert(b.elim.some(p => holds(p, w, x)), msg('eliminating world not covered'));
      if (!s.out && !s.in) assert(b.tie.some(p => holds(p, w, x)), msg('points-only world not covered'));
    }
    // "holds even if R wins out": some world satisfies the path with R winning every result.
    for (const p of yes) {
      const m = /holds even if (.+) wins/.exec(p.note || '');
      if (!m) continue;
      const rid = lg.rosters.find(r => r.team_name.trim() === m[1]).roster_id;
      assert(worlds.some(w => holds(p, w, x) && w.gains[rid] === T), msg(`even-if note "${p.note}"`));
    }
    // The compact row by own remaining record, best first.
    b.byRecord.forEach((st, i) => {
      const at = worlds.filter(w => w.gains[x] === T - i), any = f => at.some(w => f(w.st[x]));
      const want = !any(s => !s.in) ? 'In' : !any(s => !s.out) ? 'Out' : any(s => s.in) ? 'Help' : 'Points';
      assert.equal(st, want, msg(`byRecord at ${T - i} wins`));
    });
  }
  return res;
}
const text = b => [
  `${b.name} (${b.record})`,
  ...(b.compact ? ['(paths over five per section: compact table row instead)'] : []),
  ...[['Clinches with', b.clinch], ['In if', b.inIf], ['Points tiebreaker', b.tie], ['Eliminated if', b.elim]]
    .flatMap(([l, ps]) => ps.length ? [`${l}:`, ...ps.map((p, i) => `  - ${i ? 'or ' : ''}${p.conds.length ? said(p) : `any other results${p.note ? ` (${p.note})` : ''}`}`)] : [`${l}: none`]),
  `By own record (${b.byRecord.length - 1} left, best first): ${b.byRecord.join(', ')}`,
].join('\n');

const league = name => {
  // JSON copy: arrays from the vm realm would carry its Array prototype into deepEqual.
  const lg = JSON.parse(JSON.stringify(ctx.window.LEAGUES.find(l => l.short_name === name)));
  return { lg, sched: JSON.parse(JSON.stringify(ctx.window.FANTASY_SCHEDULE.leagues[lg.id])), remaining: [13, 14] };
};

// ---- Password is taco: median league, 6 of 10, no divisions ----
// Too many median splits to brute force here (65M worlds); the synthetic median league below
// brute-forces the same code path, and these assertions pin the oracle.
{
  const { lg, sched, remaining } = league('Password is taco');
  const t0 = performance.now(), res = math(lg, sched, remaining, true), ms = performance.now() - t0;
  assert.deepEqual(res.clinched.map(c => c.name).sort(), ['Karl Havoc', 'Mahomies', 'Santa Cruz Brockies', 'Scrote Squad', 'Wood Grain Grippers']);
  assert.deepEqual(res.eliminated.slice().sort(), ['Pre bobby Mud Dogs', 'What Pieces']);
  assert.equal(res.open, 1);
  assert.deepEqual(res.bubble.map(b => b.name).sort(), ['Boutte Hunter', 'Captain Insano', 'Give Rome Dome']);
  const bh = res.bubble.find(b => b.name === 'Boutte Hunter'), grd = res.bubble.find(b => b.name === 'Give Rome Dome');
  const ins = res.bubble.find(b => b.name === 'Captain Insano');
  assert.deepEqual(bh.plays, [{ week: 13, opp: 'Mahomies' }, { week: 14, opp: 'Santa Cruz Brockies' }]);
  // Insano tops out at 10 wins, so Boutte is in outright exactly when he finishes ahead of
  // Give Rome Dome, decided on PF when they finish level, and out when Rome Dome finishes ahead.
  assert.equal(bh.clinch.length, 0);
  assert.deepEqual(bh.inIf.map(said), ['finishes with a better record than Give Rome Dome (holds even if Captain Insano wins all four)']);
  // Captain Insano can also finish at 10 in those worlds, so he is named too.
  assert.deepEqual(bh.tie.map(said), ["ties Give Rome Dome's record (PF decides among teams level on record; current PF Boutte Hunter 1435.08, Give Rome Dome 1430.42, Captain Insano 1433.74)"]);
  assert.deepEqual(bh.elim.map(said), ['Give Rome Dome finishes with a better record']);
  assert.deepEqual(grd.inIf.map(said), ['finishes with a better record than Boutte Hunter (holds even if Captain Insano wins all four)']);
  assert.equal(ins.clinch.length + ins.inIf.length, 0, 'Captain Insano can at most tie at 10 wins');
  assert.deepEqual(ins.tie.map(said), ['wins all four and Give Rome Dome loses all four and Boutte Hunter loses all four (needs the points tiebreaker)']);
  // Hand check of the relative paths on the worlds the math itself enumerated for Boutte.
  for (const b of [bh, grd]) assert(!b.compact);
  const page = renderText(lg, sched, remaining, true, 'Boutte Hunter');
  assert(page && !page.includes('[object'), 'write-up renders elements, not "[object ...]" strings');
  assert(page.includes('finishes with a better record than Give Rome Dome') && page.includes('Win out'), 'sections and table render');
  assert(/1 of 6 berths open\. Also alive: (Give Rome Dome, Captain Insano|Captain Insano, Give Rome Dome)\./.test(page), 'league context line');
  assert(renderText(lg, sched, remaining, true, 'Mahomies').includes('Clinched'), 'clinched team says so');
  assert(renderText(lg, sched, remaining, true, 'What Pieces').includes('Eliminated'), 'eliminated team says so');
  console.log(`Boutte Hunter expansion:${page}
`);
  console.log(`${[bh, grd, ins].map(text).join('\n\n')}\n(Password is taco solved in ${ms.toFixed(0)} ms)\n`);
}

// ---- yuH: 2 divisions, 6 of 10, no median; brute force covers all 1024 outcomes ----
{
  const { lg, sched, remaining } = league('yuH');
  const res = crossCheck('yuH', lg, sched, remaining, false);
  const burrow = res.clinched.find(c => c.name === 'Wyd step Burrow?');
  assert(burrow && burrow.div === 1 && burrow.bye, 'Burrow has clinched Division 1 and a bye');
  // The brief said Dr.F had clinched. It has not: Dr.F 0-2 while Larsswag10 beats Jenny and
  // Burrow, Wake N Baker beats MT EVEREST, CeeDeez beats Noah and Wake, PapaZoot0 beats
  // Dr.F and MT EVEREST leaves four wildcards at 8-6 against Dr.F at 7-7.
  const drf = res.bubble.find(b => b.name === 'Dr.F');
  assert(drf, 'Dr.F is still on the bubble');
  assert.deepEqual(drf.clinch.map(said), ['wins both']);
  const page = renderText(lg, sched, remaining, false, 'Dr.F');
  assert(page && !page.includes('[object'), 'yuH write-up renders cleanly');
  console.log(`${text(drf)}\n`);
}

// ---- Phi Kap Fantasy: 12 teams, 2 divisions; brute force covers all 4096 outcomes ----
{
  const { lg, sched, remaining } = league('Phi Kap Fantasy');
  crossCheck('Phi Kap', lg, sched, remaining, false);
}

// ---- synthetic, hand-checked: 4 teams, 2 make it, one week left ----
{
  const lg = { playoff_teams: 2, divisions: 0, rosters: [
    { roster_id: 1, team_name: 'A', wins: 4, losses: 1 }, { roster_id: 2, team_name: 'B', wins: 3, losses: 2 },
    { roster_id: 3, team_name: 'C', wins: 3, losses: 2 }, { roster_id: 4, team_name: 'D', wins: 0, losses: 5 }] };
  const sched = { weeks: { 6: { 1: 4, 4: 1, 2: 3, 3: 2 } } };
  const res = crossCheck('synthetic', lg, sched, [6], false);
  // A ends at 4 or 5 and at most the B/C winner can match it: clinched. B and C play for the
  // last spot outright, since the loser ends at 3 behind A and the winner. D tops out at 1.
  assert.deepEqual(res.clinched.map(c => c.name), ['A']);
  assert.deepEqual(res.eliminated, ['D']);
  const b = res.bubble.find(x => x.name === 'B');
  assert.deepEqual(b.clinch.map(said), ['beats C']);
  assert.deepEqual(b.elim.map(said), ['loses to C']);
  assert.equal(b.inIf.length + b.tie.length, 0);
}

// ---- synthetic median league: brute force walks every weekly median split ----
{
  const recs = [[7, 3], [6, 4], [5, 5], [5, 5], [4, 6], [3, 7]];
  const lg = { playoff_teams: 3, divisions: 0, rosters: recs.map(([w, l], i) => ({ roster_id: i + 1, team_name: `T${i + 1}`, wins: w, losses: l, fpts: 1000 + i })) };
  const sched = { weeks: { 6: { 1: 6, 6: 1, 2: 5, 5: 2, 3: 4, 4: 3 }, 7: { 1: 5, 5: 1, 2: 3, 3: 2, 4: 6, 6: 4 } } };
  const res = crossCheck('synthetic median', lg, sched, [6, 7], true);
  assert(res.bubble.some(b => [...b.inIf, ...b.tie, ...b.elim].some(p => p.conds.some(c => c.rel))), 'relative conditions are exercised');
}

// ---- synthetic, nothing left to decide: every team clinched or eliminated ----
{
  const lg = { id: 'settled', playoff_teams: 2, divisions: 0, rosters: [
    { roster_id: 1, team_name: 'A', wins: 5, losses: 0, fpts: 1 }, { roster_id: 2, team_name: 'B', wins: 5, losses: 0, fpts: 1 },
    { roster_id: 3, team_name: 'C', wins: 0, losses: 5, fpts: 1 }, { roster_id: 4, team_name: 'D', wins: 0, losses: 5, fpts: 1 }] };
  const sched = { weeks: { 6: { 1: 3, 3: 1, 2: 4, 4: 2 } } };
  const res = crossCheck('settled', lg, sched, [6], false);
  assert.equal(res.bubble.length, 0);
  const page = renderText(lg, sched, [6], false, 'A');
  assert(page.includes('All 2 berths are clinched.') && page.includes('Clinched') && !page.includes('[object'), 'settled league reads clinched');
}

console.log('playoff-scenarios: all checks passed');
