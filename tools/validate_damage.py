"""pokesim 데미지 공식을 @smogon/calc 와 비교 검증.
사용: python tools/validate_damage.py <calc_node_modules_dir> [N]
"""
import json, os, random, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from pokesim.battle import Battle, Mon
from pokesim.dex import get_dex
from pokesim.pool import RosterPool
from pokesim.players import RandomPlayer
from pokesim.rules import CHAMPIONS_MD

def sp_to_ev(sp):
    return 0 if sp == 0 else min(252, 4 + 8 * (sp - 1))

def main(nm, n=500):
    dex = get_dex()
    rng = random.Random(0)
    pool = RosterPool(os.path.join(os.path.dirname(__file__), '..', 'sets', 'roster_mc_top30.json'))
    species = list(pool.data)
    b = Battle([], [], RandomPlayer(), RandomPlayer(), validate=False)
    cases, ours = [], []
    neutral_items = ['choiceband', 'choicespecs', 'lifeorb', 'expertbelt', 'assaultvest', None, None]
    while len(cases) < n:
        a = pool.sample_set(rng.choice(species), rng)
        d = pool.sample_set(rng.choice(species), rng)
        a.item = rng.choice(neutral_items); d.item = rng.choice(['assaultvest', None, None])
        mid = rng.choice(a.moves)
        if dex.moves[mid]['category'] == 'Status':
            continue
        ma, md = Mon(a, CHAMPIONS_MD), Mon(d, CHAMPIONS_MD)
        b.weather = rng.choice([None, None, 'sun', 'rain'])
        lo, hi = b.damage_range(ma, md, mid)
        ours.append((lo, hi, ma.stats, md.stats))
        def js(p):
            return {'species': dex.species[p.species]['name'], 'nature': p.nature.capitalize(),
                    'evs': {k: sp_to_ev(v) for k, v in p.points.items()},
                    'ability': dex.ko['abilities'] and p.ability, 'item': p.item}
        ab = lambda p: next(x for x in dex.species[p.species]['abilities'].values() if x.lower().replace(' ', '') == p.ability)
        ja, jd = js(a), js(d)
        ja['ability'], jd['ability'] = ab(a), ab(d)
        for j in (ja, jd):   # @smogon/calc 은 킬가르도를 폼 이름으로만 앎 (엔진은 방어폼 수치로 계산)
            if j['species'] == 'Aegislash':
                j['species'] = 'Aegislash-Shield'
        ja['item'] = dex.ko and a.item and _item_name(a.item)
        jd['item'] = d.item and _item_name(d.item)
        cases.append({'atk': ja, 'def': jd, 'move': dex.moves[mid]['name'],
                      'weather': {'sun': 'Sun', 'rain': 'Rain', None: None}[b.weather], '_mid': mid,
                      '_names': (a.species, d.species)})
    env = dict(os.environ, NODE_PATH=nm)
    res = json.loads(subprocess.run(['node', os.path.join(os.path.dirname(__file__), 'calc_bridge.js')],
                                    input=json.dumps(cases), capture_output=True, text=True, env=env).stdout or '[]')
    exact = close = 0
    bad = []
    for c, (lo, hi, sa, sd), r in zip(cases, ours, res):
        if (lo, hi) == (r['min'], r['max']):
            exact += 1
        elif abs(lo - r['min']) <= max(2, r['min'] * 0.02) and abs(hi - r['max']) <= max(2, r['max'] * 0.02):
            close += 1
        else:
            bad.append((c['_names'], c['_mid'], c['atk']['item'], c['weather'], (lo, hi), (r['min'], r['max'])))
    print(f'{len(cases)}건: 완전일치 {exact}, 오차 2% 이내 {close}, 불일치 {len(bad)}')
    for x in bad[:int(os.environ.get("SHOW", 15))]:
        print('  ', x)

_IT = {'choiceband': 'Choice Band', 'choicespecs': 'Choice Specs', 'lifeorb': 'Life Orb', 'expertbelt': 'Expert Belt',
       'assaultvest': 'Assault Vest'}
def _item_name(i):
    return _IT.get(i)

if __name__ == '__main__':
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 500)
