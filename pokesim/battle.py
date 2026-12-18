"""배틀 엔진: 3on6 싱글.

흐름
  1. 팀 프리뷰: 양쪽이 상대 6마리를 보고 3마리 선출(첫 번째가 선봉)
  2. 매 턴: 양쪽이 동시에 행동 선택 -> 교체 -> 메가진화 -> 기술(우선도, 스피드 순) -> 턴 종료 처리
  3. 기절 시 교체 선택, 한쪽 3마리가 모두 기절하면 종료

플레이어 인터페이스(players.py 참고)
  choose_team(battle, side) -> [idx, idx, idx]   (등록 6마리 중 인덱스, 첫 번째가 선봉)
  choose_action(battle, side) -> Action
  choose_switch(battle, side) -> 벤치 인덱스 (기절/유턴 교체)

엔진은 features.py 의 모든 기능을 구현한다. RuleSet.features 는 '어떤 기술·특성·도구를 파티에 허용할지'만 정한다.
"""
import random
from dataclasses import dataclass
from typing import List, Optional

from .dex import get_dex, to_id
from .features import move_features, ability_features, item_features
from .ko import josa
from .rules import RuleSet, CHAMPIONS_MD
from .team import PokemonSet, calc_stats, validate_team

BOOST_KO = {'atk': '공격', 'def': '방어', 'spa': '특수공격', 'spd': '특수방어', 'spe': '스피드',
            'accuracy': '명중률', 'evasion': '회피율'}
STATUS_KO = {'brn': '화상', 'par': '마비', 'psn': '독', 'tox': '맹독', 'slp': '잠듦', 'frz': '얼음'}
WEATHER_KO = {'sun': '햇살이 강해졌다', 'rain': '비가 내리기 시작했다', 'sand': '모래바람이 불기 시작했다',
              'snow': '눈이 내리기 시작했다'}
WEATHER_MOVES = {'sunnyday': 'sun', 'raindance': 'rain', 'sandstorm': 'sand', 'snowscape': 'snow',
                 'chillyreception': 'snow'}
WEATHER_ABILITIES = {'drought': 'sun', 'drizzle': 'rain', 'sandstream': 'sand', 'snowwarning': 'snow', 'megasol': 'sun'}
WEATHER_ROCKS = {'sun': 'heatrock', 'rain': 'damprock', 'sand': 'smoothrock', 'snow': 'icyrock'}
TERRAIN_KO = {'electric': '일렉트릭필드', 'grassy': '그래스필드', 'psychic': '사이코필드', 'misty': '미스트필드'}
TERRAIN_MOVES = {'electricterrain': 'electric', 'grassyterrain': 'grassy', 'psychicterrain': 'psychic',
                 'mistyterrain': 'misty'}
TERRAIN_ABILITIES = {'electricsurge': 'electric', 'grassysurge': 'grassy', 'psychicsurge': 'psychic',
                     'mistysurge': 'misty', 'hadronengine': 'electric'}
TERRAIN_TYPE = {'electric': 'Electric', 'grassy': 'Grass', 'psychic': 'Psychic', 'misty': 'Fairy'}
PROTECT_MOVES = {'protect', 'detect', 'kingsshield', 'spikyshield', 'banefulbunker', 'silktrap', 'burningbulwark'}
CHOICE_ITEMS = {'choiceband', 'choicespecs', 'choicescarf'}
BREAK_SCREENS = {'brickbreak', 'psychicfangs', 'ragingbull'}
WEIGHT_MOVES = {'grassknot', 'lowkick'}
CHARGE_MOVES = {'solarbeam', 'solarblade', 'meteorbeam', 'electroshot'}
SEMI_INVULN = {'phantomforce': 'phantom', 'shadowforce': 'phantom', 'fly': 'air', 'bounce': 'air',
               'dig': 'underground', 'dive': 'underwater'}
OHKO_MOVES = {'guillotine', 'fissure', 'sheercold', 'horndrill'}
TRAP_MOVES = {'infestation', 'whirlpool', 'firespin', 'sandtomb', 'bind', 'wrap', 'magmastorm', 'thundercage'}
TYPE_BOOST_ITEMS = {'spelltag': 'Ghost', 'miracleseed': 'Grass', 'blackglasses': 'Dark', 'mysticwater': 'Water',
                    'dragonfang': 'Dragon', 'metalcoat': 'Steel', 'fairyfeather': 'Fairy', 'charcoal': 'Fire',
                    'nevermeltice': 'Ice', 'magnet': 'Electric', 'blackbelt': 'Fighting', 'twistedspoon': 'Psychic',
                    'silkscarf': 'Normal', 'softsand': 'Ground', 'sharpbeak': 'Flying', 'silverpowder': 'Bug',
                    'hardstone': 'Rock', 'poisonbarb': 'Poison'}
CURE_BERRIES = {'chestoberry': {'slp'}, 'cheriberry': {'par'}, 'rawstberry': {'brn'}, 'aspearberry': {'frz'},
                'pechaberry': {'psn', 'tox'}, 'lumberry': {'slp', 'par', 'brn', 'frz', 'psn', 'tox'}}
SEEDS = {'electricseed': ('electric', 'def'), 'grassyseed': ('grassy', 'def'), 'psychicseed': ('psychic', 'spd'),
         'mistyseed': ('misty', 'spd')}
TYPE_SKINS = {'pixilate': 'Fairy', 'aerilate': 'Flying', 'refrigerate': 'Ice', 'galvanize': 'Electric', 'dragonize': 'Dragon'}
MOLD = ('moldbreaker', 'teravolt', 'turboblaze')
INTIMIDATE_IMMUNE = {'clearbody', 'innerfocus', 'oblivious', 'owntempo', 'scrappy', 'hypercutter', 'whitesmoke',
                     'fullmetalbody', 'guarddog'}

# 콜백이 있어도 엔진이 직접 구현한 기술
SPECIAL_MOVES = {
    'knockoff', 'suckerpunch', 'fakeout', 'firstimpression', 'taunt', 'roost', 'stealthrock', 'spikes',
    'sunnyday', 'raindance', 'sandstorm', 'snowscape', 'chillyreception', 'uturn', 'voltswitch', 'flipturn',
    'partingshot',
    'substitute', 'trickroom', 'tailwind', 'electricterrain', 'grassyterrain', 'psychicterrain', 'mistyterrain',
    'encore', 'trick', 'switcheroo', 'reflect', 'lightscreen', 'auroraveil', 'yawn', 'leechseed', 'toxicspikes',
    'rapidspin', 'mortalspin', 'defog', 'courtchange', 'rest', 'wish', 'healingwish', 'destinybond', 'curse', 'haze', 'painsplit',
    'solarbeam', 'solarblade', 'meteorbeam', 'electroshot', 'synthesis', 'moonlight', 'morningsun', 'shoreup',
    'highjumpkick', 'jumpkick', 'tripleaxel', 'scaleshot', 'steelbeam', 'sparklingaria', 'ceaselessedge',
    'stoneaxe', 'grassyglide', 'expandingforce', 'terrainpulse', 'risingvoltage', 'icespinner',
    'weatherball', 'poltergeist', 'lastrespects', 'grassknot', 'lowkick', 'heavyslam', 'heatcrash', 'hex',
    'storedpower', 'powertrip', 'temperflare', 'acrobatics', 'facade', 'venoshock', 'boltbeak', 'fishiousrend',
    'freezedry', 'glaiverush', 'throatchop', 'doubleshock', 'brickbreak', 'psychicfangs', 'ragingbull',
    'gyroball', 'electroball', 'payback', 'bodypress', 'foulplay', 'psyshock',
    'dragontail', 'circlethrow', 'roar', 'whirlwind',
    'outrage', 'thrash', 'petaldance', 'ragingfury',
    'hyperbeam', 'gigaimpact', 'blastburn', 'hydrocannon', 'frenzyplant', 'rockwrecker', 'roaroftime',
    'prismaticlaser', 'eternabeam', 'meteorassault',
    'confuseray', 'swagger', 'flatter', 'supersonic', 'sweetkiss', 'teeterdance',
    'protect', 'detect', 'kingsshield', 'spikyshield', 'banefulbunker', 'silktrap', 'burningbulwark',
    'superfang', 'ruination', 'endeavor', 'nightshade', 'seismictoss',
    'hurricane', 'blizzard', 'thunder', 'direclaw', 'watershuriken', 'avalanche', 'psychicnoise', 'endure',
    'stickyweb', 'counter', 'mirrorcoat', 'metalburst', 'smackdown', 'alluringvoice', 'tidyup', 'populationbomb',
    'bugbite', 'pluck', 'ragefist', 'phantomforce', 'shadowforce', 'fly', 'bounce', 'dig', 'dive',
    'guillotine', 'fissure', 'sheercold', 'horndrill', 'finalgambit', 'followme', 'disable',
    'infestation', 'whirlpool', 'firespin', 'sandtomb', 'bind', 'wrap', 'magmastorm', 'thundercage',
    'batonpass', 'perishsong', 'transform', 'revivalblessing', 'mistyexplosion',
}
_CALLBACK_KEYS = {'condition', 'pseudoWeather', 'terrain', 'slotCondition', 'forceSwitch', 'ohko',
                  'callsMove', 'stealsBoosts', 'selfBoost', 'chloroblastRecoil', 'mindBlownRecoil',
                  'hasCrashDamage', 'beforeTurnCallback', 'beforeMoveCallback', 'priorityChargeCallback',
                  'basePowerCallback', 'damageCallback', 'multiaccuracy', 'sleepUsable', 'isZ', 'isMax'}


def _move_implemented(mid: str) -> bool:
    m = get_dex().moves[mid]
    if mid in SPECIAL_MOVES:
        return True
    if m.get('isZ') or m.get('isMax') or m.get('isNonstandard') in ('CAP', 'LGPE', 'Custom', 'Gigantamax'):
        return False
    for k in m:
        if k in _CALLBACK_KEYS or k.startswith('on'):
            return False
    if m.get('volatileStatus') and m['volatileStatus'] != 'confusion':
        return False
    if set(m.get('self', {})) - {'boosts'}:
        return False
    if m.get('sideCondition') or m.get('weather'):
        return False
    for sec in m.get('secondaries') or ([m['secondary']] if m.get('secondary') else []):
        if sec and (set(sec) - {'chance', 'status', 'boosts', 'volatileStatus', 'self'}):
            return False
        if sec and sec.get('volatileStatus') not in (None, 'flinch', 'confusion'):
            return False
    return True


def move_supported(mid: str, rules: RuleSet = None) -> bool:
    """엔진이 처리할 수 있고, rules 가 주어지면 해당 기능이 켜져 있는 기술인지."""
    dex = get_dex()
    if mid not in dex.moves or not _move_implemented(mid):
        return False
    if rules is not None:
        if rules.stat_system == 'sp' and mid in dex.champions_unavailable_moves:
            return False
        if not move_features(mid, dex.moves[mid]) <= set(rules.features):
            return False
    return True


def ability_allowed(aid: str, rules: RuleSet) -> bool:
    return ability_features(aid) <= set(rules.features)


_STONES = None


def _megas_by_stone():
    global _STONES
    if _STONES is None:
        _STONES = {}
        for e in get_dex().species.values():
            if e.get('requiredItem') and e.get('forme', '').startswith('Mega'):
                _STONES.setdefault(to_id(e['requiredItem']), []).append(e)
    return _STONES


def item_allowed(iid: Optional[str], rules: RuleSet) -> bool:
    if not iid:
        return True
    dex = get_dex()
    if rules.stat_system == 'sp' and iid in dex.champions_unavailable_items:
        return False
    if not item_features(iid) <= set(rules.features):
        return False
    for e in _megas_by_stone().get(iid, ()):
        if True:
            if 'mega' not in rules.features:
                return False
            if not ability_allowed(to_id(e['abilities']['0']), rules):
                return False
    return True


@dataclass(frozen=True)
class Action:
    kind: str          # 'move' | 'switch'
    index: int         # 기술 슬롯(0~3, -1=발버둥, -2=반동으로 쉼) 또는 선출 내 인덱스
    mega: bool = False

    def __str__(self):
        return f'{self.kind}:{self.index}' + ('+mega' if self.mega else '')


def _modify(v, m):
    """Showdown pokeRound: v * m/4096, 0.5 내림."""
    return (v * m + 2047) // 4096


def _chain(a, b):
    return (a * b + 2048) >> 12


