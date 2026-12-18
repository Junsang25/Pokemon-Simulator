"""레귤레이션(규칙) 설정. 게임/시즌이 바뀌면 여기만 고치면 된다."""
from dataclasses import dataclass, field, replace
from .features import DEFAULT_FEATURES, ALL_FEATURES, MINIMAL_FEATURES, parse_features


@dataclass(frozen=True)
class RuleSet:
    name: str = 'Champions Reg M-D Singles'
    level: int = 50
    team_size: int = 6           # 등록 마리 수
    pick: int = 3                # 선출 마리 수
    stat_system: str = 'sp'      # 'sp' (챔피언스 능력포인트) | 'ev' (SV 노력치)
    sp_total: int = 66
    sp_max: int = 32
    ev_total: int = 510
    ev_max: int = 252
    mega_per_battle: int = 1
    tera: bool = False
    item_clause: bool = True     # 도구 중복 금지
    species_clause: bool = True  # 같은 종 중복 금지
    # 상태이상 수치 (챔피언스에서 변경됨: Showdown data/mods/champions/conditions.ts)
    para_full_chance: float = 0.125
    sleep_sample: tuple = (2, 3, 3)     # 잠듦 지속 턴을 이 중에서 균등 추출 (챔피언스: 1/3 확률로 2턴)
    freeze_thaw_chance: float = 0.25
    freeze_max_turns: int = 3
    confusion_self_hit: float = 1 / 3
    crit_chances: tuple = (1 / 24, 1 / 8, 1 / 2, 1.0)
    pp_cap: int = 20                    # 챔피언스: 기본 PP 최대 20
    # 20분 시간 제한 근사: 턴 상한 도달 시 처리
    turn_limit: int = 80
    timeout_result: str = 'draw'  # 'draw' | 'judge' (남은 마리 수 -> HP% 판정)
    # 사용을 허용할 기능 (pokesim/features.py). 엔진은 전부 구현, 여기 없는 기능의 기술·특성·도구는 사용 금지
    features: frozenset = DEFAULT_FEATURES

    def with_features(self, spec):
        """spec: 'all' | 'default+trickroom' | frozenset"""
        f = parse_features(spec) if isinstance(spec, str) else frozenset(spec)
        return replace(self, features=f)

    def allows(self, feature: str) -> bool:
        return feature in self.features

    @property
    def megas(self) -> int:
        return self.mega_per_battle if 'mega' in self.features else 0


CHAMPIONS_MD = RuleSet()
CHAMPIONS_MC = RuleSet(name='Champions Reg M-C Singles')

SV_RANKED = RuleSet(
    name='Scarlet/Violet Ranked Singles', stat_system='ev', mega_per_battle=0, tera=True,
    para_full_chance=0.25, sleep_sample=(1, 2, 3), freeze_thaw_chance=0.2, freeze_max_turns=99,
    pp_cap=99, timeout_result='judge')
