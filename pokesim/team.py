"""파티/개체 정의와 실능치 계산."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from .dex import get_dex, to_id
from .rules import RuleSet, CHAMPIONS_MD

STATS = ('hp', 'atk', 'def', 'spa', 'spd', 'spe')


@dataclass
class PokemonSet:
    species: str
    moves: List[str]
    item: Optional[str] = None
    ability: Optional[str] = None
    nature: str = 'hardy'
    points: Dict[str, int] = field(default_factory=dict)  # SP(챔피언스) 또는 EV(SV)

    def __post_init__(self):
        dex = get_dex()
        self.species = to_id(self.species)
        if self.species not in dex.species:
            raise ValueError(f'unknown species: {self.species}')
        self.moves = [to_id(m) for m in self.moves]
        for m in self.moves:
            if m not in dex.moves:
                raise ValueError(f'unknown move: {m}')
        self.item = to_id(self.item) if self.item else None
        if self.ability is None:
            self.ability = dex.species[self.species]['abilities']['0']
        self.ability = to_id(self.ability)
        self.nature = to_id(self.nature)

    @classmethod
    def from_dict(cls, d):
        return cls(**d)

    def validate(self, rules: RuleSet = CHAMPIONS_MD):
        tot = sum(self.points.values())
        if rules.stat_system == 'sp':
            assert tot <= rules.sp_total, f'{self.species}: SP 합 {tot} > {rules.sp_total}'
            assert all(v <= rules.sp_max for v in self.points.values()), f'{self.species}: SP 스탯당 최대 {rules.sp_max}'
        else:
            assert tot <= rules.ev_total and all(v <= rules.ev_max for v in self.points.values())
        assert 1 <= len(self.moves) <= 4, f'{self.species}: 기술 1~4개'
        legal = {to_id(a) for a in get_dex().species[self.species]['abilities'].values()}
        assert self.ability in legal, f'{self.species}: 특성 {self.ability} 불가'


def calc_stats(species_id: str, pset: PokemonSet, rules: RuleSet = CHAMPIONS_MD) -> Dict[str, int]:
    dex = get_dex()
    base = dex.species[species_id]['baseStats']
    nat = dex.natures.get(pset.nature, {})
    L, iv = rules.level, 31
    out = {}
    for s in STATS:
        p = pset.points.get(s, 0)
        if rules.stat_system == 'sp':
            ev_part = p          # Lv50 에서 1SP = 실능치 +1
            core = (2 * base[s] + iv) * L // 100
        else:
            ev_part = 0
            core = (2 * base[s] + iv + p // 4) * L // 100
        if s == 'hp':
            out[s] = 1 if base[s] == 1 else core + L + 10 + ev_part
        else:
            out[s] = int((core + 5 + ev_part) * nat.get(s, 1.0))
    return out


def validate_team(team: List[PokemonSet], rules: RuleSet = CHAMPIONS_MD):
    from .battle import move_supported, ability_allowed, item_allowed
    assert rules.pick <= len(team) <= rules.team_size
    for p in team:
        p.validate(rules)
        for m in p.moves:
            assert move_supported(m, rules), f'{p.species}: 기술 {m} 사용 불가 (미구현이거나 꺼진 기능)'
        assert ability_allowed(p.ability, rules), f'{p.species}: 특성 {p.ability} 의 기능이 꺼져 있음'
        assert item_allowed(p.item, rules), f'{p.species}: 도구 {p.item} 사용 불가 (꺼진 기능 또는 챔피언스 미등장)'
    if rules.species_clause:
        nums = [get_dex().species[p.species]['num'] for p in team]
        assert len(set(nums)) == len(nums), '같은 종 중복'
    if rules.item_clause:
        items = [p.item for p in team if p.item]
        assert len(set(items)) == len(items), '도구 중복'
