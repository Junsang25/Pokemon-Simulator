"""Smogon M-C 통계 -> 포켓몬별 기술 Top10 엑셀. 사용: python tools/export_mc_moves.py <smogon_dir> <out.xlsx> [cutoff]"""
import json, re, sys, os, collections
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from pokesim.dex import get_dex

MONTHS = ['2026-09', '2026-10', '2026-11']


def main(src, out, cut=1630):
    dex = get_dex(); sid = lambda s: re.sub('[^a-z0-9]', '', s.lower())
    mons = collections.defaultdict(lambda: {'moves': collections.Counter(), 'n': 0.0, 'u': 0.0})
    B = 0
    for m in MONTHS:
        d = json.load(open(f'{src}/{m}-gen9championsbssregmc-{cut}.json'))
        b = d['info']['number of battles']; B += b
        for s, e in d['data'].items():
            x = mons[s]; x['n'] += sum(e['Abilities'].values()); x['u'] += e['usage'] * b
            for mv, v in e['Moves'].items():
                if mv:
                    x['moves'][mv] += v
    rows = sorted(mons.items(), key=lambda kv: -kv[1]['u'])
    F = 'Arial'; hf = Font(name=F, bold=True, color='FFFFFF'); hfill = PatternFill('solid', fgColor='305496'); base = Font(name=F)
    mname = lambda mv: dex.ko['moves'].get(mv, dex.moves.get(mv, {}).get('name', mv))
    wb = Workbook(); ws = wb.active; ws.title = '포켓몬별 기술 Top10'
    ws['A1'] = '포켓몬 챔피언스 Reg M-C 싱글(BSS) 포켓몬별 기술 사용 순위 Top10'; ws['A1'].font = Font(name=F, bold=True, size=13)
    ws['A2'] = (f'출처: Smogon 사용률 통계 gen9championsbssregmc, 레이팅 {cut}+, {MONTHS[0]}~{MONTHS[-1]} 합산 ({B:,}판, 쇼다운 대전 기준이며 게임 데이터 아님). '
                '사용률 = 전체 파티 중 해당 포켓몬을 등록한 비율, 기술 % = 해당 포켓몬 세트 중 그 기술을 넣은 비율.')
    ws['A3'] = '표시 방법: 쓰지 않을 포켓몬은 B열에 X를 적고, 쓰지 않을 기술은 그 기술 이름 칸에 아무 배경색이나 칠해 주세요. 모든 포켓몬에서 뺄 기술은 "기술 전체" 시트 B열에 X.'
    for c in ('A2', 'A3'):
        ws[c].font = Font(name=F, size=9, italic=True)
    hdr = ['순위', '제외(X)', '포켓몬', '영문명', '사용률'] + [h for k in range(1, 11) for h in (f'기술{k}', f'%{k}')]
    for j, h in enumerate(hdr, 1):
        c = ws.cell(5, j, h); c.font = hf; c.fill = hfill; c.alignment = Alignment(horizontal='center')
    r = 6
    for i, (s, x) in enumerate(rows, 1):
        vals = [i, '', dex.ko['species'].get(sid(s), s), s, x['u'] / B]
        for mv, v in x['moves'].most_common(10):
            vals += [mname(mv), v / x['n'] if x['n'] else 0]
        for j, v in enumerate(vals, 1):
            c = ws.cell(r, j, v); c.font = base
            if j == 5 or (j > 5 and (j - 5) % 2 == 0):
                c.number_format = '0.0%'
        r += 1
    ws.freeze_panes = 'F6'
    for j, w in enumerate([6, 8, 18, 20, 8] + [13, 7] * 10, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.auto_filter.ref = f'A5:{get_column_letter(len(hdr))}{r - 1}'
    ws2 = wb.create_sheet('기술 전체')
    ws2['A1'] = 'M-C 싱글에서 한 번이라도 쓰인 기술 전체 (전역 제외용)'; ws2['A1'].font = Font(name=F, bold=True, size=13)
    ws2['A2'] = '표시 방법: 모든 포켓몬에서 빼고 싶은 기술은 B열에 X. 사용 비중 = 전체 기술 슬롯 중 이 기술이 차지한 비율.'
    ws2['A2'].font = Font(name=F, size=9, italic=True)
    tot = collections.Counter(); cnt = collections.Counter()
    for s, x in mons.items():
        for mv, v in x['moves'].items():
            tot[mv] += v; cnt[mv] += 1
    T = sum(tot.values()); cat = {'Physical': '물리', 'Special': '특수', 'Status': '변화'}
    for j, h in enumerate(['순위', '제외(X)', '기술', '영문명', '타입', '분류', '위력', '명중', '사용 포켓몬 수', '사용 비중'], 1):
        c = ws2.cell(4, j, h); c.font = hf; c.fill = hfill; c.alignment = Alignment(horizontal='center')
    for i, (mv, v) in enumerate(tot.most_common(), 1):
        md = dex.moves.get(mv, {})
        vals = [i, '', mname(mv), md.get('name', mv), dex.name_type(md['type']) if md else '', cat.get(md.get('category'), ''),
                md.get('basePower') or '', md.get('accuracy') if md.get('accuracy') is not True else '-', cnt[mv], v / T]
        for j, val in enumerate(vals, 1):
            ws2.cell(4 + i, j, val).font = base
        ws2.cell(4 + i, 10).number_format = '0.00%'
    ws2.freeze_panes = 'C5'
    for j, w in enumerate([6, 8, 16, 18, 8, 7, 7, 7, 13, 10], 1):
        ws2.column_dimensions[get_column_letter(j)].width = w
    ws2.auto_filter.ref = f'A4:J{4 + len(tot)}'
    wb.save(out); print(out, len(rows), '포켓몬,', len(tot), '기술')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1630)
