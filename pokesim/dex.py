"""정적 데이터 로딩 (Showdown 데이터 JSON + PokeAPI 한국어 이름)."""
import json, os, re
from functools import lru_cache

DATA_DIR = os.path.join(os.path.dirname(__file__), 'data')


@lru_cache(maxsize=None)
def to_id(s: str) -> str:
    return re.sub(r'[^a-z0-9]', '', s.lower())


def _load(name):
    with open(os.path.join(DATA_DIR, name), encoding='utf-8') as f:
        return json.load(f)


class Dex:
    def __init__(self):
        self.species = _load('pokedex.json')
        self.moves = _load('moves.json')
        self.typechart = _load('typechart.json')
        self.natures = _load('natures.json')
        self.ko = _load('names_ko.json')
        self.champions_unavailable_moves = set()
        self.champions_unavailable_items = set()
        self._apply_champions_patch()

    def _apply_champions_patch(self):
        """챔피언스 기술 밸런스 변경 반영 (tools/apply_champions_mod.py 로 생성)."""
        path = os.path.join(DATA_DIR, 'champions_patch.json')
        if not os.path.exists(path):
            return
        patch = _load('champions_patch.json')
        for mid, ch in patch['moves'].items():
            if mid not in self.moves:
                continue
            for k, v in ch.items():
                if k == 'isNonstandard':
                    if v == 'Past':
                        self.champions_unavailable_moves.add(mid)
                    continue
                if v is None:
                    self.moves[mid].pop(k, None)
                else:
                    self.moves[mid][k] = v
        for iid, ch in patch['items'].items():
            if ch.get('isNonstandard') == 'Past':
                self.champions_unavailable_items.add(iid)

    # --- 타입 상성 ---
    def effectiveness(self, atk_type: str, def_types) -> float:
        mult = 1.0
        for t in def_types:
            code = self.typechart[t.lower()]['damageTaken'].get(atk_type, 0)
            mult *= (1, 2, 0.5, 0)[code]
        return mult

    # --- 한국어 이름 ---
    def name_species(self, sid):
        return self.ko['species'].get(sid) or self.species[sid]['name']

    def name_move(self, mid):
        return self.ko['moves'].get(mid) or self.moves[mid]['name']

    def name_item(self, iid):
        return self.ko['items'].get(iid) or iid

    def name_ability(self, aid):
        return self.ko['abilities'].get(aid) or aid

    def name_type(self, t):
        return self.ko['types'].get(t.lower(), t)


@lru_cache(maxsize=1)
def get_dex() -> Dex:
    return Dex()
