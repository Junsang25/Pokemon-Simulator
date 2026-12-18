import random
from pokesim import Battle, PokemonSet
from pokesim.pool import RosterPool
from pokesim.players import RandomPlayer, HeuristicPlayer
from pokesim.team import calc_stats
from pokesim.ko import josa

POOL = RosterPool('sets/roster_v0.json')


def test_stats_sp():
    p = PokemonSet('garchomp', ['earthquake'], nature='jolly', points={'atk': 32, 'spe': 32, 'hp': 2})
    s = calc_stats('garchomp', p)
    assert s == {'hp': 185, 'atk': 182, 'def': 115, 'spa': 90, 'spd': 105, 'spe': 169}


def test_josa():
    assert josa('팽도리', '이/가') == '팽도리가'
    assert josa('꼬마돌', '을/를') == '꼬마돌을'
    assert josa('먹다남은음식', '으로/로') == '먹다남은음식으로'
    assert josa('구애스카프', '으로/로') == '구애스카프로'


def test_fuzz_random_battles():
    rng = random.Random(7)
    for g in range(1500):
        b = Battle(POOL.sample_team(rng), POOL.sample_team(rng), RandomPlayer(g), RandomPlayer(g + 1), seed=g)
        b.run()
        assert b.ended
        for s in b.sides:
            assert len(s.mons) == 3 and s.mega_used <= 1
            for m in s.mons:
                assert 0 <= m.hp <= m.maxhp
                assert all(-6 <= v <= 6 for v in m.boosts.values())


def test_deterministic_seed():
    def run():
        rng = random.Random(3)
        b = Battle(POOL.sample_team(rng), POOL.sample_team(rng), HeuristicPlayer(1), RandomPlayer(2), seed=5)
        b.run()
        return b.log
    assert run() == run()


def test_heuristic_beats_random():
    rng = random.Random(11)
    wins = 0
    for g in range(200):
        side = g % 2
        players = [RandomPlayer(g), RandomPlayer(g)]
        players[side] = HeuristicPlayer(g)
        b = Battle(POOL.sample_team(rng), POOL.sample_team(rng), *players, seed=g)
        wins += b.run() == side
    assert wins > 160
