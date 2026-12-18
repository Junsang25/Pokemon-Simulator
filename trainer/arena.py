"""여러 프로세스에서 배틀을 동시에 돌리는 부분 (자가대전, 평가, 빌더가 함께 쓴다)."""
import multiprocessing as mp
import os
import random
import traceback
from dataclasses import replace

import numpy as np

_pool = None


def _init(stage, features):
    global _pool
    import signal
    signal.signal(signal.SIGINT, signal.SIG_IGN)        # Ctrl+C 는 본 프로그램이 처리
    from .setpool import SetPool
    from .simlib import speed_up_worker
    speed_up_worker()
    _pool = SetPool(stage, features)


def make_player(spec, seed):
    from pokesim.players import HeuristicPlayer, RandomPlayer
    from .fighter import Fighter
    spec = dict(spec)
    kind = spec.pop('kind')
    if kind == 'heuristic':
        return HeuristicPlayer(seed)
    if kind == 'random':
        return RandomPlayer(seed)
    return Fighter(_pool, kind=kind, seed=seed, **spec)


def play(game):
    """game: {a, b: 파티(유전자), pa, pb: 플레이어 설정, seed, tag, solo} -> (tag, a의 점수 1/0.5/0, 턴 수, 기록)"""
    from .encode import N_ACTIONS, PreviewEncoder
    from .simlib import QuietBattle
    rng = random.Random(game['seed'])
    teams = [_pool.to_team(game['a']), _pool.to_team(game['b'])]
    rules = replace(_pool.rules, pick=1) if game.get('solo') else _pool.rules
    players = [make_player(game['pa'], rng.random()), make_player(game['pb'], rng.random())]
    b = QuietBattle(teams[0], teams[1], *players, rules=rules, seed=rng.random())
    b.run()
    score = 0.5 if b.winner is None else float(b.winner == 0)
    rec = []
    for s, p in enumerate(players):
        if not getattr(p, 'record', None):
            continue
        z = score if s == 0 else 1 - score
        rec += [(e, pi, mk, z, q) for e, pi, mk, q in p.record]
        if not game.get('solo'):    # 선출 직후 상태도 승률 학습에 넣는다 (행동 정답은 없음)
            e = PreviewEncoder(teams[s], teams[1 - s], rules).batch(
                np.array([b.sides[s].picks]), np.array([b.sides[1 - s].picks]))
            rec.append((tuple(c[0] for c in e), np.zeros(N_ACTIONS, np.float32), np.zeros(N_ACTIONS, bool),
                        z, p.record[0][3]))
    return game.get('tag'), score, b.turn, rec


def _job(games):
    out, recs, errs = [], [], []
    for g in games:
        try:
            tag, score, turns, rec = play(g)
            out.append((tag, score, turns))
            recs += rec
        except Exception:
            errs.append(f"seed={g['seed']}\n{traceback.format_exc()}")
    pack = None
    if recs:
        e = [np.stack([r[0][k] for r in recs]) for k in range(4)]
        pack = {'toks': e[0].astype(np.int16), 'stat': e[1].astype(np.float16), 'dyn': e[2].astype(np.float16),
                'glob': e[3].astype(np.float16), 'pi': np.stack([r[1] for r in recs]).astype(np.float16),
                'mask': np.stack([r[2] for r in recs]), 'z': np.array([r[3] for r in recs], np.float32),
                'q': np.array([r[4] for r in recs], np.float32)}
    return out, pack, errs


class Arena:
    def __init__(self, cfg):
        for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
            os.environ[k] = '1'     # 배틀 프로세스 하나가 코어 하나만 쓰도록
        self.mp = mp.get_context('spawn').Pool(cfg.workers, _init, (cfg.stage, cfg.features))
        self.errors = 0

    def run(self, games, label='', chunk=4, log=print):
        """모든 판을 돌리고 ([(tag, 점수, 턴)], 기록 묶음) 반환."""
        jobs = [games[i:i + chunk] for i in range(0, len(games), chunk)]
        results, packs, errs, done, mark = [], [], [], 0, 0
        for out, pack, er in self.mp.imap_unordered(_job, jobs):
            results += out
            errs += er
            if pack:
                packs.append(pack)
            done += len(out) + len(er)
            if label and done * 4 // len(games) > mark:
                mark = done * 4 // len(games)
                log(f'  {label}: {done}/{len(games)}판')
        if errs:
            self.errors += len(errs)
            log(f'  경고: {len(errs)}판에서 오류가 나서 건너뛰었어요. 첫 오류:\n{errs[0]}')
            if len(errs) > max(3, 0.02 * len(games)):
                raise RuntimeError('오류 난 판이 2%를 넘어서 멈춰요. 엔진이나 코드를 먼저 고쳐야 해요.')
        data = {k: np.concatenate([p[k] for p in packs]) for k in packs[0]} if packs else None
        return results, data

    def close(self):
        self.mp.terminate()
        self.mp.join()


def duel(arena, pool, spec_a, spec_b, n, rng, label='', log=print):
    """같은 파티 대결을 자리를 바꿔 두 번씩 -> a 의 승률 (파티 운을 없앤 실력 비교)."""
    games = []
    for _ in range(n // 2):
        a, b = pool.random_team(rng), pool.random_team(rng)
        for x, y in ((a, b), (b, a)):
            games.append({'a': x, 'b': y, 'pa': spec_a, 'pb': spec_b, 'seed': rng.random()})
    res, _ = arena.run(games, label, log=log)
    return float(np.mean([s for _, s, _ in res]))
