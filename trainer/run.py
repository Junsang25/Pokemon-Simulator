"""학습 실행: 파이터와 빌더를 번갈아 학습한다.

  python -m trainer.run --preset smoke            # 몇 분짜리 동작 확인
  python -m trainer.run --preset stage1           # 1차 학습
  python -m trainer.run --preset stage1 --hours 8 # 8시간이 지나면 그 세대까지만 하고 멈춤

같은 명령을 다시 실행하면 마지막으로 끝난 세대부터 이어서 한다. Ctrl+C 로 언제든 꺼도 된다.
"""
import argparse
import json
import os
import random
import shutil
import time
from dataclasses import asdict, replace

import numpy as np

from .config import PRESETS, default_run_dir


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--preset', default='stage1', choices=list(PRESETS))
    ap.add_argument('--run', help='결과 폴더 이름 (기본: 프리셋 이름)')
    ap.add_argument('--out', default=default_run_dir(), help='결과를 둘 상위 폴더')
    ap.add_argument('--hours', type=float, help='이 시간이 지나면 세대가 끝날 때 멈춤')
    ap.add_argument('--workers', type=int)
    ap.add_argument('--generations', type=int)
    ap.add_argument('--features', help="켤 기능 (예: 'default+trickroom')")
    ap.add_argument('--init', help='이어받을 모델 파일 (예: 1단계 모델로 2단계 시작)')
    ap.add_argument('--init-population', help='이어받을 population.json')
    a = ap.parse_args()
    over = {k: getattr(a, k) for k in ('workers', 'generations', 'features') if getattr(a, k) is not None}
    cfg = replace(PRESETS[a.preset], **over)
    run = os.path.join(a.out, a.run or cfg.name)
    for d in ('data', 'nets'):
        os.makedirs(os.path.join(run, d), exist_ok=True)
    logf = open(os.path.join(run, 'log.txt'), 'a', encoding='utf-8')

    def log(msg):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        logf.write(line + '\n')
        logf.flush()

    from .arena import Arena, duel
    from .builder import evolve, save_population, show
    from .learn import data_files, train
    from .setpool import SetPool

    state_path = os.path.join(run, 'state.json')
    if os.path.exists(state_path):
        with open(state_path, encoding='utf-8') as f:
            state = json.load(f)
        if (state['config']['stage'], state['config']['features']) != (cfg.stage, cfg.features):
            raise SystemExit('이 폴더는 다른 단계나 기능 설정으로 학습한 곳이에요. '
                             '--run 으로 새 이름을 주고 --init 으로 모델을 이어받으세요.')
        log(f"이어서 시작: {state['gen']}세대까지 끝나 있어요.")
    else:
        state = {'gen': 0, 'history': [], 'population': []}
        if a.init:
            shutil.copy(a.init, os.path.join(run, 'nets', 'gen000.npz'))
        if a.init_population:
            with open(a.init_population, encoding='utf-8') as f:
                state['population'] = json.load(f)
    state['config'] = asdict(cfg)

    def net_path(g):
        return os.path.join(run, 'nets', f'gen{g:03d}.npz')

    def player(net, **kw):
        return {'kind': 'search', 'net': net, 'dets': cfg.dets, 'iters': cfg.solver_iters, **kw}

    pool = SetPool(cfg.stage, cfg.features)
    log(f'포켓몬 항목 {len(pool.keys)}개, 프로세스 {cfg.workers}개, 결과 폴더 {run}')
    start = time.time()
    arena = Arena(cfg)
    try:
        while state['gen'] < cfg.generations:
            g = state['gen'] + 1
            t0 = time.time()
            rng = random.Random(f'{cfg.name}-{g}')
            cur = net_path(g - 1) if os.path.exists(net_path(g - 1)) else None
            log(f'===== {g}세대 =====')

            # 1) 자가대전
            evolved = [p['team'] for p in state['population']]

            def draw():
                if evolved and rng.random() < cfg.population_rate:
                    return rng.choice(evolved)
                return pool.random_team(rng)
            past = [net_path(k) for k in range(g - 1) if os.path.exists(net_path(k))]
            games = []
            for i in range(cfg.games_per_gen):
                pa = player(cur, explore=cfg.explore, record=True)
                pb = dict(pa)
                if past and rng.random() < cfg.past_opponent_rate:
                    pb['net'] = rng.choice(past)
                if i % 2:
                    pa, pb = pb, pa
                games.append({'a': draw(), 'b': draw(), 'pa': pa, 'pb': pb, 'seed': rng.random()})
            res, data = arena.run(games, '자가대전', log=log)
            tmp = os.path.join(run, 'data', 'tmp.npz')
            np.savez_compressed(tmp, **data)
            os.replace(tmp, os.path.join(run, 'data', f'gen{g:03d}.npz'))
            t1 = time.time()
            log(f"  {len(res)}판, 평균 {np.mean([t for *_, t in res]):.1f}턴, {len(res) / (t1 - t0):.1f}판/초")

            # 2) 신경망 학습
            m = train(cfg, data_files(run, g, cfg.buffer_gens), cur, net_path(g), log, seed=g)
            t2 = time.time()
            log(f"  승패 예측 정확도 {m['value_acc']:.1%} (기록 {m['samples']}개, {m['device']}, {t2 - t1:.0f}초)")

            # 3) 실력 평가 (같은 파티로 자리를 바꿔 대결)
            new = player(net_path(g))
            m['vs_heuristic'] = duel(arena, pool, new, {'kind': 'heuristic'}, cfg.eval_games, rng, log=log)
            m['vs_prev'] = duel(arena, pool, new, player(cur), cfg.eval_games, rng, log=log)
            if g > 2:
                m['vs_gen1'] = duel(arena, pool, new, player(net_path(1)), cfg.eval_games, rng, log=log)
            log(f"  승률: 기준선 AI 상대 {m['vs_heuristic']:.1%}, 직전 버전 상대 {m['vs_prev']:.1%}"
                + (f", 1세대 상대 {m['vs_gen1']:.1%}" if 'vs_gen1' in m else ''))

            # 4) 빌더
            if g % cfg.builder_every == 0:
                state['population'], table = evolve(arena, pool, cfg, net_path(g), state['population'], rng, log)
                save_population(run, pool, state['population'], table)
                best = state['population'][0]
                m['best_team'], m['best_team_rate'] = show(pool, best['team']), best['w'] / max(1, best['n'])
                log(f"  현재 1위 파티 ({m['best_team_rate']:.1%}): {m['best_team']}")

            m.update(gen=g, minutes=round((time.time() - t0) / 60, 1), errors=arena.errors)
            state['history'].append(m)
            state['gen'] = g
            with open(state_path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(state, f, ensure_ascii=False, indent=1)
            os.replace(state_path + '.tmp', state_path)
            for old in data_files(run, g - cfg.buffer_gens, 999):     # 더 쓰지 않는 기록은 지워 용량을 아낀다
                os.remove(old)
            log(f"  {g}세대 완료 ({m['minutes']}분)")
            if a.hours and time.time() - start > a.hours * 3600:
                log('정한 시간이 지나서 멈춰요.')
                break
    except KeyboardInterrupt:
        log('멈췄어요. 같은 명령을 다시 실행하면 이어서 합니다.')
    finally:
        arena.close()


if __name__ == '__main__':
    main()
