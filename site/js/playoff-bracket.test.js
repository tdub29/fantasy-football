// Playoff bracket seeding & live bracket panel tests.
//   node site/js/playoff-bracket.test.js
'use strict';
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
const H = new Function('window',
  `${cut('  const CURRENT_SEASON', '  // Position aging curves')}
   function rosterOwnedPicks() { return []; }
   ${cut('function isDynastyLeague(lg)', '  // The league whose format defines VOR replacement')}
   function rosSettings() { return {}; }
   function rosExpertRank() { return null; }
   ${cut('  const KTC_TEAM = {', '  // The one NFL team renderer.')}
   ${cut('  function rosCacheKey(lg) {', '  // Replacement level on the SAME rest-of-season basis')}
   ${cut('function offenseStarterCount', '  // Starting-lineup strength')}
   ${cut('function projUnitData()', 'function buildWhatIfTray')}
   return { championshipOdds, forecastWeeks, resolvePlayoffBracket, regularSeedOrder, playoffSettings, simKey };`
)(ctx.window);

const baseYuh = JSON.parse(JSON.stringify(ctx.window.LEAGUES.find(l => l.short_name === 'yuH')));
const yuhWb = [
  { m: 1, r: 1, t1: 4, t2: 2, w: null, l: null },
  { m: 2, r: 1, t1: 9, t2: 5, w: null, l: null },
  { m: 3, r: 2, t1: 1, t2: null, t2_from: { w: 1 }, w: null, l: null },
  { m: 4, r: 2, t1: 3, t2: null, t2_from: { w: 2 }, w: null, l: null },
  { m: 5, r: 2, p: 5, t1: null, t2: null, t1_from: { l: 1 }, t2_from: { l: 2 }, w: null, l: null },
  { m: 6, r: 3, p: 1, t1: null, t2: null, t1_from: { w: 3 }, t2_from: { w: 4 }, w: null, l: null },
  { m: 7, r: 3, p: 3, t1: null, t2: null, t1_from: { l: 3 }, t2_from: { l: 4 }, w: null, l: null },
];
const yuhLb = [
  { m: 1, r: 1, t1: 7, t2: 8, w: null, l: null },
  { m: 2, r: 1, t1: 6, t2: 10, w: null, l: null },
  { m: 3, r: 2, p: 1, t1: null, t2: null, t1_from: { w: 1 }, t2_from: { w: 2 }, w: null, l: null },
  { m: 4, r: 2, p: 3, t1: null, t2: null, t1_from: { l: 1 }, t2_from: { l: 2 }, w: null, l: null },
];

// 1) Played Round 1 via matchup scores (Sleeper w/l still null): losers eliminated, bye + winners simulate Rounds 2-3.
{
  const lg = {
    ...baseYuh,
    status: 'post_season',
    week: 16,
    last_scored_leg: 15,
    live_week: undefined,
    winners_bracket: JSON.parse(JSON.stringify(yuhWb)),
    losers_bracket: JSON.parse(JSON.stringify(yuhLb)),
    playoff_final_weeks: [15],   // week 15 totals were read after it ended
    playoff_matchups: {
      15: { 1: 124.48, 2: 95.64, 3: 147.6, 4: 76.6, 5: 160.2, 6: 140.14, 7: 140.0, 8: 106.04, 9: 139.4, 10: 107.58 },
    },
  };
  assert.equal(H.forecastWeeks(lg).ok, true, 'forecastWeeks remains ok after last_scored_leg passes 14 in post_season');

  const res = H.championshipOdds(lg, { sims: 400 });
  const byId = new Map(res.map(o => [o.rosterId, o]));

  // Round 1 losers (4 PapaZoot0, 9 tbonerito) must get 0 final and 0 title odds.
  assert.equal(byId.get(4).final, 0, 'Round 1 loser 4 gets 0 final odds');
  assert.equal(byId.get(4).title, 0, 'Round 1 loser 4 gets 0 title odds');
  assert.equal(byId.get(9).final, 0, 'Round 1 loser 9 (tbonerito) gets 0 final odds');
  assert.equal(byId.get(9).title, 0, 'Round 1 loser 9 (tbonerito) gets 0 title odds');

  // Bye teams (1, 3) and Round 1 winners (2, 5) continue simulating Rounds 2-3.
  for (const rid of [1, 2, 3, 5]) {
    assert(byId.get(rid).playoff === 1, `team ${rid} is in the playoff field`);
    assert(byId.get(rid).final > 0 && byId.get(rid).final < 1, `team ${rid} simulates Round 2 (final=${byId.get(rid).final})`);
    assert(byId.get(rid).title > 0 && byId.get(rid).title < 1, `team ${rid} simulates Round 3 (title=${byId.get(rid).title})`);
  }
  assert.equal(byId.get(1).bye, 1);
  assert.equal(byId.get(3).bye, 1);
  assert.equal(byId.get(2).bye, 0);
  assert.equal(byId.get(5).bye, 0);

  // Conservation laws hold.
  assert(Math.abs(res.reduce((s, o) => s + o.title, 0) - 1) < 1e-9, 'title mass sums to 1');
  assert(Math.abs(res.reduce((s, o) => s + o.final, 0) - 2) < 1e-9, 'final mass sums to 2');
  assert(Math.abs(res.reduce((s, o) => s + o.playoff, 0) - 6) < 1e-9, 'playoff mass sums to 6');

  // Toilet bowl / losers bracket: Round 1 losers (8, 10) cannot win 1.01; winners (6, 7) split 1.01.
  assert.equal(byId.get(8).first, 0, 'losers bracket R1 loser 8 gets 0 chance at 1.01');
  assert.equal(byId.get(10).first, 0, 'losers bracket R1 loser 10 gets 0 chance at 1.01');
  assert(byId.get(6).first > 0 && byId.get(7).first > 0, 'losers bracket R1 winners simulate 1.01');
  assert(Math.abs(res.reduce((s, o) => s + (o.first || 0), 0) - 1) < 1e-9, '1.01 odds sum to 1');
}

