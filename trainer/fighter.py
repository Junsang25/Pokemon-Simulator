"""파이터: 매 턴 기술·교체·메가진화를 정하는 AI.

1. 상대의 숨은 정보를 몇 가지로 가정한다 (belief.determinize)
2. 내 행동 x 상대 행동의 모든 조합을 한 턴씩 시뮬레이션한다
3. 그 결과 상태를 가치망으로 채점해 승률표를 만든다
4. 동시 게임으로 풀어 혼합 전략을 얻고, 그 확률대로 행동을 뽑는다 (game.solve)
"""
import random

import numpy as np

from .belief import determinize
from .encode import N_ACTIONS, action_index, damage_now, encode
from .game import prune, solve
from .net import get_net, values
from .preview import PICKS, guess_team, solve_preview
from .simlib import Action, clone_battle


def quick_switch(battle, side, bench):
    """탐색 속에서 쓰는 빠른 교체 판단: 지금 상대에게 상성이 좋은 포켓몬."""
    foe = battle.sides[1 - side].active
    mons = battle.sides[side].mons
    if foe is None or foe.fainted:
        return max(bench, key=lambda i: mons[i].hp / mons[i].maxhp)

    def score(i):
        m = mons[i]
        return min(1.0, damage_now(m, foe) * foe.maxhp / foe.hp) - min(1.0, damage_now(foe, m) * m.maxhp / m.hp)
    return max(bench, key=score)


def stack(rows):
    return tuple(np.stack(c) for c in zip(*rows))


class Fighter:
    """kind='search': 탐색까지 하는 본 실력 / kind='reflex': 정책망만 보고 바로 두는 빠른 버전(빌더용)."""

    def __init__(self, pool, net=None, seed=None, kind='search', dets=3, iters=100, explore=0.0, record=False):
        self.pool, self.net = pool, get_net(net)
        self.rng = random.Random(seed)
        self.kind = kind if self.net is not None else 'search'
        self.dets, self.iters, self.explore = dets, iters, explore
        self.record = [] if record else None
        self.foe_picks = None
        self.win_rate = None            # 화면 표시용: 지금 내가 이길 확률
        self.strategy = []              # 화면 표시용: [(확률, 행동)]

    # ------------------------------------------------------------ 선출
    def choose_team(self, battle, side):
        rules = battle.rules
        mine = battle.sides[side].team
        if len(mine) != 6 or rules.pick != 3:
            return list(range(rules.pick))
        foe = guess_team(self.pool, [p.species for p in battle.foe(side).team])
        x, self.foe_picks, self.win_rate = solve_preview(self.net, mine, foe, rules)
        k = self.rng.randrange(60) if self.rng.random() < self.explore else self.rng.choices(range(60), x.tolist())[0]
        return PICKS[k].tolist()

    # ------------------------------------------------------------ 매 턴 행동
    def choose_action(self, battle, side):
        legal = battle.legal_actions(side)
        if self.kind == 'reflex':
            return self._reflex(battle, side, legal)
        x, v = self.search(battle, side, legal)
        self.win_rate = v
        self.strategy = sorted(zip(x.tolist(), legal), key=lambda t: -t[0])
        if self.record is not None:
            pi, mask = np.zeros(N_ACTIONS, np.float32), np.zeros(N_ACTIONS, bool)
            for p, a in zip(x, legal):
                k = action_index(battle, side, a)
                pi[k] += p
                mask[k] = True
            self.record.append((encode(battle, side), pi, mask, v))
        if self.rng.random() < self.explore:
            return self.rng.choice(legal)
        return self.rng.choices(legal, x.tolist())[0]

    def search(self, battle, side, legal):
        worlds, foe_acts = [], []
        for _ in range(self.dets):
            w = determinize(battle, side, self.pool, self.rng, quick_switch, self.foe_picks)
            worlds.append(w)
            foe_acts.append(w.legal_actions(1 - side))
        D, m, n = len(worlds), len(legal), max(map(len, foe_acts))
        A = np.full((D, m, n), 0.5)
        mask = np.zeros((D, n), bool)
        rows, where = [], []
        for d, w in enumerate(worlds):
            mask[d, :len(foe_acts[d])] = True
            for i, a in enumerate(legal):
                for j, f in enumerate(foe_acts[d]):
                    b = clone_battle(w, self.rng, quick_switch)
                    b.sides[side].player.action = a
                    b.sides[1 - side].player.action = f
                    b.play_turn()
                    if b.ended:
                        A[d, i, j] = 0.5 if b.winner is None else float(b.winner == side)
                    else:
                        rows.append(encode(b, side))
                        where.append((d, i, j))
        if rows:
            A[tuple(np.array(where).T)] = values(self.net, stack(rows))
        x, _, v = solve(A, mask, self.iters)
        return prune(x), v

    def _reflex(self, battle, side, legal):
        if len(legal) == 1:
            return legal[0]
        w = determinize(battle, side, self.pool, self.rng, quick_switch, self.foe_picks)
        v, logit = self.net.forward(*stack([encode(w, side)]), policy=True)
        self.win_rate = float(v[0])
        z = logit[0][[action_index(battle, side, a) for a in legal]]
        p = prune(np.exp(z - z.max()), 0.1)
        return self.rng.choices(legal, p.tolist())[0]

    # ------------------------------------------------------------ 기절·유턴 뒤 교체
    def choose_switch(self, battle, side):
        bench = battle.sides[side].bench()
        if len(bench) == 1:
            return bench[0]
        rows = []
        for _ in range(self.dets if self.kind == 'search' else 1):
            w = determinize(battle, side, self.pool, self.rng, quick_switch, self.foe_picks)
            for i in bench:
                b = clone_battle(w, self.rng, quick_switch)
                b._switch_out_in(side, i)
                rows.append(encode(b, side))
        score = values(self.net, stack(rows)).reshape(-1, len(bench)).mean(0)
        return bench[int(score.argmax())]


def describe(battle, side, a):
    """행동을 한국어로."""
    s = battle.sides[side]
    if a.kind == 'switch':
        return f'교체({s.mons[a.index].name})'
    name = '발버둥' if a.index < 0 else battle.dex.name_move(s.active.moves[a.index][0])
    return name + (' + 메가진화' if a.mega else '')
