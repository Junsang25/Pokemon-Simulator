"""빌더: 6마리 파티를 진화시킨다.

1. 1:1 상성표를 만든다 (포켓몬 둘만 싸워 본 승률)
2. 성적 좋은 파티를 조금씩 바꿔 새 파티 후보를 많이 만든다
3. 상성표로 빠르게 걸러서 유망한 후보만 실제로 싸워 본다
4. 성적 나쁜 파티를 버리고 반복한다
상대는 다른 진화 파티 절반, M-C 통계 기반 파티 절반이라 특정 파티만 잡는 쪽으로 쏠리지 않는다.
"""
import json
import os
from itertools import combinations

import numpy as np

from .simlib import get_dex

TRIOS = np.array(list(combinations(range(6), 3)))


# ------------------------------------------------------------------ 1:1 상성표
def matchup_table(arena, pool, spec, n, rng, log=print):
    ids = [(k, s) for k in pool.keys for s in range(len(pool.data[k]['sets']))]

    def single(key, s):
        e = pool.data[key]['sets'][s]
        return [{'key': key, 'set': s, 'item': e['item'], 'moves': list(e['moves'])}]
    W = np.full((len(ids), len(ids)), 0.5)
    games = []
    for i, x in enumerate(ids):
        for j, y in enumerate(ids[:i]):
            if pool.num[x[0]] != pool.num[y[0]]:
                games += [{'a': single(*x), 'b': single(*y), 'pa': spec, 'pb': spec, 'seed': rng.random(),
                           'tag': (i, j), 'solo': True} for _ in range(n)]
    res, _ = arena.run(games, '1:1 상성표', chunk=32, log=log)
    tot = {}
    for tag, s, _ in res:
        w, c = tot.get(tag, (0, 0))
        tot[tag] = (w + s, c + 1)
    for (i, j), (w, c) in tot.items():
        W[i, j] = (w + 1) / (c + 2)
        W[j, i] = 1 - W[i, j]
    return {'ids': ids, 'index': {x: i for i, x in enumerate(ids)}, 'W': W}


def estimate(table, teams, foes, iters=40):
    """상성표만으로 어림한 파티 승률: 상대마다 선출 20x20 게임을 푼다. 반환 (len(teams),)"""
    def idx(ts):
        return np.array([[table['index'][(g['key'], g['set'])] for g in t] for t in ts])

    def norm(r):
        s = r.sum(1, keepdims=True)
        return np.where(s > 1e-12, r / np.maximum(s, 1e-12), 0.05)
    L = np.log(table['W'] / (1 - table['W']))
    fi = idx(foes)[:, TRIOS]                                                     # (F,20,3)
    F = len(fi)
    out = []
    for t in idx(teams)[:, TRIOS]:                                               # (20,3)
        M = L[t[None, :, None, :, None], fi[:, None, :, None, :]].mean((3, 4))   # (F,20,20)
        A = 1 / (1 + np.exp(-2 * M))
        x, y = np.full((F, 20), 0.05), np.full((F, 20), 0.05)
        rx, ry, sx, sy = (np.zeros((F, 20)) for _ in range(4))
        for k in range(1, iters + 1):
            ux = (A @ y[:, :, None])[:, :, 0]
            uy = -(x[:, None] @ A)[:, 0]
            rx = np.maximum(rx + ux - (x * ux).sum(1, keepdims=True), 0)
            ry = np.maximum(ry + uy - (y * uy).sum(1, keepdims=True), 0)
            x, y = norm(rx), norm(ry)
            sx, sy = sx + k * x, sy + k * y
        sx, sy = norm(sx), norm(sy)
        out.append(float((sx[:, None] @ A @ sy[:, :, None]).mean()))
    return np.array(out)


# ------------------------------------------------------------------ 변형
def mutate(pool, team, others, rng):
    """파티 하나를 조금 바꾼다. 바뀔 수 있는 것의 종류만 단계에 따라 늘어난다."""
    for _ in range(50):
        t = [dict(g, moves=list(g['moves'])) for g in team]
        k = rng.randrange(6)
        r = rng.random()
        e = pool.data[t[k]['key']]
        if pool.stage >= 3 and r < 0.35:                            # 기술 하나 교체
            new = [m for m in pool.legal_moves(e['moves'], t[k]['item']) if m not in t[k]['moves']]
            if not new:
                continue
            t[k]['moves'][rng.randrange(len(t[k]['moves']))] = rng.choice(new)
        elif pool.stage >= 3 and r < 0.5 and len(e['items']) > 1:   # 도구 교체
            t[k]['item'] = rng.choice(e['items'])
            legal = pool.legal_moves(e['moves'], t[k]['item'])
            t[k]['moves'] = ([m for m in t[k]['moves'] if m in legal] +
                             [m for m in legal if m not in t[k]['moves']])[:4]
        elif pool.stage >= 2 and r < 0.6 and len(e['sets']) > 1:    # 같은 포켓몬의 다른 세트
            t[k] = pool.gene(t[k]['key'], rng)
        elif r < 0.8 or not others:                                 # 포켓몬 한두 마리 교체
            t[k] = pool.gene(rng.choice(pool.keys), rng)
            if rng.random() < 0.3:
                t[rng.randrange(6)] = pool.gene(rng.choice(pool.keys), rng)
        else:                                                       # 다른 좋은 파티에서 두 마리 가져오기
            o = rng.choice(others)
            for j in rng.sample(range(6), 2):
                t[j] = dict(o[j], moves=list(o[j]['moves']))
        t = pool.repair(t)
        if t and team_id(t) != team_id(team):
            return t
    return None


