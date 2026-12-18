"""학습이 제대로 되고 있는지 채점한다. 학습에 쓰지 않은 새 파티·새 난수로만 잰다.

  python -m trainer.diagnose --run stage1

파이터: 세대별 맞대결, 탐색 없이 정책망만으로 둔 실력, 헛기술 비율, 승률 예측이 실제와 맞는지
빌더  : 진화한 파티가 처음 보는 상대에게도 강한지, 상성표 거르기가 쓸모 있는지, 기술·도구를 바꿔 나아지는지
"""
import argparse
import json
import math
import os
import random
from dataclasses import replace

import numpy as np

from . import arena as _arena
from .arena import Arena
from .builder import estimate, matchup_table, mutate, rate, show
from .config import Config, default_run_dir
from .setpool import SetPool


def ci(p, n):
    return 1.96 * math.sqrt(max(p * (1 - p), 1e-9) / n)


# ------------------------------------------------------------------ 프로세스에서 도는 부분
def _audit(args):
    """기준선 AI끼리 둔 판의 장면마다 각 세대가 어떤 행동을 고르는지 본다."""
    from pokesim.players import HeuristicPlayer
    from .fighter import Fighter
    from .simlib import QuietBattle
    seed, nets, dets = args
    pool = _arena._pool
    rng = random.Random(seed)
    out = np.zeros((len(nets), 4))      # 헛기술 확률 합, 장면 수, 마무리 확률 합, 마무리 장면 수

    class Watcher(HeuristicPlayer):
        def choose_action(self, b, side):
            legal = b.legal_actions(side)
            me, foe = b.sides[side].active, b.sides[1 - side].active
            waste, kill = [], []
            for a in legal:
                w = k = False
                if a.kind == 'move' and a.index >= 0:
                    mid = me.moves[a.index][0]
                    d = b.dex.moves[mid]
                    if d['category'] == 'Status':
                        w = bool(d.get('heal')) and me.hp == me.maxhp or \
                            mid == 'stealthrock' and 'stealthrock' in b.sides[1 - side].conditions
                    else:
                        lo, hi = b.damage_range(me, foe, mid)
                        me.volatiles.pop('gem_used', None)
                        w = hi == 0
                        k = lo >= foe.hp and d['accuracy'] in (True, 100) and d['priority'] >= 0 and mid != 'suckerpunch'
                waste.append(w)
                kill.append(k)
            last = len(b.sides[1 - side].alive()) == 1
            sure = last and any(kill) and b._speed(me) > b._speed(foe) and not foe.volatiles and not me.volatiles \
                and me.status is None and foe.ability not in ('sturdy', 'disguise') and foe.item != 'focussash' \
                and not b.trickroom
            if len(legal) > 1 and (any(waste) or sure):
                for g, net in enumerate(nets):
                    f = Fighter(pool, net=net, seed=seed * 1000 + b.turn, dets=dets)
                    x, _ = f.search(b, side, legal)
                    if any(waste):
                        out[g, 0] += x[np.array(waste)].sum()
                        out[g, 1] += 1
                    if sure:
                        out[g, 2] += x[np.array(kill)].sum()
                        out[g, 3] += 1
            return super().choose_action(b, side)

    b = QuietBattle(pool.to_team(pool.random_team(rng)), pool.to_team(pool.random_team(rng)),
                    Watcher(seed), HeuristicPlayer(seed + 1), rules=pool.rules, seed=seed)
    b.run()
    return out