// 2) Played rounds via Sleeper w/l directly (without playoff_matchups) + Rounds 2 and 3 completion.
{
  const wbR1Done = JSON.parse(JSON.stringify(yuhWb));
  wbR1Done[0].w = 2; wbR1Done[0].l = 4;
  wbR1Done[1].w = 5; wbR1Done[1].l = 9;
  const lgR1 = { ...baseYuh, status: 'post_season', week: 16, last_scored_leg: 14, live_week: undefined, winners_bracket: wbR1Done };
  const resR1 = H.championshipOdds(lgR1, { sims: 300 });
  const m1 = new Map(resR1.map(o => [o.rosterId, o]));
  assert.equal(m1.get(4).title, 0);
  assert.equal(m1.get(9).title, 0);
  assert(m1.get(1).title > 0 && m1.get(2).title > 0 && m1.get(3).title > 0 && m1.get(5).title > 0);

  // Round 2 also decided: 1 beats 2, 5 beats 3 -> only 1 and 5 reach finals and compete for title.
  const wbR2Done = JSON.parse(JSON.stringify(wbR1Done));
  wbR2Done[2].t2 = 2; wbR2Done[2].w = 1; wbR2Done[2].l = 2;
  wbR2Done[3].t2 = 5; wbR2Done[3].w = 5; wbR2Done[3].l = 3;
  const resR2 = H.championshipOdds({ ...lgR1, week: 17, winners_bracket: wbR2Done }, { sims: 300 });
  const m2 = new Map(resR2.map(o => [o.rosterId, o]));
  assert.equal(m2.get(2).final, 0); assert.equal(m2.get(2).title, 0);
  assert.equal(m2.get(3).final, 0); assert.equal(m2.get(3).title, 0);
  assert.equal(m2.get(1).final, 1); assert.equal(m2.get(5).final, 1);
  assert(m2.get(1).title > 0 && m2.get(5).title > 0);
  assert(Math.abs(m2.get(1).title + m2.get(5).title - 1) < 1e-9);

  // Championship finished: winner gets 1.0 title & 1.0 final; runner-up gets 0 title & 1.0 final.
  const wbDone = JSON.parse(JSON.stringify(wbR2Done));
  wbDone[5].t1 = 1; wbDone[5].t2 = 5; wbDone[5].w = 5; wbDone[5].l = 1;
  const resDone = H.championshipOdds({ ...lgR1, status: 'complete', week: 18, winners_bracket: wbDone }, { sims: 50 });
  const mDone = new Map(resDone.map(o => [o.rosterId, o]));
  assert.equal(mDone.get(5).title, 1); assert.equal(mDone.get(5).final, 1);
  assert.equal(mDone.get(1).title, 0); assert.equal(mDone.get(1).final, 1);
}