def team_id(team):
    return tuple(sorted((g['key'], g['set'], g['item'] or '', tuple(sorted(g['moves']))) for g in team))


def show(pool, team):
    d = get_dex()

    def one(g):
        sid = g['key'] if g['key'] in d.species else pool.data[g['key']]['species']
        return f"{d.name_species(sid)}@{d.name_item(g['item']) if g['item'] else '도구없음'}"
    return ' / '.join(map(one, team))


def rate(p):
    """판 수가 적을 때 운으로 1위가 되지 않도록 50% 쪽으로 조금 당긴 승률."""
    return (p['w'] + 5) / (p['n'] + 10)


# ------------------------------------------------------------------ 진화
def evolve(arena, pool, cfg, net, population, rng, log=print):
    """population: [{'team', 'w', 'n'}] -> (새 population 성적순, 상성표)"""
    search = {'kind': 'search', 'net': net, 'dets': cfg.dets, 'iters': cfg.solver_iters}
    table = matchup_table(arena, pool, dict(search, dets=1), cfg.matchup_games, rng, log)
    # 파이터가 바뀌었으니 옛 성적은 약하게만 반영
    pop = [dict(p, w=p['w'] * 0.3, n=p['n'] * 0.3) for p in population][:cfg.population]
    while len(pop) < cfg.population:
        pop.append({'team': pool.random_team(rng), 'w': 0.0, 'n': 0.0})
    meta = [pool.random_team(rng) for _ in range(cfg.meta_teams)]

    def battle(teams, n, spec, label):
        games = []
        for i, p in enumerate(teams):
            for g in range(n):
                foe = rng.choice(meta) if g % 2 else rng.choice([q for q in pop if q is not p])['team']
                first = g % 4 < 2
                a, b = (p['team'], foe) if first else (foe, p['team'])
                games.append({'a': a, 'b': b, 'pa': spec, 'pb': spec, 'seed': rng.random(), 'tag': (i, first)})
        res, _ = arena.run(games, label, chunk=8, log=log)
        for (i, first), s, _ in res:
            teams[i]['w'] += s if first else 1 - s
            teams[i]['n'] += 1

    for r in range(cfg.evolve_rounds):
        battle(pop, cfg.games_per_team, {'kind': 'reflex', 'net': net}, '')
        pop.sort(key=rate, reverse=True)
        log(f'  빌더 {r + 1}/{cfg.evolve_rounds}라운드: 1위 {rate(pop[0]):.1%}, 중간 {rate(pop[len(pop) // 2]):.1%}')
        if r == cfg.evolve_rounds - 1:
            break
        keep = pop[:max(2, cfg.population // 2)]
        have, cand = {team_id(p['team']) for p in keep}, []
        for _ in range(cfg.candidates):
            t = mutate(pool, rng.choice(keep)['team'], [p['team'] for p in keep], rng)
            if t and team_id(t) not in have:
                have.add(team_id(t))
                cand.append(t)
        foes = [p['team'] for p in keep[:10]] + meta[:20]
        order = np.argsort(-estimate(table, cand, foes)) if cand else []
        pop = keep + [{'team': cand[i], 'w': 0.0, 'n': 0.0} for i in order[:cfg.population - len(keep)]]
    # 마지막에는 상위 파티를 탐색까지 하는 본 실력 파이터로 다시 확인
    k = max(2, cfg.population // 8)
    top, rest = pop[:k], pop[k:]
    for p in top:
        p['w'], p['n'] = 0.0, 0.0
    battle(top, cfg.games_per_team, search, '상위 파티 재확인')
    top.sort(key=rate, reverse=True)
    return top + rest, table


def save_population(run, pool, pop, table):
    with open(os.path.join(run, 'population.json'), 'w', encoding='utf-8') as f:
        json.dump(pop, f, ensure_ascii=False, indent=1)
    d = get_dex()
    with open(os.path.join(run, '상위파티.txt'), 'w', encoding='utf-8') as f:
        for i, p in enumerate(pop[:10], 1):
            f.write(f"{i}위  승률 {p['w'] / max(1, p['n']):.1%} ({p['n']:.0f}판)\n  {show(pool, p['team'])}\n")
            for g in p['team']:
                f.write('    - ' + ', '.join(d.name_move(m) for m in g['moves']) + '\n')
    np.savez(os.path.join(run, 'matchup.npz'), W=table['W'], ids=np.array([f'{k}#{s}' for k, s in table['ids']]))