# ------------------------------------------------------------------ 공통
def versus(ar, teams, foes, spec_a, spec_b, n, rng):
    """teams 각각을 foes 와 n 판씩 (자리 번갈아) -> 파티별 승률"""
    games = []
    for i, t in enumerate(teams):
        for g in range(n):
            first, f = g % 2 == 0, foes[(g // 2) % len(foes)]
            a, b = (t, f) if first else (f, t)
            pa, pb = (spec_a, spec_b) if first else (spec_b, spec_a)
            games.append({'a': a, 'b': b, 'pa': pa, 'pb': pb, 'seed': rng.random(), 'tag': (i, first)})
    res, _ = ar.run(games, chunk=8)
    s = [[] for _ in teams]
    for (i, first), r, _ in res:
        s[i].append(r if first else 1 - r)
    return np.array([np.mean(x) for x in s])


def scramble(pool, team, rng):
    """일부러 나쁘게: 포켓몬은 그대로 두고 가장 덜 쓰는 기술과 도구를 쥐여 준다."""
    out, used = {}, set()
    # 고를 수 있는 도구가 적은 포켓몬부터 정해야 도구가 겹치지 않는다
    for k in sorted(range(6), key=lambda k: len(pool.data[team[k]['key']]['items'])):
        g, e = team[k], pool.data[team[k]['key']]
        item = next((i for i in reversed(e['items']) if i not in used), None)
        used.add(item)
        out[k] = dict(g, item=item, moves=pool.legal_moves(e['moves'], item)[-4:])
    return [out[k] for k in range(6)]


def tune_kit(ar, pool, team, foes, net, search, rng, log):
    """포켓몬은 고정하고 기술·도구만 바꿔 가며 개선 (빌더의 변형 함수를 그대로 사용)."""
    reflex = {'kind': 'reflex', 'net': net}
    keys = [g['key'] for g in team]
    cur = [team]
    for _ in range(3):
        cand, tries = list(cur), 0
        while len(cand) < 40 and tries < 2000:
            tries += 1
            t = mutate(pool, rng.choice(cur), [], rng)
            if t and [g['key'] for g in t] == keys and t not in cand:
                cand.append(t)
        w = versus(ar, cand, foes, reflex, reflex, 60, rng)
        best = [cand[i] for i in np.argsort(-w)[:12]]
        w = versus(ar, best, foes, reflex, reflex, 200, rng)
        cur = [best[i] for i in np.argsort(-w)[:5]]
    w = versus(ar, cur, foes, search, search, 120, rng)
    return cur[int(np.argmax(w))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default='stage1')
    ap.add_argument('--out', default=default_run_dir())
    ap.add_argument('--games', type=int, default=600, help='맞대결 한 쌍당 판 수')
    ap.add_argument('--skip-kit', action='store_true')
    ap.add_argument('--only-kit', action='store_true', help='빌더 3번 검사만')
    a = ap.parse_args()
    run = os.path.join(a.out, a.run)
    with open(os.path.join(run, 'state.json'), encoding='utf-8') as f:
        state = json.load(f)
    cfg = replace(Config(), **state['config'])
    G = state['gen']
    nets = {g: os.path.join(run, 'nets', f'gen{g:03d}.npz') for g in range(1, G + 1)}
    nets[0] = None
    # 세대가 많으면 처음, 중간, 마지막만 비교
    gens = sorted({0, 1, G // 2, G}) if G > 4 else list(range(G + 1))
    rep = open(os.path.join(run, '진단.txt'), 'a' if a.only_kit else 'w', encoding='utf-8')

    def log(msg=''):
        print(msg, flush=True)
        rep.write(str(msg) + '\n')
        rep.flush()

    pool = SetPool(cfg.stage, cfg.features)
    rng = random.Random('diagnose')
    ar = Arena(cfg)
    out = {}

    def sp(g, **kw):
        return {'kind': 'search', 'net': nets[g], 'dets': cfg.dets, 'iters': cfg.solver_iters, **kw}

    def mirrored(pa, pb, n):
        games = []
        for _ in range(n // 2):
            x, y = pool.random_team(rng), pool.random_team(rng)
            games += [{'a': p, 'b': q, 'pa': pa, 'pb': pb, 'seed': rng.random()} for p, q in ((x, y), (y, x))]
        res, data = ar.run(games)
        return float(np.mean([s for _, s, _ in res])), data

    pop = state['population']
    top = [p['team'] for p in pop[:5]]

    def fighter_and_teams():
        log('[파이터 1] 세대별 맞대결 (행이 열을 이긴 비율, 0세대 = 학습 전)')
        for i, g in enumerate(gens):
            for h in gens[:i]:
                p, _ = mirrored(sp(g), sp(h), a.games)
                out[f'g{g}_g{h}'] = p
                log(f'  {g}세대 vs {h}세대: {p:.1%} ±{ci(p, a.games):.1%}')
        log('[파이터 2] 기준선 AI 상대 승률: 탐색 포함 / 정책망만')
        for g in gens:
            p, _ = mirrored(sp(g), {'kind': 'heuristic'}, a.games)
            line = f'  {g}세대: {p:.1%}'
            out[f'g{g}_heur'] = p
            if g:
                q, _ = mirrored({'kind': 'reflex', 'net': nets[g]}, {'kind': 'heuristic'}, a.games)
                out[f'g{g}_reflex_heur'] = q
                line += f' / {q:.1%}'
            log(line + f' (±{ci(p, a.games):.1%})')
        log('[파이터 3] 같은 장면에서 고른 행동')
        tot = sum(ar.mp.imap_unordered(_audit, [(s, [nets[g] for g in gens], cfg.dets) for s in range(10 ** 6, 10 ** 6 + 500)], 4))
        for g, r in zip(gens, tot):
            out[f'g{g}_waste'], out[f'g{g}_finish'] = r[0] / max(1, r[1]), r[2] / max(1, r[3])
            log(f'  {g}세대: 헛기술 {r[0] / max(1, r[1]):.1%} (장면 {r[1]:.0f}개), '
                f'확실한 마무리 선택 {r[2] / max(1, r[3]):.1%} (장면 {r[3]:.0f}개)')
        log('[파이터 4] 승률 예측 대 실제 (마지막 세대, 새 판)')
        _, d = mirrored(sp(G, record=True), sp(G, record=True), a.games)
        ok = d['mask'].any(1)
        q, z = d['q'][ok], d['z'][ok]
        for lo in np.arange(0, 1, 0.2):
            k = (q >= lo) & (q < lo + 0.2 + 1e-9)
            if k.sum():
                log(f'  예측 {lo:.0%}~{lo + .2:.0%}: 평균 예측 {q[k].mean():.1%}, 실제 {z[k].mean():.1%} ({k.sum()}장면)')
        out['brier'] = float(((q - z) ** 2).mean())
        log(f'  예측 오차(브라이어) {out["brier"]:.3f}  (무조건 50%라고 하면 0.250)')

        log('[빌더 1] 처음 보는 상대 파티 60개와 대결')
        foes = [pool.random_team(rng) for _ in range(60)]
        ctrl = [pool.random_team(rng) for _ in range(40)]
        if top:
            w = versus(ar, top, foes, sp(G), sp(G), 240, rng)
            c = versus(ar, ctrl, foes, sp(G), sp(G), 30, rng)
            log(f'  무작위 파티 40개 평균 {c.mean():.1%}')
            log(f'  진화한 상위 5개 평균 {w.mean():.1%} ±{ci(w.mean(), 1200):.1%}')
            for p, x in zip(pop, w):
                log(f"    {x:.1%} (학습 때 성적 {rate(p):.1%})  {show(pool, p['team'])}")
            out.update(evolved=float(w.mean()), control=float(c.mean()))
        log('[빌더 2] 1:1 상성표로 거르기가 쓸모 있는지')
        table = matchup_table(ar, pool, sp(G, dets=1), cfg.matchup_games, rng, lambda *_: None)
        many = [pool.random_team(rng) for _ in range(80)]
        e = estimate(table, many, foes[:30])
        real = versus(ar, many, foes, {'kind': 'reflex', 'net': nets[G]}, {'kind': 'reflex', 'net': nets[G]}, 120, rng)
        r = float(np.corrcoef(e, real)[0, 1])
        order = np.argsort(-e)
        out.update(table_corr=r, table_top=float(real[order[:20]].mean()), table_bottom=float(real[order[-20:]].mean()))
        log(f'  상성표 예상과 실제 승률의 상관 {r:.2f}, 예상 상위 20개 실제 {out["table_top"]:.1%}, 하위 20개 {out["table_bottom"]:.1%}')

    try:
        if not a.only_kit:
            fighter_and_teams()
        ar.close()
        if not a.skip_kit and top:
            log('[빌더 3] 포켓몬은 고정하고 기술·도구만 바꿔 보기 (3단계 기능 시험)')
            p3 = SetPool(3, cfg.features)
            ar = Arena(replace(cfg, stage=3))
            train_foes = [p3.random_team(rng) for _ in range(60)]
            test_foes = [p3.random_team(rng) for _ in range(60)]
            for name, t in (('일부러 망가뜨린 파티', scramble(p3, top[0], rng)), ('진화한 1위 파티', top[0])):
                best = tune_kit(ar, p3, t, train_foes, nets[G], sp(G), rng, log)
                w = versus(ar, [t, best], test_foes, sp(G), sp(G), 600, rng)
                out['kit_' + ('bad' if '망가' in name else 'top')] = [float(x) for x in w]
                log(f'  {name}: {w[0]:.1%} -> {w[1]:.1%} (±{ci(w[1], 600):.1%}, 새 상대 기준)')
                for old, new in zip(t, best):
                    if old['item'] != new['item'] or set(old['moves']) != set(new['moves']):
                        log(f'    {show(p3, [old])} -> {show(p3, [new])}')
                        from .simlib import get_dex
                        nm = get_dex().name_move
                        log(f"      빠짐 {[nm(m) for m in old['moves'] if m not in new['moves']]} "
                            f"들어옴 {[nm(m) for m in new['moves'] if m not in old['moves']]}")
        with open(os.path.join(run, 'diagnose_kit.json' if a.only_kit else 'diagnose.json'), 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        log('끝')
    finally:
        ar.close()


if __name__ == '__main__':
    main()
