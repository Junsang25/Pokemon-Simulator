"""학습한 AI 와 직접 대전. 턴마다 AI 가 계산한 승률을 보여 준다.

  python -m trainer.play --run stage1
  python -m trainer.play --run stage1 --watch     # AI 끼리 두는 것 구경
"""
import argparse
import glob
import json
import os
import random

from .config import default_run_dir
from .fighter import Fighter, describe
from .setpool import SetPool
from .simlib import Battle
from pokesim.players import HumanPlayer


class Narrator(Fighter):
    """승률과 생각을 출력하는 파이터."""
    hide = False

    def choose_action(self, battle, side):
        a = super().choose_action(battle, side)
        text = f'[{battle.sides[side].name} 예상 승률 {self.win_rate:.0%}]'
        if not self.hide:
            text += ' ' + ', '.join(f'{describe(battle, side, x)} {p:.0%}' for p, x in self.strategy if p >= 0.05)
        print(text)
        return a


class PoliteBattle(Battle):
    """사람이 둘 때는 상대가 고른 3마리를 로그로 미리 알려 주지 않는다."""
    hide_picks = False

    def say(self, msg):
        if not (self.hide_picks and msg.startswith(f'{self.sides[1].name}의 선출:')):
            super().say(msg)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default='stage1')
    ap.add_argument('--out', default=default_run_dir())
    ap.add_argument('--watch', action='store_true')
    ap.add_argument('--seed', type=int)
    a = ap.parse_args()
    run = os.path.join(a.out, a.run)
    with open(os.path.join(run, 'state.json'), encoding='utf-8') as f:
        state = json.load(f)
    net = sorted(glob.glob(os.path.join(run, 'nets', 'gen*.npz')))[-1]
    pool = SetPool(state['config']['stage'], state['config']['features'])
    rng = random.Random(a.seed)
    top = [p['team'] for p in state['population'][:5]]

    def team():
        return pool.to_team(rng.choice(top) if top else pool.random_team(rng))

    def ai():
        return Narrator(pool, net, seed=rng.random(), dets=8, iters=200)
    foe = ai()
    foe.hide = not a.watch
    b = PoliteBattle(team(), team(), ai() if a.watch else HumanPlayer(), foe, rules=pool.rules, seed=rng.random(),
                     verbose=True, names=('AI 1', 'AI 2') if a.watch else ('나', 'AI'))
    b.hide_picks = not a.watch
    b.run()


if __name__ == '__main__':
    main()
