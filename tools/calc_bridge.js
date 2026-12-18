// @smogon/calc 로 데미지 범위 계산 (검증용). stdin: JSON 배열, stdout: JSON 배열
const {calculate, Generations, Pokemon, Move, Field} = require('@smogon/calc');
const gen = Generations.get(9);
const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const out = cases.map(c => {
  const mk = p => new Pokemon(gen, p.species, {level: 50, nature: p.nature, evs: p.evs, ivs: {hp:31,atk:31,def:31,spa:31,spd:31,spe:31},
                                               ability: p.ability, item: p.item || undefined, boosts: p.boosts || {}});
  const a = mk(c.atk), d = mk(c.def);
  const r = calculate(gen, a, d, new Move(gen, c.move), new Field({weather: c.weather}));
  const dm = Array.isArray(r.damage) ? r.damage : [r.damage];
  const flat = dm.flat(); return {min: flat.length ? Math.min(...flat) : 0, max: flat.length ? Math.max(...flat) : 0, astats: a.stats, dstats: d.stats};
});
process.stdout.write(JSON.stringify(out));