class Mon:
    """배틀 중 포켓몬 상태."""

    def __init__(self, pset: PokemonSet, rules: RuleSet):
        dex = get_dex()
        self.set = pset
        self.rules = rules
        self._apply_species(pset.species)
        self.ability = pset.ability
        self.item = pset.item
        self.hp = self.maxhp
        self.status = None
        self.status_turns = 0       # 잠듦 남은 턴 / 맹독 카운터 / 얼음 경과 턴
        self.moves = [[m, min(dex.moves[m]['pp'], rules.pp_cap) * 8 // 5] for m in pset.moves]
        self.mega = False
        self.revealed_moves = set()
        self.revealed_item = False
        self.revealed_ability = False
        self.seen = False
        self.just_entered = False
        self.transformed = False
        self.reset_volatiles()

    def _apply_species(self, sid):
        dex = get_dex()
        self.species = sid
        self.data = dex.species[sid]
        self.types = list(self.data['types'])
        st = calc_stats(sid, self.set, self.rules)
        if not hasattr(self, 'maxhp'):
            self.maxhp = st['hp']
        self.stats = st
        self.name = dex.name_species(sid)

    def reset_volatiles(self):
        self.boosts = dict.fromkeys(BOOST_KO, 0)
        self.volatiles = {}
        self.choice_lock = None
        self.active_turns = 0
        self.protect_count = 0
        self.last_move = None
        self.times_hit = 0
        self.last_hit = None        # {'dmg', 'cat', 'turn'} 이번 턴 상대 기술로 받은 데미지
        self.boosted_turn = -1
        if getattr(self, 'transformed', False):
            self._untransform()
        self.types = list(self.data['types'])

    def _untransform(self):
        self.transformed = False
        self.ability = self.set.ability
        self.moves = self._orig_moves
        self.stats = calc_stats(self.species, self.set, self.rules)

    @property
    def fainted(self):
        return self.hp <= 0

    @property
    def hp_pct(self):
        return 100.0 * self.hp / self.maxhp

    def has_item(self, iid):
        return self.item == iid

    def slot_of(self, mid):
        for k, (m, _) in enumerate(self.moves):
            if m == mid:
                return k
        return None

    def mega_target(self, item=None):
        item = self.item if item is None else item
        if not item:
            return None
        for f in self.data.get('otherFormes', []):
            e = get_dex().species.get(to_id(f))
            if e and e.get('forme', '').startswith('Mega') and to_id(e.get('requiredItem', '')) == item:
                return to_id(f)
        return None

    def can_mega(self):
        return None if self.mega else self.mega_target()

    def item_locked(self):
        """빼앗기/교환 불가 (메가스톤을 해당 종이 지닌 경우, 메가진화 후)."""
        return self.mega or self.mega_target() is not None

    def grounded(self):
        if 'smackdown' in self.volatiles or self.has_item('ironball'):
            return True
        return 'Flying' not in self.types and self.ability != 'levitate' and not self.has_item('airballoon')

    def effective_types(self):
        return self.types


class Side:
    def __init__(self, name: str, player, team: List[PokemonSet]):
        self.name = name
        self.player = player
        self.team = team
        self.mons: List[Mon] = []
        self.active: Optional[Mon] = None
        self.conditions = {}
        self.mega_used = 0
        self.picks: List[int] = []
        self.fainted_count = 0

    def bench(self):
        return [i for i, m in enumerate(self.mons) if not m.fainted and m is not self.active]

    def alive(self):
        return [m for m in self.mons if not m.fainted]


class Battle:
    def __init__(self, team1, team2, player1, player2, rules: RuleSet = CHAMPIONS_MD,
                 seed=None, verbose=False, names=('플레이어1', '플레이어2'), validate=True):
        self.rules = rules
        self.rng = random.Random(seed)
        self.dex = get_dex()
        if validate:
            validate_team(team1, rules)
            validate_team(team2, rules)
        self.sides = [Side(names[0], player1, team1), Side(names[1], player2, team2)]
        self.verbose = verbose
        self.log: List[str] = []
        self.events: List[tuple] = []   # 학습용 구조화 기록 (turn, side, action)
        self.turn = 0
        self.weather = None
        self.weather_turns = 0
        self.terrain = None
        self.terrain_turns = 0
        self.trickroom = 0
        self.winner: Optional[int] = None   # 0, 1, None(무승부)
        self.ended = False
        self._queued = {}
        self._acted = set()
        self._last_failed = {0: False, 1: False}
        self._piercing = False

    # ------------------------------------------------------------------ 로그
    def say(self, msg):
        self.log.append(msg)
        if self.verbose:
            print(msg)

    def foe(self, side_idx):
        return self.sides[1 - side_idx]

    def side_of(self, mon):
        return 0 if mon in self.sides[0].mons else 1

    # ------------------------------------------------------------------ 진행
    def run(self):
        self.team_preview()
        while not self.ended:
            self.play_turn()
        return self.winner

    def team_preview(self):
        self.say(f'배틀 시작! {self.sides[0].name} vs {self.sides[1].name}  [{self.rules.name}]')
        for i, side in enumerate(self.sides):
            picks = list(side.player.choose_team(self, i))
            assert len(picks) == self.rules.pick and len(set(picks)) == len(picks)
            side.picks = picks
            side.mons = [Mon(side.team[p], self.rules) for p in picks]
            self.events.append((0, i, ('team', tuple(picks))))
        for i, side in enumerate(self.sides):
            self.say(f'{side.name}의 선출: ' + ', '.join(m.name for m in side.mons))
        for i in self._speed_order([0, 1]):
            self._switch_in(i, 0, entry=True)
        for i in self._speed_order([0, 1]):
            self._on_switch_in(i)

    def forced(self, side_idx) -> bool:
        """이번 턴 행동이 강제되는지 (역린 진행 중, 모으기, 반동)."""
        v = self.sides[side_idx].active.volatiles
        return 'lockedmove' in v or 'charging' in v or 'mustrecharge' in v

    def legal_actions(self, side_idx) -> List[Action]:
        side = self.sides[side_idx]
        mon = side.active
        v = mon.volatiles
        if 'mustrecharge' in v:
            return [Action('move', -2)]
        for key in ('lockedmove', 'charging'):
            if key in v:
                return [Action('move', v[key]['slot'])]
        moves = []
        for k, (mid, pp) in enumerate(mon.moves):
            if pp <= 0:
                continue
            if mon.choice_lock is not None and mon.choice_lock != mid:
                continue
            if 'encore' in v and v['encore']['move'] != mid:
                continue
            md = self.dex.moves[mid]
            if md['category'] == 'Status' and ('taunt' in v or mon.has_item('assaultvest')):
                continue
            if 'throatchop' in v and md.get('flags', {}).get('sound'):
                continue
            if v.get('disable', {}).get('move') == mid:
                continue
            if 'healblock' in v and (md.get('heal') or md.get('flags', {}).get('heal')):
                continue
            moves.append(k)
        if not moves:
            moves = [-1]
        can_mega = mon.can_mega() and side.mega_used < self.rules.megas
        acts = []
        for k in moves:
            acts.append(Action('move', k))
            if can_mega:
                acts.append(Action('move', k, True))
        if not self.trapped(side_idx):
            for b in side.bench():
                acts.append(Action('switch', b))
        return acts

    def trapped(self, side_idx) -> bool:
        mon = self.sides[side_idx].active
        if 'Ghost' in mon.types or mon.has_item('shedshell'):
            return False
        if 'partiallytrapped' in mon.volatiles:
            return True
        foe = self.foe(side_idx).active
        if foe and not foe.fainted:
            if foe.ability == 'shadowtag' and mon.ability != 'shadowtag':
                return True
            if foe.ability == 'arenatrap' and mon.grounded():
                return True
            if foe.ability == 'magnetpull' and 'Steel' in mon.types:
                return True
        return False

    def play_turn(self):
        self.turn += 1
        self.say(f'\n=== 턴 {self.turn} ===')
        acts = {}
        for i in (0, 1):
            legal = self.legal_actions(i)
            a = legal[0] if self.forced(i) else self.sides[i].player.choose_action(self, i)
            if a not in legal:
                raise ValueError(f'{self.sides[i].name}: 불법 행동 {a} (가능: {legal})')
            acts[i] = a
            self.events.append((self.turn, i, ('act', a.kind, a.index, a.mega)))
        self._queued = acts
        self._acted = set()
        for s in self.sides:
            s.active.volatiles.pop('flinch', None)

        # 1) 교체
        for i in self._speed_order([i for i in (0, 1) if acts[i].kind == 'switch']):
            self._switch_out_in(i, acts[i].index)
            self._acted.add(i)
        # 2) 메가진화
        for i in self._speed_order([i for i in (0, 1) if acts[i].kind == 'move' and acts[i].mega]):
            self._mega_evolve(i)
        # 3) 기술
        movers = [i for i in (0, 1) if acts[i].kind == 'move']
        for i in self._move_order(movers, acts):
            if self.ended:
                break
            if self.sides[i].active.fainted:
                continue
            self._use_move(i, acts[i].index)
            self._check_end()
        # 4) 턴 종료
        if not self.ended:
            self._end_of_turn()
        self._check_end()
        if not self.ended:
            self._replace_fainted()
        if not self.ended and self.turn >= self.rules.turn_limit:
            self._timeout()

    # ------------------------------------------------------------------ 순서
    def _speed(self, mon: Mon):
        s = mon.stats['spe'] * self._stage_mult(mon.boosts['spe'])
        if mon.has_item('choicescarf'):
            s *= 1.5
        if mon.has_item('ironball'):
            s *= 0.5
        if 'unburden' in mon.volatiles and not mon.item:
            s *= 2
        if mon.status == 'par':
            s *= 0.5
        w = self.weather
        if w == 'rain' and mon.ability == 'swiftswim' or w == 'sun' and mon.ability == 'chlorophyll' \
                or w == 'sand' and mon.ability == 'sandrush' or w == 'snow' and mon.ability == 'slushrush':
            s *= 2
        if self.terrain == 'electric' and mon.ability == 'surgesurfer':
            s *= 2
        if self.sides[self.side_of(mon)].conditions.get('tailwind'):
            s *= 2
        return int(s)

    def _move_priority(self, i, act):
        if act.index < 0:
            return 0
        mon = self.sides[i].active
        mid = mon.moves[act.index][0]
        if 'encore' in mon.volatiles:
            mid = mon.volatiles['encore']['move']
        md = self.dex.moves[mid]
        p = md['priority']
        if mid == 'grassyglide' and self.terrain == 'grassy' and mon.grounded():
            p += 1
        if mon.ability == 'prankster' and md['category'] == 'Status':
            p += 1
        if mon.ability == 'galewings' and md['type'] == 'Flying' and mon.hp == mon.maxhp:
            p += 1
        return p

    def _speed_key(self, i):
        s = self._speed(self.sides[i].active) if self.sides[i].active else 0
        return s if self.trickroom else -s

    def _move_order(self, movers, acts):
        qc = {}
        for i in movers:
            m = self.sides[i].active
            qc[i] = 1 if (m.has_item('quickclaw') and self.rng.random() < 0.2) else 0
            if qc[i]:
                self.say(f'{josa(m.name, "은/는")} 선제공격손톱으로 행동이 빨라졌다!')
        return sorted(movers, key=lambda i: (-self._move_priority(i, acts[i]), -qc[i], self._speed_key(i),
                                             self.rng.random()))

    def _speed_order(self, idxs):
        return sorted(idxs, key=lambda i: (self._speed_key(i), self.rng.random()))

    @staticmethod
    def _stage_mult(n):
        return (2 + n) / 2 if n >= 0 else 2 / (2 - n)

    # ------------------------------------------------------------------ 교체
    def _switch_in(self, i, idx, entry=False, dragged=False):
        side = self.sides[i]
        side.active = side.mons[idx]
        side.active.reset_volatiles()
        side.active.seen = True
        side.active.just_entered = True
        if dragged:
            self.say(f'{josa(side.active.name, "이/가")} 끌려나왔다!')
        else:
            self.say(f'{josa(side.name, "은/는")} {josa(side.active.name, "을/를")} 내보냈다!')
        if side.conditions.pop('healingwish', None):
            m = side.active
            if m.hp < m.maxhp or m.status:
                m.hp, m.status = m.maxhp, None
                self.say(f'치유소원이 {josa(m.name, "을/를")} 회복시켰다!')
        if not entry:
            self._entry_hazards(i)

    def _switch_out(self, i):
        out = self.sides[i].active
        if out and not out.fainted:
            if out.ability == 'regenerator':
                out.hp = min(out.maxhp, out.hp + out.maxhp // 3)
            if out.ability == 'naturalcure':
                out.status = None
            if out.status == 'tox':
                out.status_turns = 0

    def _switch_out_in(self, i, idx):
        side = self.sides[i]
        out = side.active
        if out and not out.fainted:
            self.say(f'{josa(side.name, "은/는")} {josa(out.name, "을/를")} 불러들였다.')
        self._switch_out(i)
        self._switch_in(i, idx)
        if not side.active.fainted:
            self._on_switch_in(i)

    def _drag(self, j):
        """강제 교체: 상대 벤치에서 무작위."""
        side = self.sides[j]
        bench = side.bench()
        if not bench:
            return False
        self._switch_out(j)
        self._switch_in(j, self.rng.choice(bench), dragged=True)
        if not side.active.fainted:
            self._on_switch_in(j)
        return True

    def _entry_hazards(self, i):
        side = self.sides[i]
        mon = side.active
        if mon.has_item('heavydutyboots'):
            return
        if 'stealthrock' in side.conditions:
            eff = self.dex.effectiveness('Rock', mon.types)
            self._damage(mon, max(1, int(mon.maxhp * eff / 8)), f'뾰족한 바위가 {josa(mon.name, "을/를")} 찔렀다')
        if mon.fainted:
            return
        if side.conditions.get('spikes') and mon.grounded():
            frac = {1: 8, 2: 6, 3: 4}[side.conditions['spikes']]
            self._damage(mon, max(1, mon.maxhp // frac), f'압정이 {josa(mon.name, "을/를")} 찔렀다')
        if mon.fainted:
            return
        if side.conditions.get('stickyweb') and mon.grounded():
            self.say(f'{josa(mon.name, "은/는")} 끈적끈적네트에 걸렸다!')
            self._boost(mon, {'spe': -1}, source_foe=True)
        n = side.conditions.get('toxicspikes')
        if n and mon.grounded():
            if 'Poison' in mon.types:
                del side.conditions['toxicspikes']
                self.say(f'{josa(mon.name, "이/가")} 독압정을 흡수했다!')
            elif 'Steel' not in mon.types:
                self._try_status(mon, 'tox' if n >= 2 else 'psn', None)

    def _on_switch_in(self, i):
        mon = self.sides[i].active
        mon.just_entered = False
        foe = self.foe(i).active
        if mon.ability == 'intimidate' and foe and not foe.fainted:
            self._reveal_ability(mon)
            self.say(f'{mon.name}의 위협!')
            if 'substitute' in foe.volatiles:
                pass
            elif foe.ability in INTIMIDATE_IMMUNE:
                self.say(f'{foe.name}의 공격은 떨어지지 않았다!')
            else:
                self._boost(foe, {'atk': -1}, source_foe=True)
        if mon.ability in WEATHER_ABILITIES:
            self._reveal_ability(mon)
            self._set_weather(WEATHER_ABILITIES[mon.ability], mon)
        if mon.ability in TERRAIN_ABILITIES:
            self._reveal_ability(mon)
            self._set_terrain(TERRAIN_ABILITIES[mon.ability], mon, quiet_fail=True)
        self._check_seed(mon)
        if mon.ability == 'imposter' and foe and not foe.fainted and not foe.transformed and \
                'substitute' not in foe.volatiles:
            self._reveal_ability(mon)
            self._transform(mon, foe)

    def _replace_fainted(self):
        for i in (0, 1):
            side = self.sides[i]
            if side.active.fainted and side.bench():
                idx = side.player.choose_switch(self, i)
                assert idx in side.bench(), f'불법 교체 {idx}'
                self.events.append((self.turn, i, ('switch', idx)))
                self._switch_in(i, idx)
        for i in self._speed_order([0, 1]):
            if not self.sides[i].active.fainted and self.sides[i].active.just_entered:
                self._on_switch_in(i)
        self._check_end()

    # ------------------------------------------------------------------ 메가진화
    def _mega_evolve(self, i):
        side = self.sides[i]
        mon = side.active
        target = mon.can_mega()
        old = mon.name
        mon._apply_species(target)
        mon.ability = to_id(mon.data['abilities']['0'])
        mon.mega = True
        side.mega_used += 1
        self.say(f'{old}의 {self.dex.name_item(mon.item)}에 반응해 {josa(mon.name, "으로/로")} 메가진화했다!')
        if mon.ability in WEATHER_ABILITIES or mon.ability in TERRAIN_ABILITIES or mon.ability == 'intimidate':
            self._on_switch_in(i)

    # ------------------------------------------------------------------ 기술 사용
    def _use_move(self, i, slot):
        user = self.sides[i].active
        if slot == -2:
            user.volatiles.pop('mustrecharge', None)
            self._acted.add(i)
            self.say(f'{josa(user.name, "은/는")} 공격의 반동으로 움직일 수 없다!')
            return
        user.active_turns += 1
        self._acted.add(i)
        v = user.volatiles
        # 앙코르: 이번 턴 선택이 다른 기술이어도 앙코르 기술로 바뀜
        if 'encore' in v and slot >= 0 and user.moves[slot][0] != v['encore']['move']:
            s2 = user.slot_of(v['encore']['move'])
            if s2 is not None and user.moves[s2][1] > 0:
                slot = s2
        continuing = ('lockedmove' in v and v['lockedmove']['slot'] == slot) or \
                     ('charging' in v and v['charging']['slot'] == slot)
        mid = 'struggle' if slot < 0 else user.moves[slot][0]
        move = self.dex.moves[mid]
        v.pop('destinybond', None)
        v.pop('glaiverush', None)

        if not self._can_act(user, move, mid):
            v.pop('lockedmove', None)
            v.pop('charging', None)
            self._last_failed[i] = True
            return

        if slot >= 0 and not continuing:
            user.moves[slot][1] -= 1
            user.revealed_moves.add(mid)
        user.last_move = mid
        if user.item in CHOICE_ITEMS:
            user.choice_lock = mid
        if mid not in PROTECT_MOVES and mid != 'endure':
            user.protect_count = 0

        foe = self.foe(i).active
        if slot >= 0 and not continuing and foe and not foe.fainted and foe.ability == 'pressure' \
                and user.moves[slot][1] > 0:
            user.moves[slot][1] -= 1
        if user.ability == 'stancechange' and user.species.startswith('aegislash'):
            want = 'aegislash' if mid == 'kingsshield' else ('aegislashblade' if move['category'] != 'Status' else None)
            if want and want != user.species:
                user._apply_species(want)
                self.say(f'{josa(user.name, "은/는")} {"블레이드" if want.endswith("blade") else "실드"}폼으로 바뀌었다!')
        if user.ability in ('protean', 'libero') and 'protean' not in v and mid != 'struggle':
            t = self._move_type(user, mid, move)
            if user.types != [t]:
                user.types = [t]
                v['protean'] = True
                self.say(f'{josa(user.name, "은/는")} {self.dex.name_type(t)} 타입이 되었다!')
        if user.has_item('metronome'):
            v['metronome'] = v.get('metronome', -1) + 1 if v.get('metronome_move') == mid else 0
            v['metronome_move'] = mid
        ok = self._execute(i, user, mid, move, slot)
        self._last_failed[i] = not ok
        if v.pop('gem_used', None) and user.has_item('normalgem'):
            self.say(f'{josa(user.name, "은/는")} 노말주얼로 기술을 강화했다!')
            self._lose_item(user)
        if slot >= 0 and user.moves[slot][1] <= 0 and user.has_item('leppaberry'):
            user.moves[slot][1] = 10
            self.say(f'{josa(user.name, "은/는")} 과사열매로 PP를 회복했다!')
            self._lose_item(user)

        # 연속 턴 고정 기술 (역린 등): 2~3턴 후 혼란
        if move.get('self', {}).get('volatileStatus') == 'lockedmove' and not user.fainted:
            if not ok:
                v.pop('lockedmove', None)
            else:
                if 'lockedmove' not in v:
                    v['lockedmove'] = {'slot': slot, 'turns': self.rng.choice([2, 3])}
                v['lockedmove']['turns'] -= 1
                if v['lockedmove']['turns'] <= 0:
                    del v['lockedmove']
                    self.say(f'{josa(user.name, "은/는")} 난동을 멈췄다.')
                    self._confuse(user, fatigue=True)

    def _can_act(self, user, move, mid):
        v = user.volatiles
        if 'flinch' in v:
            self.say(f'{josa(user.name, "은/는")} 풀이 죽어 움직일 수 없다!')
            return False
        if user.status == 'slp':
            user.status_turns -= 1
            if user.status_turns <= 0:
                user.status = None
                self.say(f'{josa(user.name, "은/는")} 눈을 떴다!')
            else:
                self.say(f'{josa(user.name, "은/는")} 쿨쿨 잠들어 있다.')
                return False
        if user.status == 'frz':
            user.status_turns += 1
            if move.get('flags', {}).get('defrost') or self.rng.random() < self.rules.freeze_thaw_chance \
                    or user.status_turns >= self.rules.freeze_max_turns:
                user.status = None
                self.say(f'{user.name}의 얼음이 녹았다!')
            else:
                self.say(f'{josa(user.name, "은/는")} 얼어버려서 움직일 수 없다!')
                return False
        if 'confusion' in v:
            v['confusion'] -= 1
            if v['confusion'] <= 0:
                del v['confusion']
                self.say(f'{user.name}의 혼란이 풀렸다!')
            else:
                self.say(f'{josa(user.name, "은/는")} 혼란에 빠져 있다!')
                if self.rng.random() < self.rules.confusion_self_hit:
                    self._damage(user, self._confusion_damage(user), '영문도 모른 채 자신을 공격했다', direct=True)
                    return False
        if user.status == 'par' and self.rng.random() < self.rules.para_full_chance:
            self.say(f'{josa(user.name, "은/는")} 몸이 저려서 움직일 수 없다!')
            return False
        if 'taunt' in v and move['category'] == 'Status':
            self.say(f'{josa(user.name, "은/는")} 도발당해서 {josa(self.dex.name_move(mid), "을/를")} 쓸 수 없다!')
            return False
        if 'throatchop' in v and move.get('flags', {}).get('sound'):
            self.say(f'{josa(user.name, "은/는")} 소리 기술을 쓸 수 없다!')
            return False
        if v.get('disable', {}).get('move') == mid:
            self.say(f'{user.name}의 {josa(self.dex.name_move(mid), "은/는")} 사슬묶기 상태라 쓸 수 없다!')
            return False
        if 'healblock' in v and (move.get('heal') or move.get('flags', {}).get('heal')):
            self.say(f'{josa(user.name, "은/는")} 회복봉인 상태라 {josa(self.dex.name_move(mid), "을/를")} 쓸 수 없다!')
            return False
        return True

    def _confusion_damage(self, mon):
        A = int(mon.stats['atk'] * self._stage_mult(mon.boosts['atk']))
        D = int(mon.stats['def'] * self._stage_mult(mon.boosts['def']))
        base = (2 * self.rules.level // 5 + 2) * 40 * A // max(1, D) // 50 + 2
        dmg = base * self.rng.randint(85, 100) // 100
        if mon.status == 'brn':
            dmg = _modify(dmg, 2048)
        return max(1, dmg)

    def _fail(self, msg='하지만 실패했다!'):
        self.say(msg)
        return False

    def _ok(self, msg):
        self.say(msg)
        return True

    def _execute(self, i, user, mid, move, slot):
        side, foe_side = self.sides[i], self.foe(i)
        target = foe_side.active
        mname = self.dex.name_move(mid)
        v = user.volatiles

        self_target = move['category'] == 'Status' and \
            move['target'] in ('self', 'allySide', 'allies', 'adjacentAllyOrSelf', 'all', 'foeSide')
        if mid == 'curse':
            self_target = 'Ghost' not in user.types

        # 모으기 기술: 첫 턴은 모으기만
        if mid in CHARGE_MOVES and 'charging' not in v:
            skip = (mid in ('solarbeam', 'solarblade') and self.weather == 'sun') or \
                   (mid == 'electroshot' and self.weather == 'rain')
            if mid in ('meteorbeam', 'electroshot'):
                self.say(f'{josa(user.name, "은/는")} 힘을 모으고 있다!')
                self._boost(user, {'spa': 1})
            elif not skip:
                self.say(f'{josa(user.name, "은/는")} 빛을 흡수했다!')
            if not skip:
                if user.has_item('powerherb'):
                    self._lose_item(user)
                    self.say(f'{josa(user.name, "은/는")} 파워풀허브로 바로 공격한다!')
                else:
                    v['charging'] = {'slot': slot}
                    return True
        if mid in SEMI_INVULN and 'charging' not in v:
            kind = SEMI_INVULN[mid]
            msg = {'phantom': '모습을 감췄다', 'air': '하늘 높이 날아올랐다', 'underground': '땅속으로 파고들었다',
                   'underwater': '물속으로 잠수했다'}[kind]
            self.say(f'{josa(user.name, "은/는")} {msg}!')
            if user.has_item('powerherb'):
                self._lose_item(user)
            else:
                v['charging'] = {'slot': slot}
                v['semiinvuln'] = kind
                return True
        v.pop('charging', None)
        v.pop('semiinvuln', None)

        if move['category'] == 'Status' or self_target:
            self.say(f'{user.name}의 {mname}!')
        else:
            tname = target.name if (target and not target.fainted) else '상대'
            self.say(f'{josa(user.name, "이/가")} {tname}에게 {mname}!')

        # 특수 실패 조건
        if mid in ('fakeout', 'firstimpression') and user.active_turns > 1:
            return self._fail()
        if mid == 'suckerpunch':
            fa = self._queued.get(1 - i)
            if not fa or fa.kind != 'move' or (1 - i) in self._acted or fa.index < 0 or \
                    self._move_of(1 - i, fa).get('category') == 'Status':
                return self._fail()
        if mid == 'doubleshock' and 'Electric' not in user.types:
            return self._fail()
        if mid == 'followme':
            return self._fail()
        if move.get('selfdestruct') and any(sd.active and not sd.active.fainted and sd.active.ability == 'damp'
                                            for sd in self.sides) and mid != 'healingwish':
            return self._fail('습기 때문에 폭발할 수 없다!')
        if user.ability == 'prankster' and move['category'] == 'Status' and target and not target.fainted and \
                'Dark' in target.types and move['target'] in ('normal', 'any', 'adjacentFoe', 'randomNormal'):
            return self._fail(f'{target.name}에게는 효과가 없는 것 같다...')
        if mid in ('counter', 'mirrorcoat', 'metalburst'):
            lh = user.last_hit
            need = {'counter': 'Physical', 'mirrorcoat': 'Special'}.get(mid)
            if not lh or lh['turn'] != self.turn or (need and lh['cat'] != need) or target is None or target.fainted:
                return self._fail()

        if not self_target and (target is None or target.fainted):
            return self._fail('하지만 상대가 없다!')

        # 사이코필드: 땅에 있는 상대에게 선공기 무효
        if not self_target and self.terrain == 'psychic' and target.grounded() and slot >= 0 and \
                self._move_priority(i, Action('move', slot)) > 0:
            return self._fail(f'{josa(target.name, "은/는")} 사이코필드에 보호받고 있다!')

        # 버티기
        if mid == 'endure':
            chance = 1 / (3 ** user.protect_count)
            if self.rng.random() < chance and len(self._acted) < 2:
                v['endure'] = True
                user.protect_count += 1
                return self._ok(f'{josa(user.name, "은/는")} 버티기 태세에 들어갔다!')
            user.protect_count = 0
            return self._fail()
        # 방어류
        if mid in PROTECT_MOVES:
            chance = 1 / (3 ** user.protect_count)
            if self.rng.random() < chance and len(self._acted) < 2:
                v['protect'] = mid
                user.protect_count += 1
                return self._ok(f'{josa(user.name, "은/는")} 방어 태세에 들어갔다!')
            user.protect_count = 0
            return self._fail()
        if not self_target and 'semiinvuln' in target.volatiles and user.ability != 'noguard' and \
                target.ability != 'noguard':
            kind = target.volatiles['semiinvuln']
            hits_anyway = (kind == 'air' and mid in ('hurricane', 'thunder', 'smackdown', 'skyuppercut')) or \
                (kind == 'underground' and mid in ('earthquake', 'magnitude', 'fissure')) or \
                (kind == 'underwater' and mid in ('surf', 'whirlpool'))
            if not hits_anyway:
                self.say(f'{user.name}의 공격이 빗나갔다!')
                self._crash(user, move)
                return False
        self._piercing = False
        if not self_target and 'protect' in target.volatiles and move.get('flags', {}).get('protect') and \
                user.ability == 'piercingdrill' and move.get('flags', {}).get('contact') and move['category'] != 'Status':
            self._piercing = True
            self.say(f'{user.name}의 피어싱드릴이 방어를 뚫었다!')
        elif not self_target and 'protect' in target.volatiles and move.get('flags', {}).get('protect') \
                and not move.get('breaksProtect'):
            self.say(f'{josa(target.name, "은/는")} 공격으로부터 몸을 지켰다!')
            pv = target.volatiles['protect']
            if move.get('flags', {}).get('contact'):
                if pv == 'kingsshield':
                    self._boost(user, {'atk': -1}, source_foe=True)
                elif pv == 'spikyshield':
                    self._damage(user, max(1, user.maxhp // 8), f'{josa(user.name, "은/는")} 니들가드에 찔렸다')
                elif pv == 'banefulbunker':
                    self._try_status(user, 'psn', target)
                elif pv == 'silktrap':
                    self._boost(user, {'spe': -1}, source_foe=True)
                elif pv == 'burningbulwark':
                    self._try_status(user, 'brn', target)
            self._crash(user, move)
            return False

        if move.get('breaksProtect') and not self_target and 'protect' in target.volatiles:
            del target.volatiles['protect']
            self.say(f'{josa(target.name, "은/는")} 방어가 풀렸다!')
        # 일격필살
        if mid in OHKO_MOVES:
            return self._ohko(i, user, target, mid, move)
        # 명중
        if not self_target and not self._hits(user, target, move, mid):
            self.say(f'{user.name}의 공격이 빗나갔다!')
            self._crash(user, move)
            return False

        if move['category'] == 'Status':
            return self._status_move(i, user, target, mid, move)
        ok = self._damaging_move(i, user, target, mid, move)

        # 교체 기술(유턴 등)
        if ok and move.get('selfSwitch') and not user.fainted and side.bench() and foe_side.alive():
            self._pivot(i)
        return ok

    def _ohko(self, i, user, target, mid, move):
        if target.ability == 'sturdy' and user.ability not in MOLD:
            return self._fail(f'{josa(target.name, "은/는")} 옹골참으로 버텼다!')
        if mid == 'sheercold' and 'Ice' in target.types:
            return self._fail(f'{target.name}에게는 효과가 없는 것 같다...')
        if self._type_eff(move['type'], target, mid) == 0 and mid != 'sheercold':
            return self._fail(f'{target.name}에게는 효과가 없는 것 같다...')
        acc = 30 if (mid != 'sheercold' or 'Ice' in user.types) else 20
        if not (user.ability == 'noguard' or target.ability == 'noguard') and self.rng.random() * 100 >= acc:
            self.say(f'{user.name}의 공격이 빗나갔다!')
            return False
        if self._blocked_by_sub(user, target, move):
            self._apply_hit(user, target, target.volatiles['substitute'], 1, mid, move, True, quiet_eff=True)
            return True
        self.say('일격필살!')
        self._apply_hit(user, target, target.hp, 1, mid, move, False, quiet_eff=True)
        return True

    def _pivot(self, i, baton=False):
        side = self.sides[i]
        out = side.active
        idx = side.player.choose_switch(self, i)
        assert idx in side.bench()
        self.events.append((self.turn, i, ('switch', idx)))
        carry = None
        if baton:
            carry = {'boosts': dict(out.boosts),
                     'vol': {k: out.volatiles[k] for k in ('substitute', 'confusion', 'leechseed', 'curse')
                             if k in out.volatiles}}
        self._switch_out_in(i, idx)
        if carry:
            new = side.active
            new.boosts.update(carry['boosts'])
            new.volatiles.update(carry['vol'])
            self.say(f'{josa(new.name, "은/는")} 배턴을 이어받았다!')

    def _crash(self, user, move):
        if move.get('hasCrashDamage') and not user.fainted:
            self._damage(user, user.maxhp // 2, f'{josa(user.name, "은/는")} 기세가 넘쳐 땅에 부딪혔다', direct=True)

    def _move_of(self, i, act):
        if act.index < 0:
            return self.dex.moves['struggle']
        return self.dex.moves[self.sides[i].active.moves[act.index][0]]

    def _hits(self, user, target, move, mid=None):
        acc = move['accuracy']
        if acc is True:
            return True
        if mid in ('hurricane', 'thunder') and self.weather == 'rain':
            return True
        if mid == 'blizzard' and self.weather == 'snow':
            return True
        if mid in ('hurricane', 'thunder') and self.weather == 'sun':
            acc = 50
        if user.ability == 'noguard' or target.ability == 'noguard':
            return True
        ev = 0 if (user.ability in ('keeneye', 'mindseye') or move.get('ignoreEvasion')) else target.boosts['evasion']
        stage = max(-6, min(6, user.boosts['accuracy'] - ev))
        mult = (3 + stage) / 3 if stage >= 0 else 3 / (3 - stage)
        if user.ability == 'compoundeyes':
            mult *= 1.3
        if user.has_item('widelens'):
            mult *= 1.1
        if user.has_item('zoomlens') and (1 - self.side_of(user)) in self._acted:
            mult *= 1.2
        if target.has_item('brightpowder'):
            mult *= 0.9
        if target.ability == 'sandveil' and self.weather == 'sand' and user.ability not in MOLD:
            mult *= 0.8
        return self.rng.random() * 100 < acc * mult

    def _blocked_by_sub(self, user, target, move):
        flags = move.get('flags', {})
        return 'substitute' in target.volatiles and not flags.get('bypasssub') and not flags.get('sound') \
            and user.ability != 'infiltrator' and user is not target

    # ------------------------------------------------------------------ 변화 기술
    def _status_move(self, i, user, target, mid, move):
        side, foe_side = self.sides[i], self.foe(i)
        foe_i = 1 - i
        targets_foe = move['target'] in ('normal', 'any', 'adjacentFoe', 'allAdjacentFoes', 'randomNormal') \
            or (mid == 'curse' and 'Ghost' in user.types)
        if targets_foe and self._blocked_by_sub(user, target, move):
            return self._fail()
        if targets_foe and target.ability == 'goodasgold':
            return self._fail(f'{target.name}의 황금몸!')
        if (targets_foe or move['target'] == 'foeSide') and target is not None and not target.fainted and \
                target.ability == 'magicbounce' and move.get('flags', {}).get('reflectable') and \
                not getattr(self, '_bouncing', False) and user.ability not in MOLD:
            self.say(f'{target.name}의 매직미러! {josa(self.dex.name_move(mid), "을/를")} 되받아쳤다!')
            self._bouncing = True
            try:
                return self._status_move(1 - i, target, user, mid, move)
            finally:
                self._bouncing = False
        if mid in WEATHER_MOVES:
            if not self._set_weather(WEATHER_MOVES[mid], user) and mid != 'chillyreception':
                return self._fail()
            if mid == 'chillyreception' and side.bench() and foe_side.alive():
                self._pivot(i)
            return True
        if mid in TERRAIN_MOVES:
            return self._set_terrain(TERRAIN_MOVES[mid], user)
        if mid == 'stealthrock':
            if 'stealthrock' in foe_side.conditions:
                return self._fail()
            foe_side.conditions['stealthrock'] = True
            return self._ok(f'{foe_side.name}의 주변에 뾰족한 바위가 떠다니기 시작했다!')
        if mid == 'spikes':
            n = foe_side.conditions.get('spikes', 0)
            if n >= 3:
                return self._fail()
            foe_side.conditions['spikes'] = n + 1
            return self._ok(f'{foe_side.name}의 발밑에 압정이 뿌려졌다!')
        if mid == 'toxicspikes':
            n = foe_side.conditions.get('toxicspikes', 0)
            if n >= 2:
                return self._fail()
            foe_side.conditions['toxicspikes'] = n + 1
            return self._ok(f'{foe_side.name}의 발밑에 독압정이 뿌려졌다!')
        if mid == 'taunt':
            if 'taunt' in target.volatiles:
                return self._fail()
            target.volatiles['taunt'] = 3 if foe_i in self._acted else 4
            self._ok(f'{josa(target.name, "은/는")} 도발에 넘어가 버렸다!')
            self._check_mental_herb(target)
            return True
        if mid == 'partingshot':
            self._boost(target, {'atk': -1, 'spa': -1}, source_foe=True)
            if side.bench():
                self._pivot(i)
            return True
        if mid == 'substitute':
            if 'substitute' in user.volatiles:
                return self._fail(f'{user.name}의 대타는 이미 나와 있다!')
            cost = user.maxhp // 4
            if user.hp <= cost or cost == 0:
                return self._fail('그러나 대타를 만들기에는 체력이 부족했다!')
            user.hp -= cost
            user.volatiles['substitute'] = cost
            return self._ok(f'{user.name}의 분신이 나타났다! (HP {user.hp}/{user.maxhp})')
        if mid == 'trickroom':
            if self.trickroom:
                self.trickroom = 0
                return self._ok('뒤틀린 시공이 원래대로 돌아왔다!')
            self.trickroom = 5
            return self._ok(f'{josa(user.name, "은/는")} 시공을 뒤틀었다!')
        if mid == 'tailwind':
            if side.conditions.get('tailwind'):
                return self._fail()
            side.conditions['tailwind'] = 4
            return self._ok(f'{side.name} 쪽에 순풍이 불기 시작했다!')
        if mid in ('reflect', 'lightscreen', 'auroraveil'):
            if mid == 'auroraveil' and self.weather != 'snow':
                return self._fail()
            if side.conditions.get(mid):
                return self._fail()
            side.conditions[mid] = 8 if user.has_item('lightclay') else 5
            ko = {'reflect': '리플렉터', 'lightscreen': '빛의장막', 'auroraveil': '오로라베일'}[mid]
            return self._ok(f'{side.name} 쪽에 {josa(ko, "이/가")} 펼쳐졌다!')
        if mid == 'encore':
            lm = target.last_move
            s2 = target.slot_of(lm) if lm else None
            if not lm or 'encore' in target.volatiles or s2 is None or target.moves[s2][1] <= 0 or \
                    self.dex.moves[lm].get('flags', {}).get('failencore'):
                return self._fail()
            target.volatiles['encore'] = {'move': lm, 'turns': 3 if foe_i not in self._acted else 4}
            self._ok(f'{josa(target.name, "은/는")} 앙코르를 받았다!')
            self._check_mental_herb(target)
            return True
        if mid in ('trick', 'switcheroo'):
            if (not user.item and not target.item) or user.item_locked() or target.item_locked() or \
                    target.ability == 'stickyhold' or (target.item and user.mega_target(target.item)) or \
                    (user.item and target.mega_target(user.item)):
                return self._fail()
            user.item, target.item = target.item, user.item
            user.choice_lock = None
            target.choice_lock = None
            user.revealed_item = target.revealed_item = True
            self.say(f'{josa(user.name, "은/는")} 서로의 도구를 바꿨다!')
            for m in (user, target):
                if m.item:
                    self.say(f'{josa(m.name, "은/는")} {josa(self.dex.name_item(m.item), "을/를")} 받았다.')
            return True
        if mid == 'yawn':
            if target.status or 'yawn' in target.volatiles or self._status_blocked_by_terrain(target, 'slp'):
                return self._fail()
            target.volatiles['yawn'] = 2
            return self._ok(f'{josa(target.name, "은/는")} 졸음이 오기 시작했다!')
        if mid == 'leechseed':
            if 'Grass' in target.types or 'leechseed' in target.volatiles:
                return self._fail()
            target.volatiles['leechseed'] = True
            return self._ok(f'{target.name}에게 씨앗을 심었다!')
        if mid == 'courtchange':
            keys = ('stealthrock', 'spikes', 'toxicspikes', 'stickyweb', 'reflect', 'lightscreen', 'auroraveil',
                    'tailwind', 'safeguard', 'mist')
            a, b = self.sides
            ca = {k: a.conditions.pop(k) for k in keys if k in a.conditions}
            cb = {k: b.conditions.pop(k) for k in keys if k in b.conditions}
            a.conditions.update(cb)
            b.conditions.update(ca)
            self.say('서로의 필드 효과를 교체했다!')
            return True
        if mid == 'defog':
            self._boost(target, {'evasion': -1}, source_foe=True)
            removed = False
            for s in self.sides:
                for c in ('stealthrock', 'spikes', 'toxicspikes', 'stickyweb'):
                    removed |= s.conditions.pop(c, None) is not None
            for c in ('reflect', 'lightscreen', 'auroraveil'):
                removed |= foe_side.conditions.pop(c, None) is not None
            if self.terrain:
                self.terrain = None
                self.say('필드가 사라졌다.')
            if removed:
                self.say('안개가 걷히고 설치된 것들이 사라졌다!')
            return True
        if mid == 'rest':
            if user.hp == user.maxhp or user.status == 'slp' or self._status_blocked_by_terrain(user, 'slp') \
                    or user.ability in ('insomnia', 'vitalspirit'):
                return self._fail()
            user.status = 'slp'
            user.status_turns = 3   # 2턴 잠듦 (행동 시도 시 1씩 감소)
            user.hp = user.maxhp
            return self._ok(f'{josa(user.name, "은/는")} 잠들어 체력을 회복했다!')
        if mid == 'wish':
            if side.conditions.get('wish'):
                return self._fail()
            side.conditions['wish'] = {'turns': 2, 'hp': user.maxhp // 2, 'by': user.name}
            return self._ok(f'{josa(user.name, "은/는")} 희망사항을 빌었다!')
        if mid == 'healingwish':
            if not side.bench():
                return self._fail()
            side.conditions['healingwish'] = True
            user.hp = 0
            self.say(f'{josa(user.name, "은/는")} 쓰러졌다!')
            self._on_faint(user, None)
            return True
        if mid == 'destinybond':
            user.volatiles['destinybond'] = True
            return self._ok(f'{josa(user.name, "은/는")} 상대를 길동무로 삼으려 하고 있다!')
        if mid == 'curse':
            if 'Ghost' not in user.types:
                self._boost(user, {'spe': -1, 'atk': 1, 'def': 1})
                return True
            if 'curse' in target.volatiles:
                return self._fail()
            self._damage(user, user.maxhp // 2, f'{josa(user.name, "은/는")} 자신의 체력을 깎아 저주를 걸었다', direct=True)
            target.volatiles['curse'] = True
            return True
        if mid == 'haze':
            for s in self.sides:
                if s.active:
                    s.active.boosts = dict.fromkeys(BOOST_KO, 0)
            return self._ok('모든 능력 변화가 원래대로 돌아왔다!')
        if mid == 'painsplit':
            avg = (user.hp + target.hp) // 2
            user.hp = min(user.maxhp, avg)
            target.hp = min(target.maxhp, avg)
            return self._ok(f'서로의 체력을 나눠 가졌다! ({user.name} {user.hp}/{user.maxhp}, '
                            f'{target.name} {target.hp}/{target.maxhp})')
        if mid in ('roar', 'whirlwind'):
            if target.ability == 'suctioncups' or not foe_side.bench():
                return self._fail()
            self._drag(foe_i)
            return True
        if mid in ('synthesis', 'moonlight', 'morningsun', 'shoreup'):
            if user.hp >= user.maxhp:
                return self._fail(f'{user.name}의 체력은 가득 차 있다!')
            if mid == 'shoreup':
                num = 2732 if self.weather == 'sand' else 2048
            else:
                num = {None: 2048, 'sun': 2732}.get(self.weather, 1024)
            self._heal(user, _modify(user.maxhp, num))
            return True

        if mid == 'stickyweb':
            if foe_side.conditions.get('stickyweb'):
                return self._fail()
            foe_side.conditions['stickyweb'] = True
            return self._ok(f'{foe_side.name}의 발밑에 끈적끈적네트가 펼쳐졌다!')
        if mid == 'tidyup':
            for s in self.sides:
                for c in ('stealthrock', 'spikes', 'toxicspikes', 'stickyweb'):
                    s.conditions.pop(c, None)
                if s.active:
                    s.active.volatiles.pop('substitute', None)
            self.say('주변이 깨끗이 정리되었다!')
            self._boost(user, {'atk': 1, 'spe': 1})
            return True
        if mid == 'disable':
            lm = target.last_move
            if not lm or 'disable' in target.volatiles or lm == 'struggle':
                return self._fail()
            target.volatiles['disable'] = {'move': lm, 'turns': 4}
            self._ok(f'{target.name}의 {josa(self.dex.name_move(lm), "을/를")} 사슬로 묶었다!')
            self._check_mental_herb(target)
            return True
        if mid == 'batonpass':
            if not side.bench():
                return self._fail()
            self._pivot(i, baton=True)
            return True
        if mid == 'perishsong':
            for s in self.sides:
                m = s.active
                if m and not m.fainted and 'perishsong' not in m.volatiles and m.ability != 'soundproof':
                    m.volatiles['perishsong'] = 4
            return self._ok('멸망의노래를 들은 포켓몬은 3턴 후에 쓰러진다!')
        if mid == 'transform':
            if target.transformed or user.transformed or 'substitute' in target.volatiles:
                return self._fail()
            self._transform(user, target)
            return True
        if mid == 'revivalblessing':
            dead = [k for k, m in enumerate(side.mons) if m.fainted]
            if not dead:
                return self._fail()
            pick = getattr(side.player, 'choose_revive', None)
            k = pick(self, i) if pick else dead[0]
            assert k in dead
            m = side.mons[k]
            m.hp = m.maxhp // 2
            m.status = None
            side.fainted_count -= 1
            return self._ok(f'{josa(m.name, "은/는")} 기력을 되찾았다! (HP {m.hp}/{m.maxhp})')

        did = False
        if move.get('heal'):
            n, d = move['heal']
            if user.hp >= user.maxhp:
                self.say(f'{user.name}의 체력은 가득 차 있다!')
                if not move.get('boosts'):
                    return False
            else:
                self._heal(user, _modify(user.maxhp, 4096 * n // d))
            did = True
            if mid == 'roost' and 'Flying' in user.types:
                user.volatiles['roost'] = list(user.types)
                user.types = [t for t in user.types if t != 'Flying'] or ['Normal']
        if move.get('boosts'):
            who = user if move['target'] in ('self', 'allySide', 'adjacentAllyOrSelf') else target
            self._boost(who, move['boosts'], source_foe=(who is not user))
            did = True
        if move.get('self', {}).get('boosts'):
            self._boost(user, move['self']['boosts'])
            did = True
        if move.get('status'):
            t = target if move['target'] != 'self' else user
            did = True
            if not self._try_status(t, move['status'], user, from_move=move):
                return False
        if move.get('volatileStatus') == 'confusion':
            self._confuse(target, announce_fail=True)
            did = True
        if not did:
            self.say('(효과 없음)')
        return did

    # ------------------------------------------------------------------ 공격 기술
    def _move_type(self, user, mid, move):
        t = move['type']
        if user.ability in TYPE_SKINS and t == 'Normal' and move['category'] != 'Status' and mid not in ('weatherball', 'terrainpulse'):
            t = TYPE_SKINS[user.ability]
        if user.ability == 'liquidvoice' and move.get('flags', {}).get('sound'):
            t = 'Water'
        if mid == 'weatherball' and self.weather:
            t = {'sun': 'Fire', 'rain': 'Water', 'sand': 'Rock', 'snow': 'Ice'}[self.weather]
        if mid == 'terrainpulse' and self.terrain and user.grounded():
            t = TERRAIN_TYPE[self.terrain]
        return t

    def _type_eff(self, mtype, target, mid):
        eff = 1.0
        for t in target.types:
            if mid == 'freezedry' and t == 'Water':
                eff *= 2
            else:
                eff *= self.dex.effectiveness(mtype, [t])
        if mtype == 'Ground' and target.has_item('airballoon'):
            eff = 0
        return eff

    def _damaging_move(self, i, user, target, mid, move):
        foe_side = self.foe(i)
        mtype = self._move_type(user, mid, move)
        mold = user.ability in MOLD
        eff = self._type_eff(mtype, target, mid)
        if mtype == 'Ground' and target.ability == 'levitate' and not mold:
            eff = 0
            self._reveal_ability(target)
        absorb = {'waterabsorb': 'Water', 'voltabsorb': 'Electric', 'flashfire': 'Fire', 'sapsipper': 'Grass',
                  'eartheater': 'Ground', 'stormdrain': 'Water', 'lightningrod': 'Electric', 'dryskin': 'Water',
                  'motordrive': 'Electric', 'wellbakedbody': 'Fire'}
        if absorb.get(target.ability) == mtype and not mold:
            self._reveal_ability(target)
            self.say(f'{target.name}의 {self.dex.name_ability(target.ability)}!')
            if target.ability in ('waterabsorb', 'voltabsorb', 'eartheater', 'dryskin'):
                self._heal(target, target.maxhp // 4)
            elif target.ability == 'sapsipper':
                self._boost(target, {'atk': 1})
            elif target.ability in ('stormdrain', 'lightningrod'):
                self._boost(target, {'spa': 1})
            elif target.ability == 'motordrive':
                self._boost(target, {'spe': 1})
            elif target.ability == 'wellbakedbody':
                self._boost(target, {'def': 2})
            else:
                target.volatiles['flashfire'] = True
            self._crash(user, move)
            return False
        if eff == 0:
            self.say(f'{target.name}에게는 효과가 없는 것 같다...')
            self._crash(user, move)
            return False
        if mid == 'poltergeist' and not target.item:
            return self._fail()
        if mid in ('counter', 'mirrorcoat', 'metalburst'):
            lh = user.last_hit
            dmg = max(1, lh['dmg'] * (3 if mid == 'metalburst' else 4) // 2) if lh else 1
            hit_sub = self._blocked_by_sub(user, target, move)
            total = self._apply_hit(user, target, dmg, 1, mid, move, hit_sub, quiet_eff=True)
            return total > 0
        if mid == 'finalgambit':
            dmg = user.hp
            hit_sub = self._blocked_by_sub(user, target, move)
            total = self._apply_hit(user, target, dmg, 1, mid, move, hit_sub, quiet_eff=True)
            user.hp = 0
            self.say(f'{josa(user.name, "은/는")} 쓰러졌다!')
            self._on_faint(user, None)
            return total > 0

        if mid in BREAK_SCREENS:
            for c in ('reflect', 'lightscreen', 'auroraveil'):
                if foe_side.conditions.pop(c, None):
                    self.say('벽이 깨졌다!')

        fixed = self._fixed_damage(user, target, mid, move)
        if fixed is not None:
            hit_sub = self._blocked_by_sub(user, target, move)
            total = self._apply_hit(user, target, fixed, 1, mid, move, hit_sub, quiet_eff=True)
            if total:
                self._after_hit(i, user, target, mid, move, total, hit_sub)
            return total > 0

        hits = 1
        mh = move.get('multihit')
        if isinstance(mh, int):
            hits = mh
        elif isinstance(mh, list):
            if user.ability == 'skilllink':
                hits = mh[1]
            elif mh == [2, 5]:
                hits = self.rng.choice([2] * 7 + [3] * 7 + [4] * 3 + [5] * 3)
                if hits < 4 and user.has_item('loadeddice'):
                    hits = 5 - self.rng.randint(0, 1)
            else:
                hits = self.rng.randint(mh[0], mh[1])
        if hits == 10 and user.has_item('loadeddice'):
            hits -= self.rng.randint(0, 6)
        total = n = 0
        any_sub = False
        for h in range(hits):
            if target.fainted or user.fainted:
                break
            if h > 0 and move.get('multiaccuracy') and not user.has_item('loadeddice') and \
                    not self._hits(user, target, move, mid):
                break
            crit = self._roll_crit(user, target, move)
            hit_sub = self._blocked_by_sub(user, target, move)
            any_sub |= hit_sub
            dmg = self._calc_damage(user, target, mid, move, eff, crit, hit_no=h)
            if crit:
                self.say('급소에 맞았다!')
            total += self._apply_hit(user, target, dmg, eff, mid, move, hit_sub, quiet_eff=h > 0)
            n += 1
        if hits > 1:
            self.say(f'{n}번 맞았다!')
        if total <= 0:
            return False
        self._after_hit(i, user, target, mid, move, total, any_sub)
        return True

    def _fixed_damage(self, user, target, mid, move):
        if move.get('damage') == 'level' or mid in ('nightshade', 'seismictoss'):
            return self.rules.level
        if isinstance(move.get('damage'), int):
            return move['damage']
        if mid in ('superfang', 'ruination'):
            return max(1, target.hp // 2)
        if mid == 'endeavor':
            return max(0, target.hp - user.hp) or None
        return None

    def _roll_crit(self, user, target, move):
        if target.ability in ('battlearmor', 'shellarmor'):
            return False
        if move.get('willCrit') or (user.ability == 'merciless' and target.status in ('psn', 'tox')):
            return True
        stage = (move.get('critRatio', 1) - 1) + (1 if user.ability == 'superluck' else 0) + \
            (1 if user.has_item('scopelens') or user.has_item('razorclaw') else 0)
        return self.rng.random() < self.rules.crit_chances[min(stage, 3)]

    def _base_power(self, user, target, mid, move, hit_no=0):
        bp = move['basePower']
        me = self.side_of(user)
        if mid == 'tripleaxel':
            return 20 * (hit_no + 1)
        if mid == 'ragefist':
            return min(350, 50 + 50 * user.times_hit)
        if mid == 'avalanche' and user.last_hit and user.last_hit['turn'] == self.turn:
            return bp * 2
        if mid in WEIGHT_MOVES:
            w = target.data.get('weightkg', 50)
            return 120 if w >= 200 else 100 if w >= 100 else 80 if w >= 50 else 60 if w >= 25 else 40 if w >= 10 else 20
        if mid in ('heavyslam', 'heatcrash'):
            r = user.data.get('weightkg', 50) / max(0.1, target.data.get('weightkg', 50))
            return 120 if r >= 5 else 100 if r >= 4 else 80 if r >= 3 else 60 if r >= 2 else 40
        if mid == 'lastrespects':
            return 50 + 50 * self.sides[me].fainted_count
        if mid in ('storedpower', 'powertrip'):
            return 20 + 20 * sum(v for v in user.boosts.values() if v > 0)
        if mid == 'hex' and target.status:
            return bp * 2
        if mid == 'venoshock' and target.status in ('psn', 'tox'):
            return bp * 2
        if mid == 'facade' and user.status in ('brn', 'par', 'psn', 'tox'):
            return bp * 2
        if mid == 'acrobatics' and not user.item:
            return bp * 2
        if mid == 'weatherball' and self.weather:
            return bp * 2
        if mid == 'terrainpulse' and self.terrain and user.grounded():
            return bp * 2
        if mid == 'risingvoltage' and self.terrain == 'electric' and target.grounded():
            return bp * 2
        if mid == 'temperflare' and self._last_failed.get(me):
            return bp * 2
        if mid in ('boltbeak', 'fishiousrend') and (1 - me) not in self._acted:
            return bp * 2
        if mid == 'payback' and (1 - me) in self._acted:
            return bp * 2
        if mid == 'gyroball':
            return min(150, 25 * max(1, self._speed(target)) // max(1, self._speed(user)) + 1)
        if mid == 'electroball':
            r = self._speed(user) / max(1, self._speed(target))
            return 150 if r >= 4 else 120 if r >= 3 else 80 if r >= 2 else 60 if r >= 1 else 40
        return bp

    def _calc_damage(self, user, target, mid, move, eff, crit, roll=None, hit_no=0):
        """Showdown 과 동일한 4096 기반 보정 연쇄(pokeRound)를 사용."""
        cat = move['category']
        mtype = self._move_type(user, mid, move)
        atk_stat = move.get('overrideOffensiveStat') or ('atk' if cat == 'Physical' else 'spa')
        def_stat = move.get('overrideDefensiveStat') or ('def' if cat == 'Physical' else 'spd')
        if mid in ('psyshock', 'psystrike', 'secretsword'):
            def_stat = 'def'
        t_abil = None if user.ability in MOLD else target.ability
        atk_src = target if mid == 'foulplay' else user
        a_stage = atk_src.boosts[atk_stat]
        d_stage = target.boosts[def_stat]
        if crit:
            a_stage = max(a_stage, 0)
            d_stage = min(d_stage, 0)
        if move.get('ignoreDefensive') or user.ability == 'unaware':
            d_stage = 0
        if t_abil == 'unaware':
            a_stage = 0
        A = int(atk_src.stats[atk_stat] * self._stage_mult(a_stage))
        D = int(target.stats[def_stat] * self._stage_mult(d_stage))
        if self.weather == 'sand' and 'Rock' in target.types and def_stat == 'spd':
            D = _modify(D, 6144)
        if self.weather == 'snow' and 'Ice' in target.types and def_stat == 'def':
            D = _modify(D, 6144)
        if user.ability in ('hugepower', 'purepower') and cat == 'Physical':
            A *= 2
        if user.has_item('lightball') and user.species.startswith('pikachu'):
            A *= 2
        am = 4096
        if user.ability == 'guts' and user.status and cat == 'Physical':
            am = _chain(am, 6144)
        if user.ability == 'solarpower' and self.weather == 'sun' and cat == 'Special':
            am = _chain(am, 6144)
        if user.has_item('choiceband') and cat == 'Physical':
            am = _chain(am, 6144)
        if user.has_item('choicespecs') and cat == 'Special':
            am = _chain(am, 6144)
        if t_abil == 'thickfat' and mtype in ('Fire', 'Ice'):
            am = _chain(am, 2048)
        if user.volatiles.get('flashfire') and mtype == 'Fire':
            am = _chain(am, 6144)
        pinch = {'blaze': 'Fire', 'torrent': 'Water', 'overgrow': 'Grass', 'swarm': 'Bug'}
        if pinch.get(user.ability) == mtype and user.hp * 3 <= user.maxhp:
            am = _chain(am, 6144)
        A = max(1, _modify(A, am))
        dm = 4096
        if target.has_item('assaultvest') and def_stat == 'spd':
            dm = _chain(dm, 6144)
        if target.has_item('eviolite') and target.data.get('evos'):
            dm = _chain(dm, 6144)
        if t_abil == 'furcoat' and def_stat == 'def':
            dm = _chain(dm, 8192)
        if t_abil == 'marvelscale' and target.status and def_stat == 'def':
            dm = _chain(dm, 6144)
        D = max(1, _modify(D, dm))
        bp = self._base_power(user, target, mid, move, hit_no)
        bm = 4096
        flags = move.get('flags', {})
        if mid == 'knockoff' and target.item and not target.item_locked():
            bm = _chain(bm, 6144)
        if mid == 'expandingforce' and self.terrain == 'psychic' and user.grounded():
            bm = _chain(bm, 6144)
        if mid in ('solarbeam', 'solarblade') and self.weather in ('rain', 'sand', 'snow'):
            bm = _chain(bm, 2048)
        if user.ability in TYPE_SKINS and move['type'] == 'Normal':
            bm = _chain(bm, 4915)
        if TYPE_BOOST_ITEMS.get(user.item) == mtype:
            bm = _chain(bm, 4915)
        if user.has_item('muscleband') and cat == 'Physical' or user.has_item('wiseglasses') and cat == 'Special':
            bm = _chain(bm, 4505)
        if user.has_item('normalgem') and mtype == 'Normal' and roll is None:
            bm = _chain(bm, 5325)
            user.volatiles['gem_used'] = True
        if user.ability == 'reckless' and (move.get('recoil') or move.get('hasCrashDamage')):
            bm = _chain(bm, 4915)
        if user.ability == 'supremeoverlord':
            n = min(5, self.sides[self.side_of(user)].fainted_count)
            if n:
                bm = _chain(bm, [4096, 4506, 4915, 5325, 5734, 6144][n])
        if mtype == 'Fairy' and any(sd.active and not sd.active.fainted and sd.active.ability == 'fairyaura'
                                    for sd in self.sides):
            bm = _chain(bm, 5448)
        if mid == 'mistyexplosion' and self.terrain == 'misty' and user.grounded():
            bm = _chain(bm, 6144)
        if self._piercing and move.get('flags', {}).get('contact'):
            pass
        if user.ability == 'technician' and bp <= 60:
            bm = _chain(bm, 6144)
        if user.ability == 'toughclaws' and flags.get('contact'):
            bm = _chain(bm, 5325)
        if user.ability == 'sheerforce' and (move.get('secondary') or move.get('secondaries')):
            bm = _chain(bm, 5325)
        if user.ability == 'ironfist' and flags.get('punch'):
            bm = _chain(bm, 4915)
        if user.ability == 'strongjaw' and flags.get('bite'):
            bm = _chain(bm, 6144)
        if user.ability == 'sharpness' and flags.get('slicing'):
            bm = _chain(bm, 6144)
        if user.ability == 'sandforce' and self.weather == 'sand' and mtype in ('Rock', 'Ground', 'Steel'):
            bm = _chain(bm, 5325)
        if self.terrain and self.terrain != 'misty' and user.grounded() and TERRAIN_TYPE[self.terrain] == mtype:
            bm = _chain(bm, 5325)
        if self.terrain == 'misty' and mtype == 'Dragon' and target.grounded():
            bm = _chain(bm, 2048)
        if self.terrain == 'grassy' and mid in ('earthquake', 'bulldoze') and target.grounded():
            bm = _chain(bm, 2048)
        bp = max(1, _modify(bp, bm))
        base = (2 * self.rules.level // 5 + 2) * bp * A // D // 50 + 2
        if self.weather == 'sun' and mtype in ('Fire', 'Water'):
            base = _modify(base, 6144 if mtype == 'Fire' else 2048)
        elif self.weather == 'rain' and mtype in ('Fire', 'Water'):
            base = _modify(base, 6144 if mtype == 'Water' else 2048)
        if crit:
            base = base * 3 // 2
        r = roll if roll is not None else self.rng.randint(85, 100)
        dmg = base * r // 100
        if mtype in user.types:
            dmg = _modify(dmg, 8192 if user.ability == 'adaptability' else 6144)
        if user.ability == 'waterbubble' and mtype == 'Water':
            dmg = _modify(dmg, 8192)
        if eff >= 1:
            dmg = int(dmg * eff)
        else:
            dmg = int(dmg // int(round(1 / eff)))
        if user.status == 'brn' and cat == 'Physical' and user.ability != 'guts' and mid != 'facade':
            dmg = _modify(dmg, 2048)
        fm = 4096
        if not crit and user.ability != 'infiltrator':
            c = self.sides[self.side_of(target)].conditions
            if c.get('auroraveil') or (cat == 'Physical' and c.get('reflect')) or \
                    (cat == 'Special' and c.get('lightscreen')):
                fm = _chain(fm, 2048)
        if t_abil in ('multiscale', 'shadowshield') and target.hp == target.maxhp:
            fm = _chain(fm, 2048)
        if t_abil in ('filter', 'solidrock', 'prismarmor') and eff > 1:
            fm = _chain(fm, 3072)
        if t_abil == 'fluffy' and flags.get('contact'):
            fm = _chain(fm, 2048)
        if t_abil in ('waterbubble',) and mtype == 'Fire':
            fm = _chain(fm, 2048)
        if user.has_item('metronome') and user.volatiles.get('metronome', 0) > 0:
            fm = _chain(fm, 4096 + 819 * min(5, user.volatiles['metronome']))
        if self._piercing:
            fm = _chain(fm, 1024)
        if 'glaiverush' in target.volatiles:
            fm = _chain(fm, 8192)
        if user.has_item('expertbelt') and eff > 1:
            fm = _chain(fm, 4915)
        if user.has_item('lifeorb'):
            fm = _chain(fm, 5324)
        if target.item and self._resist_berry(target.item) == mtype and (eff > 1 or target.item == 'chilanberry'):
            fm = _chain(fm, 2048)
        dmg = _modify(dmg, fm)
        return max(1, dmg)

    @staticmethod
    def _resist_berry(item):
        return {'occaberry': 'Fire', 'passhoberry': 'Water', 'wacanberry': 'Electric', 'rindoberry': 'Grass',
                'yacheberry': 'Ice', 'chopleberry': 'Fighting', 'kebiaberry': 'Poison', 'shucaberry': 'Ground',
                'cobaberry': 'Flying', 'payapaberry': 'Psychic', 'tangaberry': 'Bug', 'chartiberry': 'Rock',
                'kasibberry': 'Ghost', 'habanberry': 'Dragon', 'colburberry': 'Dark', 'babiriberry': 'Steel',
                'roseliberry': 'Fairy'}.get(item)

    def damage_range(self, user: Mon, target: Mon, mid: str):
        """AI/검증용: 급소 없는 최소~최대 데미지 (연속기는 1타 기준)."""
        move = self.dex.moves[mid]
        if move['category'] == 'Status':
            return 0, 0
        mtype = self._move_type(user, mid, move)
        eff = self._type_eff(mtype, target, mid)
        if mtype == 'Ground' and target.ability == 'levitate' and user.ability not in MOLD:
            eff = 0
        if eff == 0:
            return 0, 0
        fixed = self._fixed_damage(user, target, mid, move)
        if fixed is not None:
            return fixed, fixed
        lo = self._calc_damage(user, target, mid, move, eff, False, roll=85)
        hi = self._calc_damage(user, target, mid, move, eff, False, roll=100)
        return lo, hi

    def _apply_hit(self, user, target, dmg, eff, mid, move, hit_sub, quiet_eff=False):
        if not quiet_eff:
            if eff > 1:
                self.say('효과가 굉장했다!')
            elif 0 < eff < 1:
                self.say('효과가 별로인 듯하다...')
        if hit_sub:
            sub = target.volatiles['substitute']
            dealt = min(dmg, sub)
            target.volatiles['substitute'] = sub - dealt
            self.say(f'{target.name}의 대타가 공격을 대신 받았다! ({dealt})')
            if target.volatiles['substitute'] <= 0:
                del target.volatiles['substitute']
                self.say(f'{target.name}의 대타는 사라져 버렸다...')
            return dealt
        if target.item and self._resist_berry(target.item) == self._move_type(user, mid, move) and \
                (eff > 1 or target.item == 'chilanberry'):
            self.say(f'{josa(target.name, "은/는")} {josa(self.dex.name_item(target.item), "으로/로")} 데미지를 줄였다!')
            self._lose_item(target)
        if target.ability == 'disguise' and not getattr(target, 'disguise_broken', False) and \
                user.ability not in MOLD and target.species.startswith('mimikyu'):
            target.disguise_broken = True
            self.say(f'{target.name}의 탈이 대신 공격을 받았다!')
            target._apply_species('mimikyubusted') if 'mimikyubusted' in self.dex.species else None
            target.name = self.dex.name_species('mimikyu')
            target.hp = max(0, target.hp - target.maxhp // 8)
            self.say(f'{target.name}의 탈이 벗겨졌다! (남은 HP {target.hp}/{target.maxhp})')
            if target.fainted:
                self.say(f'{josa(target.name, "은/는")} 쓰러졌다!')
                self._on_faint(target, user)
            return 0
        hold = None
        if dmg >= target.hp and 'endure' in target.volatiles:
            dmg = target.hp - 1
            hold = f'{josa(target.name, "은/는")} 공격을 버텼다!'
        elif dmg >= target.hp and target.hp == target.maxhp:
            if target.has_item('focussash'):
                dmg = target.hp - 1
                self._lose_item(target)
                hold = f'{josa(target.name, "은/는")} 기합의띠로 버텼다!'
            elif target.ability == 'sturdy' and user.ability not in MOLD:
                dmg = target.hp - 1
                hold = f'{josa(target.name, "은/는")} 옹골참으로 버텼다!'
        if hold is None and dmg >= target.hp and target.has_item('focusband') and self.rng.random() < 0.1:
            dmg = target.hp - 1
            hold = f'{josa(target.name, "은/는")} 기합의머리띠로 버텼다!'
        dmg = min(dmg, target.hp)
        pct = 100.0 * dmg / target.maxhp
        hp_before = target.hp
        target.hp -= dmg
        if target.ability == 'emergencyexit' and hp_before * 2 >= target.maxhp > target.hp * 2 and target.hp > 0:
            target.volatiles['emergencyexit'] = True
        if user is not target:
            target.last_hit = {'dmg': dmg, 'cat': move['category'], 'turn': self.turn}
            target.times_hit += 1
        self.say(f'{target.name}의 체력이 {dmg}({pct:.0f}%) 감소했다. (남은 HP {target.hp}/{target.maxhp}, {target.hp_pct:.0f}%)')
        if hold:
            self.say(hold)
        if target.fainted:
            self.say(f'{josa(target.name, "은/는")} 쓰러졌다!')
            self._on_faint(target, user)
        else:
            self._check_berry(target)
        return dmg

    def _on_faint(self, mon, attacker):
        self.sides[self.side_of(mon)].fainted_count += 1
        if attacker is not None and 'destinybond' in mon.volatiles and not attacker.fainted:
            attacker.hp = 0
            self.say(f'{josa(mon.name, "은/는")} {josa(attacker.name, "을/를")} 길동무로 삼았다!')
            self.say(f'{josa(attacker.name, "은/는")} 쓰러졌다!')
            self._on_faint(attacker, None)

    def _after_hit(self, i, user, target, mid, move, total, hit_sub):
        flags = move.get('flags', {})
        contact = flags.get('contact')
        foe_side = self.foe(i)
        if move.get('drain') and not user.fainted:
            n, d = move['drain']
            amt = max(1, _modify(total, 4096 * n // d))
            if user.has_item('bigroot'):
                amt = _modify(amt, 5324)
            self._heal(user, amt)
        if user.has_item('shellbell') and not user.fainted and total > 0:
            self._heal(user, max(1, total // 8))
        if target.fainted and user.ability == 'moxie' and not user.fainted:
            self._boost(user, {'atk': 1})
        if not hit_sub and not target.fainted:
            if target.ability == 'stamina':
                self._boost(target, {'def': 1})
            if target.ability == 'weakarmor' and move['category'] == 'Physical':
                self._boost(target, {'def': -1, 'spe': 2})
            if target.ability == 'toxicdebris' and move['category'] == 'Physical':
                us = self.sides[i]
                if us.conditions.get('toxicspikes', 0) < 2:
                    us.conditions['toxicspikes'] = us.conditions.get('toxicspikes', 0) + 1
                    self.say(f'{self.sides[i].name}의 발밑에 독압정이 뿌려졌다!')
            if target.ability == 'cursedbody' and self.rng.random() < 0.3 and 'disable' not in user.volatiles \
                    and not user.fainted:
                user.volatiles['disable'] = {'move': mid, 'turns': 4}
                self.say(f'{target.name}의 저주받은바디! {user.name}의 {josa(self.dex.name_move(mid), "을/를")} 사슬로 묶었다!')
        if move.get('recoil') and not user.fainted and user.ability not in ('rockhead', 'magicguard'):
            n, d = move['recoil']
            self._damage(user, max(1, _modify(total, 4096 * n // d)), f'{josa(user.name, "은/는")} 반동으로 데미지를 입었다')
        if mid == 'struggle':
            self._damage(user, max(1, user.maxhp // 4), f'{josa(user.name, "은/는")} 반동으로 데미지를 입었다', direct=True)
        if mid == 'steelbeam' and not user.fainted:
            self._damage(user, (user.maxhp + 1) // 2, f'{josa(user.name, "은/는")} 몸을 깎아 공격했다', direct=True)
        if move.get('selfdestruct') and not user.fainted:
            user.hp = 0
            self.say(f'{josa(user.name, "은/는")} 쓰러졌다!')
            self._on_faint(user, None)
        if move.get('self', {}).get('volatileStatus') == 'mustrecharge' and not user.fainted:
            user.volatiles['mustrecharge'] = True
        if mid == 'glaiverush':
            user.volatiles['glaiverush'] = True
        if contact and not user.fainted and not hit_sub and not user.has_item('protectivepads'):
            if target.ability in ('roughskin', 'ironbarbs'):
                self._reveal_ability(target)
                self._damage(user, max(1, user.maxhp // 8), f'{target.name}의 {self.dex.name_ability(target.ability)}')
            if target.has_item('rockyhelmet') and not user.fainted:
                target.revealed_item = True
                self._damage(user, max(1, user.maxhp // 6), '울퉁불퉁멧')
            cs = {'flamebody': 'brn', 'static': 'par', 'poisonpoint': 'psn'}.get(target.ability)
            if cs and not user.fainted and self.rng.random() < 0.3:
                self._try_status(user, cs, target)
            if target.ability in ('gooey', 'tanglinghair') and not user.fainted:
                self._boost(user, {'spe': -1}, source_foe=True)
            if target.ability == 'pickpocket' and not target.item and user.item and not user.item_locked() \
                    and not target.fainted and not user.fainted:
                target.item = user.item
                self._lose_item(user, eaten=False)
                self.say(f'{josa(target.name, "은/는")} {user.name}의 {josa(self.dex.name_item(target.item), "을/를")} 훔쳤다!')
        if contact and not hit_sub and user.ability == 'poisontouch' and not target.fainted and self.rng.random() < 0.3:
            self._try_status(target, 'psn', user)
        if user.has_item('lifeorb') and not user.fainted and user.ability != 'magicguard' and \
                not (user.ability == 'sheerforce' and (move.get('secondary') or move.get('secondaries'))):
            user.revealed_item = True
            self._damage(user, max(1, user.maxhp // 10), f'{josa(user.name, "은/는")} 생명이 조금 깎였다')
        if move.get('self', {}).get('boosts') and not user.fainted:
            self._boost(user, move['self']['boosts'])
        if mid == 'scaleshot' and not user.fainted:
            self._boost(user, {'def': -1, 'spe': 1})
        if mid == 'ceaselessedge' and foe_side.conditions.get('spikes', 0) < 3:
            foe_side.conditions['spikes'] = foe_side.conditions.get('spikes', 0) + 1
            self.say(f'{foe_side.name}의 발밑에 압정이 뿌려졌다!')
        if mid == 'stoneaxe' and 'stealthrock' not in foe_side.conditions:
            foe_side.conditions['stealthrock'] = True
            self.say(f'{foe_side.name}의 주변에 뾰족한 바위가 떠다니기 시작했다!')
        if mid in ('rapidspin', 'mortalspin') and not user.fainted:
            side = self.sides[i]
            for c in ('stealthrock', 'spikes', 'toxicspikes', 'stickyweb'):
                if side.conditions.pop(c, None) is not None:
                    self.say(f'{side.name} 쪽의 설치물이 사라졌다!')
            user.volatiles.pop('leechseed', None)
            if mid == 'rapidspin':
                self._boost(user, {'spe': 1})
        if mid == 'icespinner' and self.terrain:
            self.terrain = None
            self.say('필드가 사라졌다.')
        if mid == 'doubleshock':
            user.types = [t for t in user.types if t != 'Electric'] or ['Normal']
            self.say(f'{josa(user.name, "은/는")} 전기를 모두 써 버렸다!')
        if mid == 'knockoff' and target.item and not target.fainted and not target.item_locked() and not hit_sub:
            self.say(f'{josa(user.name, "은/는")} {target.name}의 {josa(self.dex.name_item(target.item), "을/를")} 떨궜다!')
            self._lose_item(target, eaten=False)
            target.choice_lock = None
        if mid == 'sparklingaria' and target.status == 'brn' and not target.fainted:
            target.status = None
            self.say(f'{target.name}의 화상이 나았다!')
        if mid == 'throatchop' and not target.fainted and not hit_sub:
            target.volatiles['throatchop'] = 2
        if mid == 'psychicnoise' and not target.fainted and not hit_sub and 'healblock' not in target.volatiles:
            target.volatiles['healblock'] = 2
            self.say(f'{josa(target.name, "은/는")} 회복봉인 상태가 되었다!')
        if mid == 'smackdown' and not target.fainted and not hit_sub and not target.grounded():
            target.volatiles['smackdown'] = True
            target.volatiles.pop('semiinvuln', None)
            self.say(f'{josa(target.name, "은/는")} 땅으로 떨어졌다!')
        if mid in ('bugbite', 'pluck') and target.item and target.item.endswith('berry') and not hit_sub:
            berry = target.item
            self._lose_item(target, eaten=False)
            self.say(f'{josa(user.name, "은/는")} {target.name}의 {josa(self.dex.name_item(berry), "을/를")} 먹었다!')
            if berry == 'sitrusberry':
                self._heal(user, user.maxhp // 4)
        if mid in TRAP_MOVES and not target.fainted and not hit_sub and 'partiallytrapped' not in target.volatiles:
            turns = 7 if user.has_item('gripclaw') else self.rng.choice([4, 5])
            target.volatiles['partiallytrapped'] = {'turns': turns, 'frac': 6 if user.has_item('bindingband') else 8,
                                                     'name': self.dex.name_move(mid)}
            self.say(f'{josa(target.name, "은/는")} {josa(self.dex.name_move(mid), "에/에")} 휘말렸다!'
                     .replace('에에', '에'))
        if mid == 'direclaw' and not target.fainted and not hit_sub and self.rng.random() < 0.5:
            self._try_status(target, self.rng.choice(['psn', 'par', 'slp']), user)
        if mid == 'alluringvoice' and not target.fainted and not hit_sub and target.boosted_turn == self.turn:
            self._confuse(target)
        if move.get('forceSwitch') and not target.fainted and not hit_sub and target.ability != 'suctioncups' \
                and not user.fainted:
            self._drag(1 - i)
            return
        if user.has_item('kingsrock') and not hit_sub and not target.fainted and (1 - i) not in self._acted and \
                not any(sc and sc.get('volatileStatus') == 'flinch' for sc in
                        (move.get('secondaries') or [move.get('secondary')])) and self.rng.random() < 0.1:
            target.volatiles['flinch'] = True
        # 레드카드 / 탈출버튼 / 위기회피
        if not hit_sub and not target.fainted:
            if target.has_item('redcard') and not user.fainted and self.sides[i].bench():
                self._lose_item(target, eaten=False)
                self.say(f'{josa(target.name, "은/는")} 레드카드를 들이댔다!')
                self._drag(i)
                return
            if target.has_item('ejectbutton') and self.foe(i).bench():
                self._lose_item(target, eaten=False)
                self.say(f'{josa(target.name, "은/는")} 탈출버튼으로 돌아간다!')
                self._pivot(1 - i)
                return
            if target.volatiles.pop('emergencyexit', None) and self.foe(i).bench():
                self.say(f'{target.name}의 위기회피!')
                self._pivot(1 - i)
                return
        if user.ability == 'sheerforce':
            return
        secs = move.get('secondaries') or ([move['secondary']] if move.get('secondary') else [])
        mult = 2 if user.ability == 'serenegrace' else 1
        for sec in secs:
            if not sec:
                continue
            if self.rng.random() * 100 >= sec.get('chance', 100) * mult:
                continue
            if sec.get('self', {}).get('boosts') and not user.fainted:
                self._boost(user, sec['self']['boosts'])
            if target.fainted or hit_sub or target.ability == 'shielddust' or target.has_item('covertcloak'):
                continue
            if sec.get('status'):
                self._try_status(target, sec['status'], user)
            if sec.get('boosts'):
                self._boost(target, sec['boosts'], source_foe=True)
            if sec.get('volatileStatus') == 'flinch' and target.ability != 'innerfocus' and (1 - i) not in self._acted:
                target.volatiles['flinch'] = True
            if sec.get('volatileStatus') == 'confusion':
                self._confuse(target)

    # ------------------------------------------------------------------ 효과 헬퍼
    def _damage(self, mon, amt, reason, direct=False):
        if mon.fainted:
            return
        if mon.ability == 'magicguard' and not direct:
            return
        amt = max(0, min(amt, mon.hp))
        mon.hp -= amt
        self.say(f'{reason}! ({amt}, {100.0 * amt / mon.maxhp:.0f}%) 남은 HP {mon.hp}/{mon.maxhp}')
        if mon.fainted:
            self.say(f'{josa(mon.name, "은/는")} 쓰러졌다!')
            self._on_faint(mon, None)
        else:
            self._check_berry(mon)

    def _heal(self, mon, amt):
        amt = min(amt, mon.maxhp - mon.hp)
        if amt <= 0 or mon.fainted or 'healblock' in mon.volatiles:
            return
        mon.hp += amt
        self.say(f'{josa(mon.name, "은/는")} 체력을 {amt} 회복했다. (HP {mon.hp}/{mon.maxhp})')

    def _check_berry(self, mon):
        if mon.has_item('oranberry') and mon.hp <= mon.maxhp // 2:
            self.say(f'{josa(mon.name, "은/는")} 오랭열매를 먹었다!')
            self._lose_item(mon)
            self._heal(mon, 10)
        if mon.has_item('sitrusberry') and mon.hp <= mon.maxhp // 2:
            self._lose_item(mon)
            self.say(f'{josa(mon.name, "은/는")} 자뭉열매를 먹었다!')
            self._heal(mon, mon.maxhp // 4)

    def _boost(self, mon, boosts, source_foe=False):
        self._boost_inner(mon, boosts, source_foe)
        if not mon.fainted:
            self._check_white_herb(mon)

    def _boost_inner(self, mon, boosts, source_foe=False):
        if mon.fainted:
            return
        if source_foe and 'substitute' in mon.volatiles:
            return
        if mon.ability == 'contrary':
            boosts = {k: -v for k, v in boosts.items()}
        for stat, n in boosts.items():
            if source_foe and n < 0 and (mon.ability in ('clearbody', 'whitesmoke', 'fullmetalbody')
                                         or mon.has_item('clearamulet')):
                self.say(f'{mon.name}의 능력은 떨어지지 않는다!')
                continue
            if source_foe and n < 0 and mon.ability == 'mirrorarmor':
                self.say(f'{mon.name}의 미러아머!')
                continue
            old = mon.boosts[stat]
            new = max(-6, min(6, old + n))
            mon.boosts[stat] = new
            if new > old:
                mon.boosted_turn = self.turn
            name = BOOST_KO[stat]
            if new == old:
                self.say(f'{mon.name}의 {josa(name, "은/는")} 더 이상 {"오르지" if n > 0 else "떨어지지"} 않는다!')
            else:
                deg = {1: '', 2: '크게 ', 3: '매우 크게 '}[min(3, abs(new - old))]
                self.say(f'{mon.name}의 {josa(name, "이/가")} {deg}{"올라갔다" if n > 0 else "떨어졌다"}! ({new:+d})')
            if source_foe and n < 0 and new != old:
                if mon.has_item('whiteherb'):
                    pass
                if mon.ability == 'defiant':
                    self._boost(mon, {'atk': 2})
                elif mon.ability == 'competitive':
                    self._boost(mon, {'spa': 2})

    def _check_white_herb(self, mon):
        if mon.has_item('whiteherb') and any(v < 0 for v in mon.boosts.values()):
            for k, v in mon.boosts.items():
                if v < 0:
                    mon.boosts[k] = 0
            self.say(f'{josa(mon.name, "은/는")} 하양허브로 능력 변화를 원래대로 되돌렸다!')
            self._lose_item(mon)

    def _check_mental_herb(self, mon):
        if mon.has_item('mentalherb') and any(k in mon.volatiles for k in ('taunt', 'encore', 'disable')):
            for k in ('taunt', 'encore', 'disable'):
                mon.volatiles.pop(k, None)
            self.say(f'{josa(mon.name, "은/는")} 멘탈허브로 정신을 차렸다!')
            self._lose_item(mon)

    def _status_blocked_by_terrain(self, mon, status):
        if not mon.grounded():
            return False
        return self.terrain == 'misty' or (self.terrain == 'electric' and status == 'slp')

    def _try_status(self, mon, status, source, from_move=None):
        if mon.fainted:
            return False
        if mon.status:
            if from_move:
                self.say('하지만 실패했다!')
            return False
        if source is not None and source is not mon and 'substitute' in mon.volatiles:
            if from_move:
                self.say('하지만 실패했다!')
            return False
        t = mon.types
        immune = (status in ('psn', 'tox') and ('Poison' in t or 'Steel' in t) and
                  not (source is not None and source.ability == 'corrosion')) or \
                 (status == 'brn' and 'Fire' in t) or (status == 'par' and 'Electric' in t) or \
                 (status == 'frz' and 'Ice' in t) or (status == 'frz' and self.weather == 'sun')
        if from_move and from_move.get('type') == 'Electric' and status == 'par' and 'Ground' in t:
            immune = True
        if from_move and from_move.get('flags', {}).get('powder') and \
                ('Grass' in t or mon.has_item('safetygoggles') or mon.ability == 'overcoat'):
            immune = True
        if self._status_blocked_by_terrain(mon, status):
            if from_move:
                self.say(f'{josa(mon.name, "은/는")} 필드에 보호받고 있다!')
            return False
        abil_immune = {'insomnia': 'slp', 'vitalspirit': 'slp', 'sweetveil': 'slp', 'limber': 'par',
                       'waterveil': 'brn', 'waterbubble': 'brn', 'immunity': 'psn', 'pastelveil': 'psn',
                       'magmaarmor': 'frz', 'thermalexchange': 'brn'}
        if abil_immune.get(mon.ability) == status or (status == 'tox' and mon.ability in ('immunity', 'pastelveil')) \
                or mon.ability in ('purifyingsalt', 'comatose'):
            immune = True
        if immune:
            if from_move:
                self.say(f'{mon.name}에게는 효과가 없는 것 같다...')
            return False
        if mon.has_item('lumberry'):
            self._lose_item(mon)
            self.say(f'{josa(mon.name, "은/는")} 리샘열매로 {josa(STATUS_KO[status], "을/를")} 막았다!')
            return True
        mon.status = status
        if status == 'slp':
            mon.status_turns = self.rng.choice(self.rules.sleep_sample) + 1  # 행동 시도 시 1 감소
        elif status in ('tox', 'frz'):
            mon.status_turns = 0
        msg = {'brn': '화상을 입었다', 'par': '마비되어 기술이 나오기 어려워졌다', 'psn': '독에 걸렸다',
               'tox': '맹독을 입었다', 'slp': '잠들어 버렸다', 'frz': '얼어붙었다'}[status]
        self.say(f'{josa(mon.name, "은/는")} {msg}!')
        if mon.item in CURE_BERRIES and status in CURE_BERRIES[mon.item] and mon.item != 'lumberry':
            self.say(f'{josa(mon.name, "은/는")} {josa(self.dex.name_item(mon.item), "으로/로")} {josa(STATUS_KO[status], "을/를")} 고쳤다!')
            mon.status = None
            self._lose_item(mon)
            return True
        if mon.ability == 'synchronize' and source is not None and source is not mon and status != 'slp':
            self._try_status(source, status, None)
        return True

    def _confuse(self, mon, announce_fail=False, fatigue=False):
        if mon.fainted:
            return
        if 'confusion' in mon.volatiles or mon.ability == 'owntempo' or \
                (not fatigue and 'substitute' in mon.volatiles) or (self.terrain == 'misty' and mon.grounded()):
            if announce_fail:
                self.say('하지만 실패했다!')
            return
        mon.volatiles['confusion'] = self.rng.randint(2, 5) + 1
        self.say(f'{josa(mon.name, "은/는")} 혼란에 빠졌다!')
        if mon.has_item('persimberry'):
            self._lose_item(mon)
            del mon.volatiles['confusion']
            self.say(f'{josa(mon.name, "은/는")} 시몬열매로 혼란이 풀렸다!')

    def _reveal_ability(self, mon):
        mon.revealed_ability = True

    def _lose_item(self, mon, eaten=None):
        item = mon.item
        if not item:
            return
        mon.item = None
        mon.choice_lock = None
        if mon.ability == 'unburden':
            mon.volatiles['unburden'] = True
        if (eaten if eaten is not None else item.endswith('berry')) and item.endswith('berry') \
                and mon.ability == 'cheekpouch' and not mon.fainted:
            self._heal(mon, mon.maxhp // 3)

    def _transform(self, mon, target):
        mon._orig_moves = mon.moves
        mon.transformed = True
        mon.stats = dict(target.stats, hp=mon.stats['hp'])
        mon.types = list(target.types)
        mon.ability = target.ability
        mon.boosts = dict(target.boosts)
        mon.moves = [[m, 5] for m, _ in target.moves]
        self.say(f'{josa(mon.name, "은/는")} {josa(target.name, "으로/로")} 변신했다!')

    def _set_weather(self, w, source=None):
        if self.weather == w:
            return False
        self.weather = w
        self.weather_turns = 8 if source is not None and source.has_item(WEATHER_ROCKS[w]) else 5
        self.say(WEATHER_KO[w] + '!')
        return True

    def _set_terrain(self, t, source=None, quiet_fail=False):
        if self.terrain == t:
            return False if quiet_fail else self._fail()
        self.terrain = t
        self.terrain_turns = 8 if source is not None and source.has_item('terrainextender') else 5
        self._ok(f'발밑에 {josa(TERRAIN_KO[t], "이/가")} 펼쳐졌다!')
        for sd in self.sides:
            if sd.active and not sd.active.fainted:
                self._check_seed(sd.active)
        return True

    def _check_seed(self, mon):
        sd = SEEDS.get(mon.item)
        if sd and self.terrain == sd[0]:
            self.say(f'{josa(mon.name, "은/는")} {josa(self.dex.name_item(mon.item), "을/를")} 사용했다!')
            self._lose_item(mon)
            self._boost(mon, {sd[1]: 1})

    # ------------------------------------------------------------------ 턴 종료
    def _end_of_turn(self):
        if self.weather:
            self.weather_turns -= 1
            if self.weather_turns <= 0:
                self.say('날씨가 원래대로 돌아왔다.')
                self.weather = None
        order = self._speed_order([0, 1])
        for i in order:
            mon = self.sides[i].active
            if not mon.fainted and self.weather == 'sand' and not set(mon.types) & {'Rock', 'Ground', 'Steel'} and \
                    mon.ability not in ('sandveil', 'sandrush', 'sandforce', 'overcoat') and \
                    not mon.has_item('safetygoggles'):
                self._damage(mon, max(1, mon.maxhp // 16), f'모래바람이 {josa(mon.name, "을/를")} 덮쳤다')
        for side in self.sides:
            w = side.conditions.get('wish')
            if w:
                w['turns'] -= 1
                if w['turns'] <= 0:
                    del side.conditions['wish']
                    m = side.active
                    if m and not m.fainted and m.hp < m.maxhp:
                        self.say(f'{w["by"]}의 희망사항이 이루어졌다!')
                        self._heal(m, w['hp'])
        for i in order:
            mon = self.sides[i].active
            foe = self.foe(i).active
            if mon.fainted:
                continue
            if self.terrain == 'grassy' and mon.grounded() and mon.hp < mon.maxhp:
                self.say(f'{josa(mon.name, "은/는")} 그래스필드로 회복했다.')
                self._heal(mon, max(1, mon.maxhp // 16))
            if mon.has_item('leftovers') or (mon.has_item('blacksludge') and 'Poison' in mon.types):
                if mon.hp < mon.maxhp:
                    mon.revealed_item = True
                    self.say(f'{josa(mon.name, "은/는")} {josa(self.dex.name_item(mon.item), "으로/로")} 조금 회복했다.')
                    self._heal(mon, max(1, mon.maxhp // 16))
            elif mon.has_item('blacksludge'):
                self._damage(mon, max(1, mon.maxhp // 8), f'{josa(mon.name, "은/는")} 검은진흙으로 데미지를 입었다')
            if mon.fainted:
                continue
            if 'leechseed' in mon.volatiles and foe and not foe.fainted and mon.ability != 'magicguard':
                amt = min(mon.hp, max(1, mon.maxhp // 8))
                self._damage(mon, amt, f'씨뿌리기가 {mon.name}의 체력을 빼앗는다')
                self._heal(foe, amt)
            if mon.fainted:
                continue
            if mon.status == 'brn':
                self._damage(mon, max(1, mon.maxhp // 16), f'{josa(mon.name, "은/는")} 화상 데미지를 입었다')
            elif mon.status in ('psn', 'tox'):
                if mon.status == 'tox':
                    mon.status_turns = min(15, mon.status_turns + 1)
                if mon.ability == 'poisonheal':
                    self._heal(mon, max(1, mon.maxhp // 8))
                elif mon.status == 'psn':
                    self._damage(mon, max(1, mon.maxhp // 8), f'{josa(mon.name, "은/는")} 독 데미지를 입었다')
                else:
                    self._damage(mon, max(1, mon.maxhp * mon.status_turns // 16),
                                 f'{josa(mon.name, "은/는")} 맹독 데미지를 입었다')
            if mon.fainted:
                continue
            if 'curse' in mon.volatiles:
                self._damage(mon, max(1, mon.maxhp // 4), f'{josa(mon.name, "은/는")} 저주를 받고 있다')
            if mon.fainted:
                continue
            pt = mon.volatiles.get('partiallytrapped')
            if pt:
                pt['turns'] -= 1
                if pt['turns'] <= 0 or not foe or foe.fainted:
                    del mon.volatiles['partiallytrapped']
                    self.say(f'{josa(mon.name, "은/는")} {pt["name"]}에서 벗어났다!')
                else:
                    self._damage(mon, max(1, mon.maxhp // pt['frac']), f'{josa(mon.name, "은/는")} {pt["name"]}의 데미지를 입었다')
            if mon.fainted:
                continue
            v = mon.volatiles
            if 'disable' in v:
                v['disable']['turns'] -= 1
                if v['disable']['turns'] <= 0:
                    del v['disable']
                    self.say(f'{mon.name}의 사슬묶기가 풀렸다.')
            if 'healblock' in v:
                v['healblock'] -= 1
                if v['healblock'] <= 0:
                    del v['healblock']
                    self.say(f'{mon.name}의 회복봉인이 풀렸다.')
            for key, msg in (('taunt', '도발이 풀렸다'), ('throatchop', '소리를 낼 수 있게 되었다')):
                if key in v:
                    v[key] -= 1
                    if v[key] <= 0:
                        del v[key]
                        self.say(f'{mon.name}의 {msg}.')
            if 'encore' in v:
                v['encore']['turns'] -= 1
                s2 = mon.slot_of(v['encore']['move'])
                if v['encore']['turns'] <= 0 or s2 is None or mon.moves[s2][1] <= 0:
                    del v['encore']
                    self.say(f'{mon.name}의 앙코르 상태가 풀렸다.')
            if 'yawn' in v:
                v['yawn'] -= 1
                if v['yawn'] <= 0:
                    del v['yawn']
                    self._try_status(mon, 'slp', None)
            if mon.has_item('flameorb') and not mon.status:
                self._try_status(mon, 'brn', None)
            if mon.has_item('toxicorb') and not mon.status:
                self._try_status(mon, 'tox', None)
            if mon.ability == 'speedboost' and mon.active_turns > 0 and not mon.fainted:
                self._boost(mon, {'spe': 1})
        for side in self.sides:
            for c, ko in (('reflect', '리플렉터'), ('lightscreen', '빛의장막'), ('auroraveil', '오로라베일'),
                          ('tailwind', '순풍')):
                if side.conditions.get(c):
                    side.conditions[c] -= 1
                    if side.conditions[c] <= 0:
                        del side.conditions[c]
                        self.say(f'{side.name} 쪽의 {josa(ko, "이/가")} 사라졌다.')
        if self.trickroom:
            self.trickroom -= 1
            if self.trickroom <= 0:
                self.say('뒤틀린 시공이 원래대로 돌아왔다!')
        if self.terrain:
            self.terrain_turns -= 1
            if self.terrain_turns <= 0:
                self.say(f'{josa(TERRAIN_KO[self.terrain], "이/가")} 사라졌다.')
                self.terrain = None
        for i in order:
            m = self.sides[i].active
            if not m.fainted and 'perishsong' in m.volatiles:
                m.volatiles['perishsong'] -= 1
                c = m.volatiles['perishsong']
                self.say(f'{m.name}의 멸망 카운트가 {c}이(가) 되었다!')
                if c <= 0:
                    m.hp = 0
                    self.say(f'{josa(m.name, "은/는")} 쓰러졌다!')
                    self._on_faint(m, None)
        for side in self.sides:
            m = side.active
            m.volatiles.pop('protect', None)
            m.volatiles.pop('endure', None)
            if 'roost' in m.volatiles:
                m.types = m.volatiles.pop('roost')

    # ------------------------------------------------------------------ 종료 판정
    def _side_lost(self, i):
        return not self.sides[i].alive()

    def _check_end(self):
        if self.ended:
            return
        l0, l1 = self._side_lost(0), self._side_lost(1)
        if l0 or l1:
            self.ended = True
            self.winner = None if (l0 and l1) else (1 if l0 else 0)
            self._announce()

    def _timeout(self):
        self.ended = True
        self.say(f'\n턴 상한({self.rules.turn_limit}) 도달 - 시간 초과.')
        if self.rules.timeout_result == 'judge':
            def score(s):
                return len(s.alive()), sum(m.hp / m.maxhp for m in s.mons)
            a, b = score(self.sides[0]), score(self.sides[1])
            self.winner = 0 if a > b else 1 if b > a else None
        else:
            self.winner = None
        self._announce()

    def _announce(self):
        if self.winner is None:
            self.say('\n무승부!')
        else:
            self.say(f'\n{self.sides[self.winner].name}의 승리! (턴 {self.turn})')

    # ------------------------------------------------------------------ 관측 (AI 용, 정보 은닉)
    def observe(self, side_idx) -> dict:
        """side_idx 시점에서 볼 수 있는 정보만 담은 dict."""
        me, foe = self.sides[side_idx], self.foe(side_idx)

        def vol(m: Mon):
            out = {}
            for k, v in m.volatiles.items():
                if k == 'encore':
                    out[k] = v['move']
                elif isinstance(v, (bool, int, str)) and k != 'substitute':
                    out[k] = v
                else:
                    out[k] = True
            return out

        def own(m: Mon):
            return {'species': m.species, 'hp': m.hp, 'maxhp': m.maxhp, 'status': m.status,
                    'boosts': dict(m.boosts), 'item': m.item, 'ability': m.ability, 'mega': m.mega,
                    'moves': [tuple(x) for x in m.moves], 'stats': dict(m.stats), 'types': list(m.types),
                    'volatiles': vol(m)}

        def pub(m: Mon):
            return {'species': m.species, 'hp_pct': round(m.hp_pct, 1), 'status': m.status,
                    'boosts': dict(m.boosts), 'mega': m.mega, 'types': list(m.types),
                    'moves': sorted(m.revealed_moves),
                    'item': m.item if m.revealed_item else None,
                    'ability': m.ability if m.revealed_ability else None, 'volatiles': vol(m)}

        def conds(s):
            return {k: (v if isinstance(v, (int, bool)) else True) for k, v in s.conditions.items()}

        return {
            'turn': self.turn, 'weather': self.weather, 'terrain': self.terrain, 'trickroom': self.trickroom,
            'me': {'active': me.mons.index(me.active) if me.active else None,
                   'mons': [own(m) for m in me.mons], 'conditions': conds(me), 'mega_used': me.mega_used},
            'foe': {'preview': [p.species for p in foe.team], 'active': pub(foe.active) if foe.active else None,
                    'seen': [pub(m) for m in foe.mons if m.seen], 'remaining': len(foe.alive()),
                    'conditions': conds(foe), 'mega_used': foe.mega_used},
        }
