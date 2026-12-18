"""선택된 입국 풀이 쓰는 도구(메가스톤 제외)를 카테고리별 엑셀로. 사용: python tools/export_items.py <smogon_dir> <roster.json> <out.xlsx>"""
import collections, json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from pokesim.dex import get_dex

TYPE_BOOST = {'spelltag': 'Ghost', 'miracleseed': 'Grass', 'blackglasses': 'Dark', 'mysticwater': 'Water',
              'dragonfang': 'Dragon', 'metalcoat': 'Steel', 'fairyfeather': 'Fairy', 'charcoal': 'Fire',
              'nevermeltice': 'Ice', 'magnet': 'Electric', 'blackbelt': 'Fighting', 'twistedspoon': 'Psychic',
              'silkscarf': 'Normal', 'softsand': 'Ground', 'sharpbeak': 'Flying', 'silverpowder': 'Bug',
              'hardstone': 'Rock', 'poisonbarb': 'Poison'}
RESIST = {'occaberry': 'Fire', 'passhoberry': 'Water', 'wacanberry': 'Electric', 'rindoberry': 'Grass',
          'yacheberry': 'Ice', 'chopleberry': 'Fighting', 'kebiaberry': 'Poison', 'shucaberry': 'Ground',
          'cobaberry': 'Flying', 'payapaberry': 'Psychic', 'tangaberry': 'Bug', 'chartiberry': 'Rock',
          'kasibberry': 'Ghost', 'habanberry': 'Dragon', 'colburberry': 'Dark', 'babiriberry': 'Steel',
          'roseliberry': 'Fairy', 'chilanberry': 'Normal'}
CURE = {'lumberry': '모든 상태이상·혼란 회복', 'chestoberry': '잠듦 회복', 'persimberry': '혼란 회복', 'cheriberry': '마비 회복',
        'rawstberry': '화상 회복', 'aspearberry': '얼음 회복', 'pechaberry': '독 회복', 'leppaberry': 'PP 0 이 된 기술 PP 10 회복'}
DESC = {
    '화력 강화': {'lifeorb': '데미지 1.3배, 공격 시 최대 HP 1/10 감소', 'expertbelt': '효과가 굉장한 기술 1.2배',
               'muscleband': '물리 기술 1.1배', 'wiseglasses': '특수 기술 1.1배', 'metronome': '같은 기술 연속 사용 시 위력 증가',
               'normalgem': '노말 기술 1회 1.3배', 'lightball': '피카츄 공격·특공 2배'},
    '구애': {'choicescarf': '스피드 1.5배, 처음 쓴 기술만 사용 가능'},
    '생존·회복': {'sitrusberry': 'HP 1/2 이하에서 1/4 회복', 'focussash': 'HP 가득일 때 한 방에 안 쓰러지고 1 남음',
              'leftovers': '매 턴 HP 1/16 회복', 'focusband': '10% 확률로 HP 1 남기고 버팀', 'shellbell': '준 데미지의 1/8 회복',
              'oranberry': 'HP 1/2 이하에서 10 회복', 'bigroot': '흡수 기술 회복량 1.3배'},
    '방어·반격': {'rockyhelmet': '접촉 공격한 상대 HP 1/6 데미지', 'airballoon': '땅 기술 무효 (공격받으면 터짐)',
              'redcard': '공격받으면 상대를 강제 교체', 'ejectbutton': '공격받으면 자신이 교체',
              'whiteherb': '떨어진 능력 1회 복구', 'mentalherb': '도발·앙코르·사슬묶기 1회 해제', 'brightpowder': '상대 명중 0.9배',
              'shedshell': '교체 봉쇄 무시', 'quickclaw': '20% 확률로 먼저 행동', 'kingsrock': '공격 시 10% 풀죽음',
              'ironball': '스피드 절반, 땅에 붙음', 'bindingband': '바인드 데미지 1/6'},
    '명중·급소': {'widelens': '명중 1.1배', 'zoomlens': '나중에 행동하면 명중 1.2배', 'scopelens': '급소율 1랭크 상승'},
    '날씨·필드·벽 연장': {'lightclay': '벽 지속 8턴', 'terrainextender': '필드 지속 8턴', 'damprock': '비 8턴',
                    'smoothrock': '모래바람 8턴', 'icyrock': '설경 8턴', 'heatrock': '쾌청 8턴',
                    'psychicseed': '사이코필드에서 특방 +1', 'grassyseed': '그래스필드에서 방어 +1',
                    'mistyseed': '미스트필드에서 특방 +1', 'electricseed': '일렉트릭필드에서 방어 +1'},
}
ORDER = ['화력 강화', '타입 강화', '구애', '생존·회복', '반감 열매', '상태이상 회복 열매', '방어·반격', '명중·급소', '날씨·필드·벽 연장', '기타']


