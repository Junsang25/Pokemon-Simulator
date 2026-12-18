"""입국 포켓몬 풀: 확률 분포로부터 개체/파티를 샘플링한다.
RuleSet 의 기능 토글에 맞지 않는 기술·특성·도구는 샘플링에서 자동 제외된다.

roster JSON 형식 (키 = 풀 항목 이름, 메가는 별도 항목으로 두고 species 에 원래 종, 도구에 메가스톤)
  {"salamencemega": {"species": "salamence", "weight": 0.27,
     "abilities": {"intimidate": 1.0}, "items": {"salamencite": 1.0},
     "moves": {"doubleedge": 0.83, ...},           # 채용률 (0~1)
     "spreads": [{"nature": "jolly", "points": {"atk": 32, "spe": 32, "hp": 2}, "p": 0.4}, ...]}}
"""
import json
from typing import Dict, List
from .dex import get_dex
from .rules import RuleSet, CHAMPIONS_MD
from .team import PokemonSet


def _pick(rng, dist: Dict[str, float], k=1, exclude=()):
    items = [(a, p) for a, p in dist.items() if p > 0 and a not in exclude]
    out = []
    for _ in range(min(k, len(items))):
        tot = sum(p for _, p in items)
        x = rng.random() * tot
        for j, (a, p) in enumerate(items):
            x -= p
            if x <= 0:
                out.append(a)
                items.pop(j)
                break
        else:
            out.append(items.pop()[0])
    return out


def _sid(s):
    return ''.join(c for c in s.lower() if c.isalnum())


class RosterPool:
    def __init__(self, path_or_dict, rules: RuleSet = CHAMPIONS_MD, mode: str = 'sample'):
        """mode: 'top1' = 포켓몬마다 가장 많이 쓰인 세트 하나로 고정 (특성·도구·배분 1위, 기술 상위 4개)
                'top3' = 특성·도구·배분은 상위 3개, 기술은 상위 6개 안에서 확률 샘플링
                'sample' = 풀 전체 확률 분포에서 샘플링"""
        from .battle import move_supported, ability_allowed, item_allowed
        d = json.load(open(path_or_dict, encoding='utf-8')) if isinstance(path_or_dict, str) else path_or_dict
        self.rules = rules
        self.raw = {k: v for k, v in d.items() if not k.startswith('_')}
        self.data = {}
        self.dropped = {}
        self.substituted = {}
        for key, e in self.raw.items():
            e = dict(e)
            e.setdefault('species', key)
            e['moves'] = {m: p for m, p in e['moves'].items() if move_supported(m, rules)}
            e['abilities'] = {a: p for a, p in e['abilities'].items() if ability_allowed(a, rules)}
            items = {i: p for i, p in e['items'].items() if item_allowed(i, rules)}
            mega_only = e.get('mega_only')
            if mega_only and not items:
                self.dropped[key] = '메가스톤 사용 불가'
                continue
            e['items'] = items
            if e['moves'] and not e['abilities']:
                # 통계상 특성이 모두 꺼진 기능에 묶여 있으면 (예: 그래스메이커) 도감의 다른 특성으로 대체
                from .dex import get_dex
                sp = get_dex().species.get(e['species'], {})
                alt = [_sid(a) for a in sp.get('abilities', {}).values() if ability_allowed(_sid(a), rules)]
                if alt:
                    e['abilities'] = {alt[0]: 1.0}
                    self.substituted[key] = alt[0]
            if not e['moves'] or not e['abilities']:
                self.dropped[key] = '사용 가능한 기술/특성 없음'
                continue
            self.data[key] = e
        self.mode = mode
        if mode.startswith('top'):
            k = int(mode[3:])
            for e in self.data.values():
                top = lambda d, n: dict(sorted(d.items(), key=lambda kv: -kv[1])[:n])
                e['abilities'] = top(e['abilities'], k)
                if k == 1 and e['items']:
                    # 1순위 도구가 이미 파티에 있으면(도구 중복 금지) 다음 순위 도구를 순서대로 사용
                    e['item_order'] = [i for i, _ in sorted(e['items'].items(), key=lambda kv: -kv[1])]
                e['items'] = top(e['items'], k) if e['items'] else {}
                e['moves'] = top(e['moves'], 4 if k == 1 else min(len(e['moves']), 4 + k))
                e['spreads'] = sorted(e['spreads'], key=lambda x: -x['p'])[:k]
        self.species_weight = {k: v.get('weight', 1.0) for k, v in self.data.items()}

    def sample_set(self, key, rng, banned_items=()) -> PokemonSet:
        e = self.data[key]
        ability = _pick(rng, e['abilities'])[0]
        if e.get('item_order'):
            items = [i for i in e['item_order'] if i not in banned_items][:1]
        else:
            items = _pick(rng, e['items'], exclude=banned_items)
        moves = _pick(rng, e['moves'], k=4)
        sp = _pick(rng, {str(i): s['p'] for i, s in enumerate(e['spreads'])})[0]
        spread = e['spreads'][int(sp)]
        return PokemonSet(species=e['species'], moves=moves, item=items[0] if items else None, ability=ability,
                          nature=spread['nature'], points=dict(spread['points']))

    def sample_team(self, rng, size=6) -> List[PokemonSet]:
        dex = get_dex()
        team, used_items, used_nums = [], set(), set()
        weights = dict(self.species_weight)
        while len(team) < size and weights:
            key = _pick(rng, weights)[0]
            del weights[key]
            num = dex.species[self.data[key]['species']]['num']
            if num in used_nums:
                continue
            e = self.data[key]
            if e.get('mega_only') and all(i in used_items for i in e['items']):
                continue
            p = self.sample_set(key, rng, banned_items=used_items)
            if p.item:
                used_items.add(p.item)
            used_nums.add(num)
            team.append(p)
        return team
