"""학습 코드 검사.  python -m pytest -q tests  또는  python -m tests.test_trainer"""
import os
import random
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from trainer.belief import determinize                                  # noqa: E402
from trainer.encode import PreviewEncoder, encode                       # noqa: E402
from trainer.fighter import Fighter, quick_switch, stack                # noqa: E402
from trainer.game import solve                                          # noqa: E402
from trainer.setpool import SetPool                                     # noqa: E402
from trainer.simlib import Mon, QuietBattle, clone_battle, set_key      # noqa: E402
from pokesim.players import RandomPlayer                                # noqa: E402

POOLS = {s: SetPool(s) for s in (1, 2, 3)}


def start(pool, seed, turns):
    rng = random.Random(seed)
    b = QuietBattle(pool.to_team(pool.random_team(rng)), pool.to_team(pool.random_team(rng)),
                    RandomPlayer(seed), RandomPlayer(seed + 1), rules=pool.rules, seed=seed)
    b.team_preview()
    for _ in range(turns):
        if not b.ended:
            b.play_turn()
    return b


def same(a, b):
    return all(np.array_equal(x, y) for x, y in zip(a, b))


def test_solver_rock_paper_scissors():
    A = np.array([[[.5, 0, 1], [1, .5, 0], [0, 1, .5]]])
    x, y, v = solve(A, iters=2000)
    assert abs(v - .5) < .01 and np.allclose(x, 1 / 3, atol=.03)
    x, _, v = solve(np.array([[[.9, .8], [.1, .2]]]))       # 항상 좋은 행동이 있으면 그것만
    assert x[0] > .98 and abs(v - .8) < .02


def test_clone_is_independent():
    for seed in range(30):
        b = start(POOLS[1], seed, 3)
        if b.ended:
            continue
        before = encode(b, 0)
        for k in range(5):
            c = clone_battle(b, random.Random(k), quick_switch)
            assert same(encode(c, 0), before)
            for s in (0, 1):
                c.sides[s].player.action = random.Random(k).choice(c.legal_actions(s))
            c.play_turn()
        assert same(encode(b, 0), before)


def test_fighter_cannot_see_hidden_info():
    """상대의 공개되지 않은 세트를 바꿔치기해도 추정 결과가 똑같아야 한다."""
    checked = 0
    for stage in (1, 2):
        pool = POOLS[stage]
        for seed in range(60):
            b = start(pool, seed, 2)
            if b.ended:
                continue
            results = []
            for variant in (0, 1):
                c = clone_battle(b, random.Random(0), quick_switch)
                if variant:
                    other = random.Random(seed)
                    foe = c.sides[1]
                    for k, m in enumerate(foe.mons):
                        if not m.seen:      # 아직 안 나온 포켓몬을 아예 다른 것으로
                            free = [p for i, p in enumerate(foe.team) if i not in foe.picks]
                            foe.mons[k] = Mon(other.choice(free), c.rules)
                            checked += 1
                        elif not m.revealed_item and m.item == m.set.item and not m.mega:
                            m.item = 'oranberry'
                            m.set = type(m.set)(species=m.set.species, moves=m.set.moves, item='oranberry',
                                                ability=m.set.ability, nature='hardy', points=m.set.points)
                            m.choice_lock = None
                            checked += 1
                w = determinize(c, 0, pool, random.Random(7), quick_switch)
                results.append((encode(w, 0), [set_key(m.set) for m in w.sides[1].mons]))
            assert same(results[0][0], results[1][0]) and results[0][1] == results[1][1], (stage, seed)
    assert checked > 50


def test_preview_encoder_matches_battle_encoder():
    for seed in range(20):
        pool = POOLS[2]
        rng = random.Random(seed)
        ta, tb = pool.to_team(pool.random_team(rng)), pool.to_team(pool.random_team(rng))
        b = QuietBattle(ta, tb, None, None, rules=pool.rules, seed=0)
        picks = [rng.sample(range(6), 3) for _ in range(2)]
        for s, t, p in zip(b.sides, (ta, tb), picks):
            s.mons = [Mon(t[i], b.rules) for i in p]
            s.active = s.mons[0]
        e = PreviewEncoder(ta, tb, pool.rules).batch(np.array([picks[0]]), np.array([picks[1]]))
        for x, y in zip(encode(b, 0), e):
            assert np.allclose(x, y[0], atol=1e-5)


def test_numpy_net_matches_torch():
    import torch
    from trainer.net import NumpyNet, build_torch, save
    net = build_torch()
    path = os.path.join(tempfile.mkdtemp(), 'n.npz')
    save(net, path)
    batch = stack([encode(start(POOLS[1], s, 1), 0) for s in range(8)])
    with torch.no_grad():
        v, p = net(*map(torch.from_numpy, batch))
    v2, p2 = NumpyNet(path).forward(*batch, policy=True)
    assert np.allclose(v.sigmoid().numpy(), v2, atol=1e-4) and np.allclose(p.numpy(), p2, atol=1e-3)


def test_full_games_all_stages():
    for stage, pool in POOLS.items():
        rng = random.Random(stage)
        for seed in range(3):
            b = QuietBattle(pool.to_team(pool.random_team(rng)), pool.to_team(pool.random_team(rng)),
                            Fighter(pool, seed=seed, dets=1), RandomPlayer(seed), rules=pool.rules, seed=seed)
            b.run()
            assert b.ended


def test_team_rules():
    from pokesim.team import validate_team
    from trainer.builder import mutate
    for pool in POOLS.values():
        rng = random.Random(5)
        team = pool.random_team(rng)
        for _ in range(300):
            team = mutate(pool, team, [pool.random_team(rng)], rng) or team
            validate_team(pool.to_team(team), pool.rules)


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
            print('통과', name)