// 3) Bracket structure overrides regular-season records when records disagree with Sleeper bracket.
{
  const flipped = {
    ...baseYuh,
    status: 'post_season',
    week: 16,
    last_scored_leg: 15,
    live_week: undefined,
    rosters: baseYuh.rosters.map(r => r.roster_id === 9
      ? { ...r, wins: 14, losses: 0, fpts: 3000 }
      : r.roster_id === 1 ? { ...r, wins: 7, losses: 7, fpts: 1600 } : r),
    winners_bracket: JSON.parse(JSON.stringify(yuhWb)),
    playoff_final_weeks: [15],
    playoff_matchups: { 15: { 4: 80, 2: 110, 9: 139.4, 5: 160.2 } },
  };
  const res = H.championshipOdds(flipped, { sims: 200 });
  const byId = new Map(res.map(o => [o.rosterId, o]));
  assert.equal(byId.get(9).title, 0, '14-0 record cannot override Round 1 loss in winners_bracket');
  assert.equal(byId.get(1).bye, 1, 'winners_bracket Round 2 seed keeps its bye despite altered record');
}

// 4) In-progress Week 15 lock: finished matchup (5 vs 9, 0 games left) eliminates loser 9 immediately.
{
  const teams = new Set(Object.values(ctx.window.PLAYERS).map(p => p.team).filter(Boolean));
  const games = Object.fromEntries([...teams].map(t => [t, ['post', 4, 0, true]]));
  games.KC = ['pre', 0, 0, false];
  games.NE = ['pre', 0, 0, false];
  const noKcStarter = pid => pid && pid !== '0' && !['KC', 'NE'].includes(ctx.window.PLAYERS?.[pid]?.team);
  const r5 = baseYuh.rosters.find(r => r.roster_id === 5);
  const r9 = baseYuh.rosters.find(r => r.roster_id === 9);
  const s5 = (r5.starters || []).filter(noKcStarter);
  const s9 = (r9.starters || []).filter(noKcStarter);
  const pts5 = Object.fromEntries(s5.map((p, i) => [p, i === 0 ? 160.2 : 0]));
  const pts9 = Object.fromEntries(s9.map((p, i) => [p, i === 0 ? 139.4 : 0]));
  const rostersLive = {
    5: { starters: s5, pts: pts5, points: 160.2 },
    9: { starters: s9, pts: pts9, points: 139.4 },
  };
  const lgLive = {
    ...baseYuh,
    status: 'post_season',
    week: 15,
    last_scored_leg: 14,
    winners_bracket: JSON.parse(JSON.stringify(yuhWb)),
    live_week: { week: 15, games, settlementGames: games, rosters: rostersLive },
  };
  const res = H.championshipOdds(lgLive, { sims: 200 });
  const byId = new Map(res.map(o => [o.rosterId, o]));
  assert.equal(byId.get(9).final, 0, 'in-progress week lock eliminates tbonerito when both sides have 0 left');
  assert.equal(byId.get(9).title, 0);
  assert(byId.get(5).title > 0);
}

