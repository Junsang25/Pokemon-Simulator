"""상대 숨은 정보 추정.

공개된 정보(나온 포켓몬, 쓴 기술, 드러나거나 없어진 도구, 드러난 특성)만으로 가설을 걸러서
'있을 법한 상대 상태'를 하나씩 뽑는다. 실제 배틀의 숨은 값은 결과에 쓰지 않는다.
"""
import math
from dataclasses import replace

import numpy as np

from .preview import PICKS
from .simlib import CHOICE_ITEMS, Mon, calc_stats, clone_battle


def _hypotheses(pool, m):
    hyp = pool.belief(m.set.species)
    # 도구가 처음과 달라졌다면(소모·떨어뜨림·교환) 게임 화면에 공개된 사건이다
    changed = m.item != m.set.item
    known_item = m.set.item if (m.revealed_item or changed or m.mega) else False
    ability = m.set.ability if (m.revealed_ability and not m.mega) else None
    shown = {x for x in m.revealed_moves}
    best, out = -1, []
    for p, s in hyp:
        if known_item is not False and s.item != known_item:
            continue
        hit = len(shown & set(s.moves)) + (ability is not None and s.ability == ability)
        if hit > best:
            best, out = hit, []
        if hit == best:
            out.append((p, s))
    if not out:     # 통계에 없는 도구: 도구만 바꿔 끼운다
        out = [(p, replace(s, item=known_item)) for p, s in hyp]
    miss = shown - set(out[0][1].moves)
    if miss or (ability and out[0][1].ability != ability):
        fixed = []
        for p, s in out:    # 통계에 없는 기술이 보이면 그 기술로 바꿔 끼운다
            keep = [x for x in s.moves if x in shown] + [x for x in s.moves if x not in shown]
            fixed.append((p, replace(s, moves=(list(shown - set(s.moves)) + keep)[:4], ability=ability or s.ability)))
        out = fixed
    return out


def _draw(rng, hyp, used):
    ok = [(p, s) for p, s in hyp if not s.item or s.item not in used] or hyp
    return rng.choices([s for _, s in ok], [p for p, _ in ok])[0]


def _disguise(m, s, rules):
    """실제 포켓몬 사본 m 의 숨은 값들을 가설 세트 s 로 덮어쓴다."""
    frac = m.hp / m.maxhp
    lost = m.item != m.set.item
    pp = dict((x[0], x[1]) for x in m.moves)
    shown = m.revealed_moves
    m.set = s
    m.maxhp = calc_stats(s.species, s, rules)['hp']
    m.hp = 0 if frac <= 0 else max(1, math.ceil(frac * m.maxhp))
    m.stats = calc_stats(m.species, s, rules)
    if not m.mega:
        m.ability = s.ability
    if not lost:
        m.item = s.item
    if not getattr(m, 'transformed', False):
        fresh = Mon(s, rules).moves
        m.moves = [[x, pp[x] if x in shown and x in pp else n] for x, n in fresh]
    m.choice_lock = m.last_move if (m.item in CHOICE_ITEMS and m.last_move in [x for x, _ in m.moves]) else None
    v = m.volatiles
    for key in ('lockedmove', 'charging'):
        if key in v and isinstance(v[key], dict) and m.last_move:
            slot = m.slot_of(m.last_move)
            if slot is None:
                del v[key]
            else:
                v[key]['slot'] = slot


def determinize(battle, side, pool, rng, switch_fn, pick_prior=None):
    """side 가 아는 정보만으로 만든 '가능한 실제 상황' 하나 (QuietBattle)."""
    b = clone_battle(battle, rng, switch_fn)
    foe = b.sides[1 - side]
    rules = b.rules
    preview = [p.species for p in foe.team]
    seen = [k for k, m in enumerate(foe.mons) if m.seen]
    seen_team = [preview.index(foe.mons[k].set.species) for k in seen]
    hidden = [k for k in range(len(foe.mons)) if k not in seen]
    if hidden:
        rest = [i for i in range(len(preview)) if i not in seen_team]
        w = None
        if pick_prior is not None and len(preview) == 6:
            # 선출 단계에서 계산한 상대의 예상 선출 중, 선봉과 지금까지 본 것에 맞는 것만 남긴다
            ok = np.array([p[0] == seen_team[0] and set(seen_team) <= set(p) for p in PICKS.tolist()])
            w = np.where(ok, 0.7 * pick_prior + 0.3 / 60, 0)
            trio = PICKS[rng.choices(range(60), w.tolist())[0]].tolist()
            chosen = [i for i in trio if i not in seen_team]
        if w is None or len(chosen) != len(hidden):
            chosen = rng.sample(rest, len(hidden))
        rng.shuffle(chosen)
    used = set()
    for k in seen:
        m = foe.mons[k]
        s = _draw(rng, _hypotheses(pool, m), used)
        used.add(s.item)
        _disguise(m, s, rules)
    for j, k in enumerate(hidden):
        s = _draw(rng, pool.belief(preview[chosen[j]]), used)
        used.add(s.item)
        foe.mons[k] = Mon(s, rules)
    foe.team = None             # 실제 세트를 실수로 읽지 못하게 지운다
    # 잠듦이 몇 턴 남았는지는 양쪽 다 모른다
    for s in b.sides:
        for m in s.mons:
            if m.status == 'slp' and m.status_turns > 1:
                m.status_turns = rng.randint(2, 3)
    return b
