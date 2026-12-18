"""배틀 상태 -> 신경망이 읽을 숫자.

포켓몬 한 마리마다 세 묶음을 만든다.
  tokens : 종족·특성·도구·기술 4개의 이름표 (신경망이 뜻을 배움)
  static : 실능치, 타입, 기술 위력처럼 배틀 중 거의 안 바뀌는 값
  dyn    : HP, 상태이상, 랭크, 상대 3마리와의 데미지/스피드 상성 등
순서는 [내 전투 중, 내 벤치1, 내 벤치2, 상대 전투 중, 상대 벤치1, 상대 벤치2].
"""
import zlib

import numpy as np

from .simlib import Battle, Mon, clone_mon, get_dex, set_key

VERSION = 1
N_TOKENS = 4096
TYPES = ('Normal', 'Fire', 'Water', 'Electric', 'Grass', 'Ice', 'Fighting', 'Poison', 'Ground', 'Flying', 'Psychic',
         'Bug', 'Rock', 'Ghost', 'Dragon', 'Dark', 'Steel', 'Fairy')
STATUS = ('brn', 'par', 'psn', 'tox', 'slp', 'frz')
BOOSTS = ('atk', 'def', 'spa', 'spd', 'spe', 'accuracy', 'evasion')
VOLATILES = ('taunt', 'substitute', 'encore', 'yawn', 'leechseed', 'destinybond', 'curse', 'disable', 'perishsong',
             'flashfire', 'mustrecharge', 'glaiverush', 'throatchop', 'healblock', 'partiallytrapped', 'confusion',
             'unburden', 'lockedmove', 'charging', 'protean')
WEATHER = ('sun', 'rain', 'sand', 'snow')
TERRAIN = ('electric', 'grassy', 'psychic', 'misty')
CONDITIONS = ('stealthrock', 'spikes', 'toxicspikes', 'stickyweb', 'tailwind', 'reflect', 'lightscreen', 'auroraveil',
              'wish', 'healingwish')
F_STATIC = 6 + 18 + 4 * 8
F_DYN = 8 + 6 + 2 + 7 + len(VOLATILES) + 4 + 4 + 3 * 4
F_GLOBAL = 4 + 1 + 4 + 1 + 1 + 1 + 2 * (len(CONDITIONS) + 2)
N_ACTIONS = 10          # 기술 0~3, 메가+기술 4~7, 벤치 교체 8~9


def token(kind, name):
    return zlib.crc32(f'{kind}:{name}'.encode()) % N_TOKENS if name else 0


_static_cache = {}
_dmg_cache = {}
_dummy = None


def mon_static(m):
    key = (set_key(m.set), m.species, m.ability, m.item, tuple(m.types))
    r = _static_cache.get(key)
    if r is None:
        dex = get_dex()
        v = [m.stats['hp'] / 200] + [m.stats[s] / 150 for s in ('atk', 'def', 'spa', 'spd', 'spe')]
        v += [1.0 if t in m.types else 0.0 for t in TYPES]
        toks = [token('s', m.species), token('a', m.ability), token('i', m.item)]
        for k in range(4):
            if k < len(m.moves):
                mid = m.moves[k][0]
                d = dex.moves[mid]
                acc = 1.0 if d['accuracy'] is True else d['accuracy'] / 100
                v += [d['basePower'] / 100, d['category'] == 'Physical', d['category'] == 'Special',
                      d['category'] == 'Status', d['priority'] / 3, acc, d['type'] in m.types, bool(d.get('selfSwitch'))]
                toks.append(token('m', mid))
            else:
                v += [0.0] * 8
                toks.append(0)
        r = (np.array(v, np.float32), np.array(toks, np.int32))
        _static_cache[key] = r
    return r


def _clean(m):
    c = clone_mon(m)
    c.reset_volatiles()
    c.status = None
    c.hp = c.maxhp
    return c