// 5) Shared bracket renderer: live playoff panel reuses renderBracketBlock & History calls it;
//    outside playoffs Schedule Difficulty stays as is; liveRefresh runs with FF_ACCOUNT.
{
  function fakeDocument() {
    const make = (tag) => ({
      tag, nodeType: 1, children: [], dataset: {}, style: { setProperty() {} }, attrs: {},
      className: '',
      get classList() { return { contains: c => this.className.split(/\s+/).includes(c) }; },
      setAttribute(k, v) { this.attrs[k] = v; },
      hasAttribute(k) { return k in this.attrs; },
      addEventListener() {},
      appendChild(c) { this.children.push(c); return c; },
      get textContent() { return this.children.map(c => c.textContent).join(''); },
      findAll(cls) {
        const out = [];
        const walk = (n) => {
          if (n.nodeType !== 1) return;
          if ((n.className || '').split(/\s+/).includes(cls)) out.push(n);
          for (const c of n.children) walk(c);
        };
        walk(this);
        return out;
      },
    });
    return { createElement: make, createTextNode: t => ({ nodeType: 3, textContent: String(t) }) };
  }
  const doc = fakeDocument();
  const ui = new Function('window', 'document',
    `${cut('  const h = (tag, props={}, ...children) => {', '  // A data file that failed to load')}
     ${cut('  const ord = (n) =>', '  function renderLeagueHistory(')}
     ${cut('  // ---- live sleeper', '  // ---- end live sleeper')}
     ${cut('  const KTC_TEAM = {', '  // The one NFL team renderer.')}
     ${cut('function offenseStarterCount', '  // Starting-lineup strength')}
     ${cut('function projPosGroup(pos)', '  // A projection scored under THIS league')}
     ${cut('  const _liveBracketState = new Map();', '  function faabLeagueRecord')}
     function leagueUserId(lg) { return '726629031964975104'; }
     function fantasySos(lg) {
       return { curWeek: 10, lastWeek: 14, rows: lg.rosters.map((r, i) => ({
         rosterId: r.roster_id, team: r.team_name, isMe: r.is_me, rank: i + 1,
         remaining: 110, played: 105, weeks: [], opponentByeSlots: 0, opponentByePts: 0,
       })) };
     }
     ${cut('  function forecastPct', '  function projPosGroup')}
     ${cut('  function playoffSettings(lg) {', '  // Only forecast a fully covered')}
     ${cut('  function regularSeedOrder(lg) {', '  function* championshipRun')}
     const fmt = { decimal: (n, d = 1) => Number(n || 0).toFixed(d) };
     return { renderBracketBlock, fantasySosPanel, isLeagueInPlayoffs, forecastPct };`
  )(ctx.window, doc);

  assert.equal(ui.forecastPct(0), '0%');
  assert.equal(ui.forecastPct(0.002), '<1%');

  const lgLivePanel = {
    ...baseYuh,
    status: 'post_season',
    week: 16,
    last_scored_leg: 15,
    live_week: undefined,
    winners_bracket: JSON.parse(JSON.stringify(yuhWb)),
    playoff_final_weeks: [15],
    playoff_matchups: { 15: { 1: 124.48, 2: 95.64, 3: 147.6, 4: 76.6, 5: 160.2, 9: 139.4 } },
  };
  const forecast = {
    ok: true,
    // Round 2: 1 vs 2 and 3 vs 5, as the sims number them.
    matchups: { 3: { t1: 1, t2: 2, win1: 0.64, p1: 120, p2: 110 }, 4: { t1: 3, t2: 5, win1: 0.41, p1: 112, p2: 118 } },
  };
  const panel = ui.fantasySosPanel(lgLivePanel, forecast);
  assert(panel.className.includes('playoff-bracket-panel'), 'during playoffs renders playoff bracket panel');
  assert(panel.findAll('bracket').length === 1, 'uses shared .bracket markup');
  assert(panel.findAll('br-game').length >= 7, 'renders sleeper bracket games + byes');
  assert(panel.findAll('won').length >= 2, 'highlights winners with .won');
  assert(panel.findAll('lost').length >= 2, 'dims losers with .lost');
  // Each game shows that matchup's win odds, not title odds: settled games 100% / 0%, open ones the sims'.
  const oddsChips = panel.findAll('br-match-odds').map(n => n.textContent);
  for (const want of ['64%', '36%', '41%', '59%']) assert(oddsChips.includes(want), `open Round 2 games show ${want}: ${oddsChips}`);
  assert.deepEqual([oddsChips.filter(t => t === '100%').length, oddsChips.filter(t => t === '0%').length], [2, 2], 'both Round 1 games read as settled');

  const regularSeason = { ...baseYuh, status: 'in_season', week: 10, winners_bracket: null };
  const sos = ui.fantasySosPanel(regularSeason, null);
  assert(sos.className.includes('sos-panel'), 'outside playoffs keeps Schedule Difficulty panel');

  // Verify History calls renderBracketBlock and liveRefresh is not skipped by window.FF_ACCOUNT.
  const histSlice = cut('  function renderLeagueHistory(', '        for (const d of s.drafts)');
  assert(histSlice.includes('renderBracketBlock('), 'History must call shared renderBracketBlock');
  assert(!histSlice.includes('br-games'), 'History must not duplicate bracket markup');
  assert(!/if\s*\(\s*window\.FF_ACCOUNT\s*\|\|\s*navigator\.webdriver\s*\)/.test(app),
    'liveRefresh must not be skipped when window.FF_ACCOUNT is loaded');
}

