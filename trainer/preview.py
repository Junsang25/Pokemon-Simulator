"""선출: 내 60가지(조합 20 x 선봉 3)와 상대 60가지를 붙인 승률표를 만들고 혼합 전략을 구한다."""
from itertools import combinations

import numpy as np

from .encode import PreviewEncoder
from .game import prune, solve
from .net import values

PICKS = np.array([(c[l],) + tuple(x for x in c if x != c[l]) for c in combinations(range(6), 3) for l in range(3)])
_IA, _IB = np.repeat(np.arange(60), 60), np.tile(np.arange(60), 60)


def matrix(net, team_a, team_b, rules):
    enc = PreviewEncoder(team_a, team_b, rules)
    return values(net, enc.batch(PICKS[_IA], PICKS[_IB])).reshape(60, 60)


def solve_preview(net, team_a, team_b, rules, iters=150):
    """(내 선출 확률[60], 상대 선출 확률[60], 예상 승률)"""
    x, y, v = solve(matrix(net, team_a, team_b, rules)[None], iters=iters)
    return prune(x), y[0], v


def guess_team(pool, species):
    """상대 6마리의 종족만 보고 가장 그럴듯한 세트로 채운다."""
    return [max(pool.belief(s), key=lambda h: h[0])[1] for s in species]