def base_damage(a, b):
    """a 가 b 에게 주는 기대 데미지 비율 (물리 최대, 특수 최대). 랭크·날씨 없는 기준으로 한 번만 계산해 둔다."""
    key = (set_key(a.set), a.species, a.ability, set_key(b.set), b.species, b.ability)
    r = _dmg_cache.get(key)
    if r is None:
        global _dummy
        if _dummy is None:
            _dummy = Battle([], [], None, None, rules=a.rules, seed=0, validate=False)
        x, y = _clean(a), _clean(b)
        x.item, y.item = a.set.item, b.set.item
        for side, m in zip(_dummy.sides, (x, y)):
            side.mons, side.active = [m], m
        phys = spec = 0.0
        for mid, _ in x.moves:
            d = _dummy.dex.moves[mid]
            if d['category'] == 'Status':
                continue
            lo, hi = _dummy.damage_range(x, y, mid)
            x.volatiles.clear()
            hits = d.get('multihit', 1)
            hits = 3.0 if isinstance(hits, list) else hits
            acc = 1.0 if d['accuracy'] is True else d['accuracy'] / 100
            f = min(2.0, (lo + hi) / 2 * hits * acc / y.maxhp)
            if d['category'] == 'Physical':
                phys = max(phys, f)
            else:
                spec = max(spec, f)
        r = (phys, spec)
        _dmg_cache[key] = r
    return r


def _mult(n):
    return (2 + n) / 2 if n >= 0 else 2 / (2 - n)


def damage_now(a, b):
    """현재 랭크·화상을 반영한 대략적인 기대 데미지 비율 (상대 최대 HP 기준)."""
    p, s = base_damage(a, b)
    x, y = a.boosts, b.boosts
    if x['atk'] or y['def']:
        p *= _mult(x['atk']) / _mult(y['def'])
    if x['spa'] or y['spd']:
        s *= _mult(x['spa']) / _mult(y['spd'])
    if a.status == 'brn' and a.ability != 'guts':
        p *= 0.5
    return min(2.0, max(p, s))


def ordered(side):
    """[전투 중, 나머지(선출 순서대로)]"""
    return [side.active] + [m for m in side.mons if m is not side.active]


def encode(battle, me):
    """(tokens[6,7], static[6,S], dyn[6,D], glob[G])"""
    sides = (battle.sides[me], battle.sides[1 - me])
    teams = [ordered(s) for s in sides]
    sp = [[battle._speed(m) for m in t] for t in teams]
    toks = np.zeros((6, 7), np.int32)
    stat = np.zeros((6, F_STATIC), np.float32)
    dyn = []
    for s in (0, 1):
        side, team, foes = sides[s], teams[s], teams[1 - s]
        can_mega = side.mega_used < battle.rules.megas
        for k in range(3):
            row = s * 3 + k
            if k >= len(team) or team[k].hp <= 0:
                dyn += [0.0] * F_DYN
                if k < len(team):
                    dyn[-F_DYN] = 1.0       # 자리에 있었지만 기절
                continue
            m = team[k]
            stat[row], toks[row] = mon_static(m)
            v = m.volatiles
            d = [1.0, 1.0, m.hp / m.maxhp, k == 0, m.mega, can_mega and m.can_mega() is not None,
                 m.active_turns == 0, m.protect_count / 2]
            d += [m.status == x for x in STATUS]
            d += [m.status_turns / 4 if m.status == 'tox' else 0.0, bool(getattr(m, 'disguise_broken', False))]
            d += [m.boosts[b] / 3 for b in BOOSTS]
            d += [x in v for x in VOLATILES]
            for j in range(4):
                d.append(j < len(m.moves) and m.choice_lock is not None and m.moves[j][0] == m.choice_lock)
            for j in range(4):
                d.append(j < len(m.moves) and m.moves[j][1] <= 0)
            for j in range(3):
                if j < len(foes) and foes[j].hp > 0:
                    f = foes[j]
                    out, inc = damage_now(m, f), damage_now(f, m)
                    diff = sp[s][k] - sp[1 - s][j]
                    if battle.trickroom:
                        diff = -diff
                    d += [out, min(1.0, out * f.maxhp / f.hp), min(1.0, inc * m.maxhp / m.hp),
                          1.0 if diff > 0 else -1.0 if diff < 0 else 0.0]
                else:
                    d += [0.0] * 4
            dyn += d
    g = [battle.weather == w for w in WEATHER] + [battle.weather_turns / 5 if battle.weather else 0.0]
    g += [battle.terrain == t for t in TERRAIN] + [battle.terrain_turns / 5 if battle.terrain else 0.0]
    g += [battle.trickroom / 5, battle.turn / 40]
    for s in sides:
        for c in CONDITIONS:
            x = s.conditions.get(c, 0)
            g.append(1.0 if x is True or isinstance(x, dict) else x / 3)
        g += [s.mega_used, len(s.alive()) / 3]
    return toks, stat, np.array(dyn, np.float32).reshape(6, F_DYN), np.array(g, np.float32)


