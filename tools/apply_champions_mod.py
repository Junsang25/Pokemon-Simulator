"""Showdown data/mods/champions/{moves,items}.ts -> pokesim/data/champions_patch.json
단순 값 변경(위력·명중·PP·타입·추가효과·플래그 등)과 사용 가능 여부(isNonstandard)만 추출한다.
함수가 들어간 변경(앙코르, 페이크아웃 등)은 엔진 코드에 직접 반영.
사용: python tools/apply_champions_mod.py <showdown_champions_dir>
"""
import json, os, re, sys

SIMPLE = {'basePower', 'accuracy', 'pp', 'type', 'target', 'flags', 'secondary', 'self', 'boosts',
          'volatileStatus', 'isNonstandard'}


def js_to_py(v: str):
    v = re.sub(r'//.*', '', v).strip().rstrip(',').strip()
    if v == 'undefined':
        return None
    v = re.sub(r'([{,]\s*)(\w+)\s*:', r'\1"\2":', v)
    v = v.replace("'", '"')
    v = re.sub(r',\s*([}\]])', r'\1', v)
    return json.loads(v)


def parse(path):
    s = open(path, encoding='utf-8').read()
    out = {}
    for name, body in re.findall(r'\n\t(\w+): \{\n(.*?)\n\t\},', s, re.S):
        entry = {}
        # 최상위 키 단위로 자르기 (탭 2개 들여쓰기)
        parts = re.split(r'\n(?=\t\t\w+[:(])', '\n' + body)
        for p in parts:
            p = p.strip()
            m = re.match(r'(\w+):\s*(.*)', p, re.S)
            if not m:
                continue
            k, v = m.group(1), m.group(2)
            if k not in SIMPLE or '(' in v and '{' in v and 'on' in v:
                continue
            try:
                entry[k] = js_to_py(v)
            except Exception:
                pass
        if entry:
            out[name] = entry
    return out


def main(src):
    root = os.path.join(os.path.dirname(__file__), '..', 'pokesim', 'data')
    patch = {'moves': parse(os.path.join(src, 'moves.ts')), 'items': parse(os.path.join(src, 'items.ts'))}
    json.dump(patch, open(os.path.join(root, 'champions_patch.json'), 'w', encoding='utf-8'), indent=1)
    print({k: len(v) for k, v in patch.items()})


if __name__ == '__main__':
    main(sys.argv[1])