// 6) Reseeded bracket (PhiKap playoff_seed_type === 1): Round 2 open slots pair #1 seed vs worst R1 winner.
{
  const phikap = JSON.parse(JSON.stringify(ctx.window.LEAGUES.find(l => l.short_name === 'Phi Kap Fantasy')));
  const pkWb = [
    { m: 1, r: 1, t1: 3, t2: 7, w: null, l: null },
    { m: 2, r: 1, t1: 11, t2: 12, w: null, l: null },
    { m: 3, r: 2, t1: 9, t2: null, w: null, l: null },
    { m: 4, r: 2, t1: 8, t2: null, w: null, l: null },
    { m: 5, r: 2, p: 5, t1: null, t2: null, w: null, l: null },
    { m: 6, r: 3, p: 1, t1: null, t2: null, t1_from: { w: 3 }, t2_from: { w: 4 }, w: null, l: null },
    { m: 7, r: 3, p: 3, t1: null, t2: null, t1_from: { l: 3 }, t2_from: { l: 4 }, w: null, l: null },
  ];
  const lgPk = {
    ...phikap, status: 'post_season', week: 16, last_scored_leg: 15, live_week: undefined,
    winners_bracket: pkWb,
    // Seed order in PhiKap: 9 (#1), 8 (#2), 12 (#3), 3 (#4), 7 (#5), 11 (#6).
    // Suppose 7 (#5) and 12 (#3) win R1: 9 (#1) must face 7 (#5), and 8 (#2) must face 12 (#3).
    playoff_final_weeks: [15],
    playoff_matchups: { 15: { 3: 110, 7: 140, 11: 100, 12: 130 } },
  };
  const plan = H.resolvePlayoffBracket(pkWb, lgPk, H.playoffSettings(lgPk), H.regularSeedOrder(lgPk));
  const m3 = plan.nodes.find(m => m.m === 3), m4 = plan.nodes.find(m => m.m === 4);
  assert.equal(m3.t2, 7, 'reseed pairs #1 seed (9) with worst remaining R1 winner (7)');
  assert.equal(m4.t2, 12, 'reseed pairs #2 seed (8) with best remaining R1 winner (12)');
  const resPk = H.championshipOdds(lgPk, { sims: 200 });
  const pkMap = new Map(resPk.map(o => [o.rosterId, o]));
  assert.equal(pkMap.get(3).title, 0);
  assert.equal(pkMap.get(11).title, 0);
  assert(pkMap.get(9).title > 0 && pkMap.get(8).title > 0 && pkMap.get(7).title > 0 && pkMap.get(12).title > 0);
}

// 7) Schedule kickoff fallback locks finished games when ESPN scoreboard is blocked/null.
{
  const fbMod = new Function('window',
    `${cut('  function kickoffGamesFallback', '  // A pull newer than the build paints first')}
     return { kickoffGamesFallback, mergeKickoffGames };`
  )(ctx.window);
  // Week 15 kickoffs (site/data/weekly-rankings.js at ab1f23c); the live file only holds the current week.
  const week15 = JSON.parse(fs.readFileSync(`${__dirname}/_fixtures/week-15-kickoffs.json`, 'utf8'));
  // Monday morning 2026-12-21T17:50Z (9:50am PST): Thu/Sat/Sun games >4h past kickoff; MNF NE@KC hasn't kicked off yet.
  const monMorning = Date.parse('2026-12-21T17:50:00Z');
  const fb = fbMod.kickoffGamesFallback(week15, 15, monMorning);
  assert(fb && Object.keys(fb).length >= 30, 'builds fallback clocks for Week 15 teams');
  assert.deepEqual(fb.BUF, ['post', 4, 0, true], 'Sunday/Saturday games >4h after kickoff lock as post/done');
  assert.deepEqual(fb.DET, ['post', 4, 0, true], 'Sunday Night Football >4h after kickoff locks as post/done');
  assert.deepEqual(fb.NE, ['pre', 0, 0, false], 'upcoming Monday Night Football stays pre');
  assert.deepEqual(fb.KC, ['pre', 0, 0, false], 'upcoming Monday Night Football stays pre');
  // Mid-game calculation (2h after DET@MIN kickoff): period 3, clock 900 -> 50% remaining.
  const midSnf = fbMod.kickoffGamesFallback(week15, 15, Date.parse('2026-12-21T03:20:00Z'));
  assert.deepEqual(midSnf.DET, ['in', 3, 900, false]);
  // Merge upgrades stale pre clocks without overwriting an already-final entry.
  const merged = fbMod.mergeKickoffGames({
    BUF: ['pre', 0, 0, false],
    DAL: ['post', 4, 0, true],
    NE: ['pre', 0, 0, false],
  }, fb);
  assert.deepEqual(merged.BUF, ['post', 4, 0, true]);
  assert.deepEqual(merged.DAL, ['post', 4, 0, true]);
  assert.deepEqual(merged.NE, ['pre', 0, 0, false]);
  assert.equal(fbMod.kickoffGamesFallback(week15, 16, monMorning), null, 'ignores mismatched week');
}

console.log('playoff-bracket.test.js: all checks passed');