def action_index(battle, side, a):
    if a.kind == 'move':
        return max(0, a.index) + (4 if a.mega else 0)
    return 8 + [m for m in battle.sides[side].mons if m is not battle.sides[side].active].index(
        battle.sides[side].mons[a.index])


# ---------------------------------------------------------------- 선출 화면용 (아직 배틀이 없을 때)
class PreviewEncoder:
    """6마리 vs 6마리에서 선출 조합들을 한꺼번에 숫자로 바꾼다. encode() 와 같은 형식."""

    def __init__(self, team_a, team_b, rules):
        self.teams = [[Mon(p, rules) for p in t] for t in (team_a, team_b)]
        b = Battle([], [], None, None, rules=rules, seed=0, validate=False)
        for s, t in zip(b.sides, self.teams):
            s.mons = t
        self.speed = [[b._speed(m) for m in t] for t in self.teams]
        self.toks = [np.stack([mon_static(m)[1] for m in t]) for t in self.teams]
        self.stat = [np.stack([mon_static(m)[0] for m in t]) for t in self.teams]
        self.can_mega = [[m.can_mega() is not None and rules.megas > 0 for m in t] for t in self.teams]
        self.mu = []
        for s in (0, 1):
            x, y = self.teams[s], self.teams[1 - s]
            mu = np.zeros((len(x), len(y), 4), np.float32)
            for i, m in enumerate(x):
                for j, f in enumerate(y):
                    out, inc = damage_now(m, f), damage_now(f, m)
                    d = self.speed[s][i] - self.speed[1 - s][j]
                    mu[i, j] = (out, min(1.0, out), min(1.0, inc), (d > 0) - (d < 0))
            self.mu.append(mu)

    def batch(self, pa, pb):
        """pa, pb: (N,3) 선출 인덱스 (첫 번째가 선봉)."""
        n = len(pa)
        toks = np.zeros((n, 6, 7), np.int32)
        stat = np.zeros((n, 6, F_STATIC), np.float32)
        dyn = np.zeros((n, 6, F_DYN), np.float32)
        for s, (p, q) in enumerate(((pa, pb), (pb, pa))):
            o = s * 3
            toks[:, o:o + 3] = self.toks[s][p]
            stat[:, o:o + 3] = self.stat[s][p]
            dyn[:, o:o + 3, 0:3] = 1.0
            dyn[:, o, 3] = 1.0
            dyn[:, o:o + 3, 5] = np.array(self.can_mega[s], np.float32)[p]
            dyn[:, o:o + 3, 6] = 1.0
            dyn[:, o:o + 3, F_DYN - 12:] = self.mu[s][p[:, :, None], q[:, None, :]].reshape(n, 3, 12)
        glob = np.zeros((n, F_GLOBAL), np.float32)
        glob[:, 12 + len(CONDITIONS) + 1] = 1.0
        glob[:, 12 + 2 * (len(CONDITIONS) + 2) - 1] = 1.0
        return toks, stat, dyn, glob
