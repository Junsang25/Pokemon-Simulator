"""실행 예:
  python -m pokesim.cli --log                      # 휴리스틱 vs 랜덤 1판, 로그 출력
  python -m pokesim.cli --games 500 --p1 heuristic --p2 random
  python -m pokesim.cli --p1 human --p2 heuristic --log   # 직접 대전
  python -m pokesim.cli --mode top1 --features default     # 1차 학습 설정 (세트 고정)
  python -m pokesim.cli --features all --mode sample       # 모든 기능, 세트 확률 추첨
"""
import argparse, os, random, time
from .battle import Battle
from .pool import RosterPool
from .rules import CHAMPIONS_MD
from .players import RandomPlayer, HeuristicPlayer, HumanPlayer

ROSTER = os.path.join(os.path.dirname(__file__), '..', 'sets', 'roster_mc_top30.json')


def make_player(kind, seed):
    return {'random': RandomPlayer, 'heuristic': HeuristicPlayer, 'human': lambda seed=None: HumanPlayer()}[kind](seed=seed)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--p1', default='heuristic')
    ap.add_argument('--p2', default='random')
    ap.add_argument('--games', type=int, default=1)
    ap.add_argument('--seed', type=int, default=None)
    ap.add_argument('--log', action='store_true', help='배틀 로그 출력')
    ap.add_argument('--roster', default=ROSTER, help='입국 풀 JSON')
    ap.add_argument('--mode', default='top1', choices=['top1', 'top2', 'top3', 'sample'],
                    help='세트 선택: top1=가장 많이 쓰는 세트 고정, topK=상위 K개 중 추첨, sample=전체 확률 추첨')
    ap.add_argument('--features', default='default', help="켤 기능: default / all / none / 'default+trickroom-weather'")
    a = ap.parse_args()
    rng = random.Random(a.seed)
    rules = CHAMPIONS_MD.with_features(a.features)
    pool = RosterPool(a.roster, rules, mode=a.mode)
    if pool.dropped:
        print('기능 꺼짐으로 빠진 항목:', pool.dropped)
    if pool.substituted:
        print('특성 대체:', pool.substituted)
    res = {0: 0, 1: 0, None: 0}
    t = time.time()
    turns = 0
    for g in range(a.games):
        t1, t2 = pool.sample_team(rng), pool.sample_team(rng)
        b = Battle(t1, t2, make_player(a.p1, rng.random()), make_player(a.p2, rng.random()), rules=rules,
                   seed=rng.random(), verbose=a.log, names=(f'P1({a.p1})', f'P2({a.p2})'))
        res[b.run()] += 1
        turns += b.turn
    dt = time.time() - t
    print(f'\n{a.games}판: P1({a.p1}) {res[0]}승 / P2({a.p2}) {res[1]}승 / 무 {res[None]}  '
          f'| 평균 {turns / a.games:.1f}턴, {a.games / dt:.0f}판/초')


if __name__ == '__main__':
    main()
