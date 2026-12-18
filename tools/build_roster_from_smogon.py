"""Smogon M-C 통계 + 사용자 선택 엑셀 -> 입국 풀 JSON.
규칙: 엑셀에서 원본(메가 아닌) 포켓몬 행에 X 가 없으면 포함. 메가 행의 표시는 무시하고, 원본이 포함되면 메가도 포함.
기술은 채용률 >= min_move (기본 10%) 만 남긴다.
사용: python tools/build_roster_from_smogon.py <smogon_dir> <selection.xlsx> <out.json> [cutoff] [min_move] [--top-n 30] [--top-k 8] [--items-xlsx 도구선택.xlsx]
"""
import collections, json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from openpyxl import load_workbook
from pokesim.dex import get_dex

MONTHS = ['2026-09', '2026-10', '2026-11']
STATS = ('hp', 'atk', 'def', 'spa', 'spd', 'spe')


def sid(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())


def excluded_items(xlsx):
    """도구 선택 엑셀(B열 X 표시)에서 제외할 도구 ID 집합."""
    ws = load_workbook(xlsx).active
    return {r[3] for r in ws.iter_rows(min_row=6, values_only=True) if r[3] and str(r[1] or '').strip()}


def main(src, xlsx, out, cut=1630, min_move=0.10, top_n=None, top_k=None, items_xlsx=None):
    ban = excluded_items(items_xlsx) if items_xlsx else set()
    dex = get_dex()
    ws = load_workbook(xlsx)['포켓몬별 기술 Top10']
    base_kept = set()
    for r in range(6, ws.max_row + 1):
        name = ws.cell(r, 4).value
        if not name:
            continue
        e = dex.species[sid(name)]
        if not e.get('forme', '').startswith('Mega') and ws.cell(r, 2).value in (None, ''):
            base_kept.add(sid(name))
    agg = collections.defaultdict(lambda: {k: collections.Counter() for k in ('Abilities', 'Items', 'Moves', 'Spreads')}
                                  | {'n': 0.0, 'u': 0.0})
    B = 0
    for m in MONTHS:
        d = json.load(open(f'{src}/{m}-gen9championsbssregmc-{cut}.json'))
        b = d['info']['number of battles']
        B += b
        for s, e in d['data'].items():
            a = agg[sid(s)]
            a['n'] += sum(e['Abilities'].values())
            a['u'] += e['usage'] * b
            for k in ('Abilities', 'Items', 'Moves', 'Spreads'):
                for x, v in e[k].items():
                    if x and x != 'nothing':
                        a[k][x] += v
    if top_n:   # 원본(메가 아닌) 사용률 상위 top_n 만 남김
        ranked = [k for k, a in sorted(agg.items(), key=lambda kv: -kv[1]['u'])
                  if k in base_kept]
        base_kept = set(ranked[:top_n])
    rule = f'기술 상위 {top_k}개' if top_k else f'기술 채용률 {min_move:.0%} 이상'
    if top_n:
        rule = f'원본 사용률 상위 {top_n}종, ' + rule
    roster = {'_note': f'Smogon gen9championsbssregmc {cut}+ {MONTHS[0]}~{MONTHS[-1]} 합산. {rule}. '
                       '원본이 포함되면 메가도 포함(사용자 규칙, 2026-12-18).'}
    for key, a in sorted(agg.items(), key=lambda kv: -kv[1]['u']):
        e = dex.species.get(key)
        if not e:
            continue
        is_mega = e.get('forme', '').startswith('Mega')
        base = sid(e['baseSpecies']) if is_mega else key
        if is_mega and key.startswith('floette'):
            base = 'floetteeternal'
        if base not in base_kept:
            continue
        n = a['n']
        if top_k:
            moves = {m: round(v / n, 4) for m, v in a['Moves'].most_common(top_k)}
        else:
            moves = {m: round(v / n, 4) for m, v in a['Moves'].most_common() if v / n >= min_move}
        abil = {x: round(v / n, 4) for x, v in a['Abilities'].most_common() if v / n >= 0.01}
        if is_mega:
            stone = sid(e['requiredItem'])
            items = {stone: 1.0}
            bs = dex.species['floetteeternal' if key.startswith('floette') else sid(e['baseSpecies'])]
            abil = {sid(bs['abilities']['0']): 1.0}   # 메가 전 특성 (메가 후 특성은 엔진이 적용)
        else:
            items = {x: round(v / n, 4) for x, v in a['Items'].most_common() if v / n >= 0.02 and x not in ban}
            items = {x: p for x, p in items.items() if not dex.species.get(base, {}).get('otherFormes') or
                     not any(sid(dex.species.get(sid(f), {}).get('requiredItem', '-')) == x
                             for f in dex.species[base].get('otherFormes', []))}
        spreads = []
        top = a['Spreads'].most_common(8)
        tot = sum(v for _, v in top)
        for sp, v in top:
            nat, nums = sp.split(':')
            pts = {s: int(x) for s, x in zip(STATS, nums.split('/')) if int(x)}
            spreads.append({'nature': nat.lower(), 'points': pts, 'p': round(v / tot, 4)})
        species = sid(e['baseSpecies']) if is_mega and not key.startswith('floette') else (base if is_mega else key)
        roster[key] = {'species': species, 'weight': round(a['u'] / B, 5), 'mega_only': is_mega,
                       'abilities': abil, 'items': items, 'moves': moves, 'spreads': spreads}
    if ban:
        roster['_excluded_items'] = sorted(ban)
    json.dump(roster, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(len(roster) - 1, '항목 저장:', out)


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('src'); ap.add_argument('xlsx'); ap.add_argument('out')
    ap.add_argument('cut', nargs='?', type=int, default=1630)
    ap.add_argument('min_move', nargs='?', type=float, default=0.10)
    ap.add_argument('--top-n', type=int, help='원본 사용률 상위 N종만')
    ap.add_argument('--top-k', type=int, help='포켓몬별 기술 상위 K개만')
    ap.add_argument('--items-xlsx', help='도구 선택 엑셀 (B열 X = 제외)')
    g = ap.parse_args()
    main(g.src, g.xlsx, g.out, g.cut, g.min_move, g.top_n, g.top_k, g.items_xlsx)
