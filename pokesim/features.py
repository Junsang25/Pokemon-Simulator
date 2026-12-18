"""기능(메커니즘) 토글.

엔진은 아래 기능을 모두 구현한다. RuleSet.features 에 들어 있는 기능만 '사용 허용'되며,
꺼진 기능에 속한 기술·특성·도구는 파티 검증에서 거부되고 입국 풀 샘플링에서 빠진다.
(엔진 자체는 항상 완전하게 동작하고, 학습에 무엇을 포함할지만 고른다.)
"""

FEATURES = {
    # --- v0.1 부터 있던 기능 ---
    'weather': '날씨 (쾌청·비·모래바람·설경, 날씨 특성, 날씨 의존 기술)',
    'hazards': '설치기 (스텔스록·압정뿌리기)',
    'protect': '방어류 (방어·판별·킹실드·니들가드·토치카·실크트랩·불꽃가드)',
    'taunt': '도발',
    'pivot': '교체 공격 (유턴·볼트체인지·퀵턴·막말내뱉기·냉랭한맞이)',
    'mega': '메가진화',
    # --- 이번에 추가 ---
    'lockedmove': '연속 턴 고정 기술 (역린·난동부리기·꽃잎댄스·분노의앞니) + 종료 후 혼란',
    'recharge': '반동 턴 기술 (파괴광선·기가임팩트 등)',
    'charge': '모으기 기술 (솔라빔·메테오빔·일렉트로빔)',
    'forceswitch': '강제 교체 (드래곤테일·배대뒤치기·울부짖기·날려버리기)',
    'confusion': '혼란 (이상한빛·뽐내기·폭풍 등 혼란 추가효과)',
    'substitute': '대타출동',
    'encore': '앙코르',
    'trick': '트릭·바꿔치기 (도구 교환)',
    'trickroom': '트릭룸',
    'tailwind': '순풍',
    'terrain': '필드 (일렉트릭·그래스·사이코·미스트필드, 필드 특성, 필드 의존 기술)',
    'screens': '벽 (리플렉터·빛의장막·오로라베일)',
    'yawn': '하품',
    'leechseed': '씨뿌리기',
    'toxicspikes': '독압정',
    'hazardremoval': '설치기 제거 (고속스핀·김밥말이·안개제거·코트체인지)',
    'rest': '잠자기',
    'wish': '희망사항',
    'healingwish': '치유소원',
    'destinybond': '길동무',
    'curse': '저주',
    'haze': '흑안개',
    'painsplit': '아픔나누기',
    'stickyweb': '끈적끈적네트',
    'trapping': '교체 봉쇄 (엉겨붙기 등 바인드류, 그림자밟기·개미지옥·자력 특성)',
    'batonpass': '배턴터치 (능력 변화·대타 인계)',
    'perishsong': '멸망의노래',
    'transform': '변신 (변신 기술, 괴짜(메타몽) 특성)',
    'revival': '회생의기도',
    'ohko': '일격필살기 (가위자르기·땅가르기·절대영도·뿔드릴)',
    'counter': '반사 데미지 (카운터·미러코트·메탈버스트)',
    'endure': '버티기',
    'disable': '사슬묶기',
    'semiinvuln': '숨는 기술 (고스트다이브·섀도다이브·공중날기·구멍파기·다이빙·뛰어오르다)',
}

# v0.1 동작과 같은 기본값 (새 기능은 꺼짐)
DEFAULT_FEATURES = frozenset({'weather', 'hazards', 'protect', 'taunt', 'pivot', 'mega'})
ALL_FEATURES = frozenset(FEATURES)
MINIMAL_FEATURES = frozenset()

