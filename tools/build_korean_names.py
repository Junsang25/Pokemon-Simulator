"""PokeAPI CSV(한국어 이름) -> pokesim/data/names_ko.json 생성.
사용: python tools/build_korean_names.py <csv_dir>
"""
import csv, json, re, sys, os

FORM_KO = {'Alola': '알로라', 'Galar': '가라르', 'Hisui': '히스이', 'Paldea': '팔데아', 'Wash': '워시', 'Heat': '히트',
           'Frost': '프로스트', 'Fan': '스핀', 'Mow': '커트', 'F': '암컷', 'M': '수컷', 'Eternal': '영원의 꽃',
           'Paldea-Blaze': '팔데아 블레이즈', 'Paldea-Aqua': '팔데아 워터', 'Paldea-Combat': '팔데아 컴뱃',
           'Therian': '영물폼', 'Bloodmoon': '붉은달', 'Midnight': '한밤중의 모습', 'Dusk': '황혼의 모습'}


def sid(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())

def load(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f))

def ko_names(rows, idcol):
    out = {}
    for r in rows:
        if r['local_language_id'] == '3':
            out[r[idcol]] = r['name'].strip()
    return out

def main(d):
    root = os.path.join(os.path.dirname(__file__), '..', 'pokesim', 'data')
    dex = json.load(open(os.path.join(root, 'pokedex.json'), encoding='utf-8'))
    sp_ko = ko_names(load(f'{d}/pokemon_species_names.csv'), 'pokemon_species_id')
    species = {}
    for key, e in dex.items():
        base = sp_ko.get(str(e.get('num')))
        if not base:
            continue
        forme = e.get('forme', '')
        if forme.startswith('Mega'):
            suffix = forme[4:].replace('-', '')
            species[key] = f"메가{base}" + (f" {suffix}" if suffix else '')
        elif forme:
            species[key] = f"{base}({FORM_KO.get(forme, forme)})"
        else:
            species[key] = base
    out = {'species': species}
    for kind, idcsv, namecsv, col in [('moves', 'moves', 'move_names', 'move_id'),
                                      ('items', 'items', 'item_names', 'item_id'),
                                      ('abilities', 'abilities', 'ability_names', 'ability_id')]:
        ids = {r['id']: sid(r['identifier']) for r in load(f'{d}/{idcsv}.csv')}
        ko = ko_names(load(f'{d}/{namecsv}.csv'), col)
        out[kind] = {ids[i]: n for i, n in ko.items() if i in ids}
    tko = ko_names(load(f'{d}/type_names.csv'), 'type_id')
    tid = {r['id']: r['identifier'] for r in load(f'{d}/types.csv')} if os.path.exists(f'{d}/types.csv') else {}
    order = ['normal','fighting','flying','poison','ground','rock','bug','ghost','steel','fire','water','grass','electric','psychic','ice','dragon','dark','fairy']
    out['types'] = {order[i]: tko[str(i + 1)] for i in range(18)}
    json.dump(out, open(os.path.join(root, 'names_ko.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print({k: len(v) for k, v in out.items()})

if __name__ == '__main__':
    main(sys.argv[1])
