"""입국 풀: sets/roster_mc_top30.json 을 읽어 파티와 "상대 세트 추정"에 쓸 세트 후보를 만든다.

단계별로 바뀌는 것은 후보의 수뿐이다. 도구·성격·능력포인트는 1단계부터 항상 들어 있다.
  1단계: 풀 항목(원본/메가)마다 대표 세트 1개
  2단계: 항목마다 많이 쓰는 도구·배분을 조합한 상위 세트 4개
  3단계: 2단계 + 빌더가 기술과 도구를 직접 바꿔 볼 수 있음
"""
import os

from .config import ROOT
from .simlib import CHAMPIONS_MD, PokemonSet, get_dex
from pokesim.pool import RosterPool

ROSTER = os.path.join(ROOT, 'sets', 'roster_mc_top30.json')
CHOICE = ('choicescarf', 'choiceband', 'choicespecs')
NO_STATUS = CHOICE + ('assaultvest',)


def _top(d, n=None):
    return sorted(d.items(), key=lambda x: -x[1])[:n]


class SetPool:
    def __init__(self, stage=1, features='default', roster=ROSTER):
        self.stage = stage
        self.rules = CHAMPIONS_MD.with_features(features)
        pool = RosterPool(roster, self.rules, mode='sample')
        self.dropped = dict(pool.dropped)
        dex = get_dex()
        self.data = {}
        for key, e in pool.data.items():
            items = _top(e['items'])
            spreads = sorted(e['spreads'], key=lambda s: -s['p'])
            combos = [(ip * sp['p'], it, sp) for it, ip in (items or [(None, 1.0)])[:3] for sp in spreads[:2]]
            combos.sort(key=lambda c: -c[0])
            sets = []
            for p, item, sp in combos[:1 if stage == 1 else 4]:
                moves = self.legal_moves(e['moves'], item)
                if moves:
                    sets.append({'p': p, 'item': item, 'ability': _top(e['abilities'])[0][0], 'nature': sp['nature'],
                                 'points': dict(sp['points']), 'moves': moves[:4]})
            if not sets:
                self.dropped[key] = '쓸 수 있는 세트 없음'
                continue
            tot = sum(s['p'] for s in sets)
            for s in sets:
                s['p'] /= tot
            self.data[key] = {'species': e['species'], 'usage': e.get('weight', 1.0), 'sets': sets,
                              'items': [i for i, _ in items], 'moves': dict(e['moves'])}
        self.keys = list(self.data)
        self.num = {k: dex.species[self.data[k]['species']]['num'] for k in self.keys}
        self.by_species = {}
        for k in self.keys:
            self.by_species.setdefault(self.data[k]['species'], []).append(k)
        self._belief = {}

    @staticmethod
    def legal_moves(weights, item):
        """많이 쓰는 순서. 구애 도구·돌격조끼에는 변화기를 넣지 않는다."""
        dex = get_dex()
        return [m for m, _ in _top(weights) if not (
            item in NO_STATUS and dex.moves[m]['category'] == 'Status' and m not in ('trick', 'healingwish'))]

    # ---- 유전자(파티 한 칸의 설계도) <-> 실제 세트 ----
    def gene(self, key, rng=None):
        sets = self.data[key]['sets']
        k = 0 if rng is None or len(sets) == 1 else rng.choices(range(len(sets)), [s['p'] for s in sets])[0]
        return {'key': key, 'set': k, 'item': sets[k]['item'], 'moves': list(sets[k]['moves'])}

    def to_set(self, g):
        e = self.data[g['key']]
        s = e['sets'][g['set']]
        return PokemonSet(species=e['species'], moves=list(g['moves']), item=g['item'], ability=s['ability'],
                          nature=s['nature'], points=dict(s['points']))

    def to_team(self, genes):
        return [self.to_set(g) for g in genes]

    def repair(self, genes):
        """도구 중복 금지: 겹치면 그 포켓몬이 다음으로 많이 쓰는 도구로 바꾼다. 불가능하면 None."""
        if len({self.num[g['key']] for g in genes}) < len(genes):
            return None
        fixed = {g['item'] for g in genes if g['item'] and len(self.data[g['key']]['items']) == 1}   # 메가스톤 등 못 바꾸는 도구
        used, out = set(), []
        for g in genes:
            e = self.data[g['key']]
            g = dict(g, moves=list(g['moves']))
            if g['item'] in used or (g['item'] in fixed and len(e['items']) > 1):
                alt = [i for i in e['items'] if i not in used and i not in fixed]
                if not alt:
                    return None
                g['item'] = alt[0]
                ok = self.legal_moves(e['moves'], alt[0])
                g['moves'] = ([m for m in g['moves'] if m in ok] + [m for m in ok if m not in g['moves']])[:4]
            if g['item']:
                used.add(g['item'])
            out.append(g)
        return out

    def random_team(self, rng, size=6):
        """통계 사용률을 따르는 무작위 파티. 사용률을 조금 평평하게 해서 다양한 상황을 배우게 한다."""
        while True:
            keys = list(self.keys)
            w = [self.data[k]['usage'] ** 0.7 for k in keys]
            genes, nums = [], set()
            while len(genes) < size:
                j = rng.choices(range(len(keys)), w)[0]
                k = keys.pop(j)
                w.pop(j)
                if self.num[k] not in nums:
                    nums.add(self.num[k])
                    genes.append(self.gene(k, rng))
            t = self.repair(genes)
            if t:
                return t

    # ---- 상대 세트 추정의 출발점 ----
    def belief(self, species):
        """[(확률, 세트)]: 아직 아무것도 못 봤을 때, 통계만으로 세운 상대 세트 가설."""
        if species not in self._belief:
            keys = self.by_species.get(species)
            if not keys:
                raise KeyError(f'{species} 는 입국 풀에 없는 포켓몬이에요')
            out = []
            for key in keys:
                e = self.data[key]
                for k, s in enumerate(e['sets']):
                    alts = [i for i in e['items'] if i != s['item']][:2]
                    for item, w in [(s['item'], 1.0)] + list(zip(alts, (0.1, 0.05))):
                        ok = self.legal_moves(e['moves'], item)
                        mv = ([m for m in s['moves'] if m in ok] + [m for m in ok if m not in s['moves']])[:4]
                        out.append((e['usage'] * s['p'] * w,
                                    self.to_set({'key': key, 'set': k, 'item': item, 'moves': mv})))
            self._belief[species] = out
        return self._belief[species]


if __name__ == '__main__':
    import sys
    sp = SetPool(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    d = get_dex()
    for key, e in sp.data.items():
        for s in e['sets']:
            print(f"{d.name_species(key if key in d.species else e['species'])} @{d.name_item(s['item']) if s['item'] else '-'} "
                  f"({d.name_ability(s['ability'])}, {s['nature']}, {s['points']}) : {', '.join(d.name_move(m) for m in s['moves'])}")
    print('제외:', sp.dropped)