MOVE_FEATURES = {
    'weather': ['sunnyday', 'raindance', 'sandstorm', 'snowscape', 'weatherball', 'synthesis', 'moonlight',
                'morningsun', 'auroraveil'],
    'hazards': ['stealthrock', 'spikes', 'ceaselessedge', 'stoneaxe'],
    'protect': ['protect', 'detect', 'kingsshield', 'spikyshield', 'banefulbunker', 'silktrap', 'burningbulwark'],
    'taunt': ['taunt'],
    'pivot': ['uturn', 'voltswitch', 'flipturn', 'partingshot', 'chillyreception'],
    'lockedmove': ['outrage', 'thrash', 'petaldance', 'ragingfury'],
    'recharge': ['hyperbeam', 'gigaimpact', 'blastburn', 'hydrocannon', 'frenzyplant', 'rockwrecker',
                 'roaroftime', 'prismaticlaser', 'eternabeam', 'meteorassault'],
    'charge': ['solarbeam', 'solarblade', 'meteorbeam', 'electroshot'],
    'forceswitch': ['dragontail', 'circlethrow', 'roar', 'whirlwind'],
    'confusion': ['confuseray', 'swagger', 'flatter', 'supersonic', 'sweetkiss', 'teeterdance'],
    'substitute': ['substitute'],
    'encore': ['encore'],
    'trick': ['trick', 'switcheroo'],
    'trickroom': ['trickroom'],
    'tailwind': ['tailwind'],
    'terrain': ['electricterrain', 'grassyterrain', 'psychicterrain', 'mistyterrain', 'grassyglide',
                'expandingforce', 'terrainpulse', 'risingvoltage', 'mistyexplosion', 'icespinner'],
    'screens': ['reflect', 'lightscreen', 'auroraveil'],
    'yawn': ['yawn'],
    'leechseed': ['leechseed'],
    'toxicspikes': ['toxicspikes'],
    'rest': ['rest'],
    'wish': ['wish'],
    'healingwish': ['healingwish'],
    'destinybond': ['destinybond'],
    'curse': ['curse'],
    'haze': ['haze'],
    'painsplit': ['painsplit'],
    'stickyweb': ['stickyweb'],
    'trapping': ['infestation', 'whirlpool', 'firespin', 'sandtomb', 'bind', 'wrap', 'magmastorm', 'thundercage'],
    'batonpass': ['batonpass'],
    'perishsong': ['perishsong'],
    'transform': ['transform'],
    'revival': ['revivalblessing'],
    'ohko': ['guillotine', 'fissure', 'sheercold', 'horndrill'],
    'counter': ['counter', 'mirrorcoat', 'metalburst'],
    'endure': ['endure'],
    'disable': ['disable'],
    'semiinvuln': ['phantomforce', 'shadowforce', 'fly', 'dig', 'dive', 'bounce'],
    'hazardremoval': ['rapidspin', 'mortalspin', 'defog', 'tidyup', 'courtchange'],
}

ABILITY_FEATURES = {
    'weather': ['drought', 'drizzle', 'sandstream', 'snowwarning', 'megasol'],
    'terrain': ['electricsurge', 'grassysurge', 'psychicsurge', 'mistysurge', 'hadronengine', 'seedsower'],
    'trapping': ['shadowtag', 'arenatrap', 'magnetpull'],
    'transform': ['imposter'],
}

ITEM_FEATURES = {
    'screens': ['lightclay'],
    'terrain': ['terrainextender', 'electricseed', 'grassyseed', 'psychicseed', 'mistyseed'],
    'weather': ['heatrock', 'damprock', 'smoothrock', 'icyrock'],
    'trick': [],
    'trapping': ['gripclaw', 'bindingband'],
}


def _invert(d):
    out = {}
    for f, names in d.items():
        for n in names:
            out.setdefault(n, set()).add(f)
    return out


_MOVE_F = _invert(MOVE_FEATURES)
_ABIL_F = _invert(ABILITY_FEATURES)
_ITEM_F = _invert(ITEM_FEATURES)


def move_features(mid: str, move: dict = None) -> set:
    """기술 사용에 필요한 기능 집합. 추가효과로 혼란을 거는 기술도 'confusion' 필요."""
    fs = set(_MOVE_F.get(mid, ()))
    if move:
        secs = move.get('secondaries') or ([move['secondary']] if move.get('secondary') else [])
        if any(s and s.get('volatileStatus') == 'confusion' for s in secs) or mid == 'alluringvoice':
            fs.add('confusion')
    return fs


def ability_features(aid: str) -> set:
    return set(_ABIL_F.get(aid, ()))


def item_features(iid: str) -> set:
    return set(_ITEM_F.get(iid, ()))


def parse_features(spec: str) -> frozenset:
    """'default', 'all', 'none', 'default+trickroom-weather', 'weather,hazards' 형식."""
    spec = (spec or 'default').strip()
    base = None
    out = set()
    import re
    tokens = re.findall(r'[+\-,]?[a-z]+', spec)
    for t in tokens:
        op = t[0] if t[0] in '+-,' else '+'
        name = t.lstrip('+-,')
        if name in ('default', 'all', 'none', 'minimal'):
            out = set({'default': DEFAULT_FEATURES, 'all': ALL_FEATURES}.get(name, ()))
            base = name
            continue
        if name not in FEATURES:
            raise ValueError(f'알 수 없는 기능: {name} (가능: {", ".join(FEATURES)})')
        if op == '-':
            out.discard(name)
        else:
            out.add(name)
    return frozenset(out)
