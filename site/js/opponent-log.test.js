// Opponent game log: the weekly table's opponent cell lists who that team has faced.
const assert = require('node:assert/strict');
const fs = require('node:fs');

const app = fs.readFileSync(`${__dirname}/app.js`, 'utf8').replace(/\r\n/g, '\n');
const s = app.indexOf('  // ---- opponent game log'), e = app.indexOf('  // ---- end opponent game log', s);
assert(s >= 0 && e > s, 'opponent game log block missing');
const group = p => ({ LB: 'LB', S: 'DB', DB: 'DB' }[p] || 'DL');
const build = new Function('nflTeam', 'LIVE_IDP_POS', 'projPosGroup', `${app.slice(s, e)}\nreturn buildOpponentLog;`)(
  t => ({ code: t === 'LA' ? 'LAR' : t }), new Set(['LB', 'DB', 'DL', 'S']), group);
const row = (id, position, opponent, stats, team = 'PHI') => ({ player_id: id, team, opponent, stats,
  player: { position, first_name: 'P', last_name: id } });

const rb = build([
  { week: 1, rows: [row('a', 'RB', 'LA', { rush_att: 9, v: 4 }), row('b', 'RB', 'LAR', { rec_tgt: 2, v: 9 }),
    row('c', 'RB', 'LAR', { gp: 1, v: 0 }), row('d', 'RB', 'MIA', { rush_att: 20, v: 30 })] },
  { week: 2, rows: [row('a', 'RB', 'MIA', { rush_att: 5, v: 5 })] },
  { week: 3, rows: [row('a', 'RB', 'LAR', { rush_att: 5, v: 5 }, 'NYJ')] },
], 'LAR', 'RB', x => x.v);
assert.deepEqual(rb.map(w => [w.week, w.team, w.pts, w.players.map(p => p.id)]),
  [[3, 'NYJ', 5, ['a']], [1, 'PHI', 13, ['b', 'a']]],
  'newest first, best first, only this opponent, no untouched players');

const lb = build([{ week: 1, rows: [row('x', 'DL', 'LAR', { gp: 1, v: 8 }), row('y', 'LB', 'LAR', { gp: 1, v: 6 }),
  row('z', 'LB', 'LAR', { gp: 1, v: 0 })] }], 'LAR', 'LB', x => x.v);
assert.deepEqual(lb[0].players.map(p => p.id), ['y'], 'a DL also listed at LB counts once, at DL');
console.log('opponent-log: ok');