def categorize(i, dex):
    if i in TYPE_BOOST:
        return '타입 강화', f'{dex.name_type(TYPE_BOOST[i])} 타입 기술 1.2배'
    if i in RESIST:
        return '반감 열매', f'{dex.name_type(RESIST[i])} 타입 효과굉장 데미지 1회 반감' + (' (노말은 일반 데미지도)' if i == 'chilanberry' else '')
    if i in CURE:
        return '상태이상 회복 열매', CURE[i]
    for cat, d in DESC.items():
        if i in d:
            return cat, d[i]
    return '기타', ''


def main(src, roster, out):
    dex = get_dex()
    r = json.load(open(roster, encoding='utf-8'))
    keys = {k for k, e in r.items() if not k.startswith('_') and not e['mega_only']}
    agg, users = collections.Counter(), collections.defaultdict(set)
    for m in ['2026-09', '2026-10', '2026-11']:
        d = json.load(open(f'{src}/{m}-gen9championsbssregmc-1630.json'))['data']
        for s, e in d.items():
            k = re.sub('[^a-z0-9]', '', s.lower())
            if k not in keys:
                continue
            n = sum(e['Abilities'].values())
            for it, v in e['Items'].items():
                if it and it != 'nothing':
                    agg[it] += v
                    if v / n >= 0.02:
                        users[it].add(dex.name_species(k))
    mega = {re.sub('[^a-z0-9]', '', e['requiredItem'].lower()) for e in dex.species.values()
            if e.get('requiredItem') and e.get('forme', '').startswith('Mega')}
    T = sum(v for i, v in agg.items() if i not in mega)
    rows = []
    for i, v in agg.items():
        if i in mega:
            continue
        cat, desc = categorize(i, dex)
        rows.append((ORDER.index(cat), -v, cat, i, desc, v / T, users[i]))
    rows.sort()
    F = 'Arial'
    wb = Workbook(); ws = wb.active; ws.title = '도구 (카테고리별)'
    ws['A1'] = '입국 풀(선택하신 66종) 사용 도구 목록 - 메가스톤 제외'; ws['A1'].font = Font(name=F, bold=True, size=13)
    ws['A2'] = ('출처: Smogon gen9championsbssregmc 1630+, 2026-09~11 합산. 사용 비중 = 선택된 포켓몬들의 도구 슬롯 중 이 도구 비율. '
                '주로 쓰는 포켓몬 = 그 포켓몬 세트의 2% 이상이 이 도구.')
    ws['A3'] = '표시 방법: 쓰지 않을 도구는 B열에 X.'
    for c in ('A2', 'A3'):
        ws[c].font = Font(name=F, size=9, italic=True)
    hdr = ['카테고리', '제외(X)', '도구', '영문 ID', '효과', '사용 비중', '주로 쓰는 포켓몬']
    hf = Font(name=F, bold=True, color='FFFFFF'); hfill = PatternFill('solid', fgColor='305496')
    for j, h in enumerate(hdr, 1):
        c = ws.cell(5, j, h); c.font = hf; c.fill = hfill; c.alignment = Alignment(horizontal='center')
    shade = PatternFill('solid', fgColor='F2F2F2')
    r0 = 6; prev = None; band = False
    for _, _, cat, i, desc, share, us in rows:
        if cat != prev:
            band = not band; prev = cat
        vals = [cat, '', dex.name_item(i), i, desc, share, ', '.join(sorted(us))]
        for j, v in enumerate(vals, 1):
            c = ws.cell(r0, j, v); c.font = Font(name=F, bold=(j == 1))
            if band:
                c.fill = shade
        ws.cell(r0, 6).number_format = '0.00%'
        r0 += 1
    for j, w in enumerate([18, 8, 16, 16, 40, 10, 60], 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = 'C6'
    ws.auto_filter.ref = f'A5:G{r0 - 1}'
    wb.save(out)
    print(out, len(rows), collections.Counter(x[2] for x in rows))


if __name__ == '__main__':
    main(*sys.argv[1:4])
