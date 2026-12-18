"""시뮬레이터(pokesim) 연결부. 엔진이 바뀌면 주로 이 파일만 손보면 된다.

- pokesim 위치 찾기
- 배틀 상태의 빠른 복사 (탐색에서 "이렇게 하면 어떻게 될까"를 시험할 때 사용)
"""
import os
import sys

from .config import ROOT

for _p in (ROOT, os.path.join(ROOT, 'pokesim')):
    if os.path.exists(os.path.join(_p, 'pokesim', 'battle.py')):
        if _p not in sys.path:
            sys.path.insert(0, _p)
        break
else:
    raise ImportError('pokesim 시뮬레이터를 찾을 수 없어요. 저장소 루트에 pokesim/ 폴더가 있어야 해요.')

import pokesim.battle as _bt                                    # noqa: E402
from pokesim.battle import CHOICE_ITEMS, Action, Battle, Mon, Side, move_supported  # noqa: E402,F401
from pokesim.dex import get_dex, to_id                          # noqa: E402,F401
from pokesim.rules import CHAMPIONS_MD                          # noqa: E402,F401
from pokesim.team import PokemonSet, calc_stats             # noqa: E402,F401

# 배틀 중 절대 바뀌지 않아 복사하지 않고 공유하는 속성
_SHARED = {'data', 'stats', 'set', 'rules', 'dex', 'team', 'player', 'picks', 'name'}
_CONTAINERS = (dict, list, set)


def _copy_value(v):
    t = type(v)
    if t is dict:
        return {k: (_copy_value(x) if type(x) in _CONTAINERS else x) for k, x in v.items()}
    if t is list:
        return [_copy_value(x) if type(x) in _CONTAINERS else x for x in v]
    if t is set:
        return set(v)
    return v


def clone_mon(m):
    n = Mon.__new__(Mon)
    d = m.__dict__.copy()
    for k, v in d.items():
        if type(v) in _CONTAINERS and k not in _SHARED:
            d[k] = _copy_value(v)
    n.__dict__ = d
    return n


class QuietBattle(Battle):
    """로그를 남기지 않는 탐색용 배틀."""

    def say(self, msg):
        pass


class ScriptedPlayer:
    """탐색용: 정해 둔 행동을 하고, 교체는 빠른 상성 점수로 고른다."""
    __slots__ = ('action', 'switch_fn')

    def __init__(self, switch_fn):
        self.action = None
        self.switch_fn = switch_fn

    def choose_action(self, battle, side):
        return self.action

    def choose_switch(self, battle, side):
        bench = battle.sides[side].bench()
        return bench[0] if len(bench) == 1 else self.switch_fn(battle, side, bench)


def clone_battle(b, rng, switch_fn):
    """배틀 전체 복사. rng 를 새로 주므로 실제 배틀의 앞으로의 난수를 엿볼 수 없다."""
    n = QuietBattle.__new__(QuietBattle)
    d = b.__dict__.copy()
    d['sides'] = None
    d['log'] = []
    d['events'] = []
    d['rng'] = rng
    d['verbose'] = False
    for k, v in d.items():
        if type(v) in _CONTAINERS and k not in _SHARED:
            d[k] = _copy_value(v)
    sides = []
    for s in b.sides:
        c = Side.__new__(Side)
        e = s.__dict__.copy()
        mons = [clone_mon(m) for m in s.mons]
        for k, v in e.items():
            if type(v) is Mon:
                e[k] = next((mons[j] for j, m in enumerate(s.mons) if m is v), v)
            elif type(v) in _CONTAINERS and k not in _SHARED and k != 'mons':
                e[k] = _copy_value(v)
        e['mons'] = mons
        e['player'] = ScriptedPlayer(switch_fn)
        c.__dict__ = e
        sides.append(c)
    d['sides'] = sides
    n.__dict__ = d
    return n


def set_key(p):
    """같은 세트인지 비교하기 위한 열쇠 (캐시용)."""
    k = p.__dict__.get('_key')
    if k is None:
        k = (p.species, tuple(p.moves), p.item, p.ability, p.nature, tuple(sorted(p.points.items())))
        p.__dict__['_key'] = k
    return k


def speed_up_worker():
    """학습용 프로세스에서만 호출: 로그 문장 만들기를 생략하고 우선순위를 낮춘다."""
    _bt.josa = lambda word, pair: word
    if os.name == 'nt':
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)  # 보통보다 낮음: PC 를 같이 쓸 수 있게
