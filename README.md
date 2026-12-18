# pokesim: 포켓몬 챔피언스 3on6 싱글 시뮬레이터

텍스트 전용 배틀 시뮬레이터. 규칙은 **포켓몬 챔피언스 레귤레이션 M-D 싱글 랭크** 기준.
게임에서 얻은 데이터는 쓰지 않는다. 종족값·기술 데이터는 Pokémon Showdown 공개 데이터(poke-env 패키지 동봉 JSON),
한국어 이름은 PokeAPI CSV를 사용한다.

## 빠른 실행
```bash
python -m pokesim.cli --log                                   # 휴리스틱 AI vs 랜덤 1판, 한국어 로그 출력
python -m pokesim.cli --games 1000 --p1 heuristic --p2 random   # 대량 대전 (로그 없음)
python -m pokesim.cli --p1 human --p2 heuristic --log           # 직접 대전 (4단계 확인용)
python -m pokesim.cli --mode top1 --features default            # 1차 학습 설정 (기본값)
python -m pokesim.cli --mode sample --features all              # 모든 기능 + 세트 확률 추첨
python -m pytest -q tests                                       # 테스트
```
파이썬 3.10+ 표준 라이브러리만 사용 (pytest는 테스트용, 풀 생성 도구는 openpyxl).

CLI 옵션
- `--roster` 입국 풀 JSON (기본 `sets/roster_mc_top30.json`)
- `--mode` 세트 선택. `top1` 포켓몬마다 가장 많이 쓰인 세트 하나로 고정(특성·도구·배분 1위 + 기술 상위 4개, 도구가 파티 내 중복이면 다음 순위 도구),
  `top2`/`top3` 상위 K개 안에서 추첨(기술은 상위 4+K개), `sample` 풀 전체 확률 추첨
- `--features` 켤 기능. `default` / `all` / `none` / `default+trickroom-weather` / `a,b,c`

## 규칙 (pokesim/rules.py, `CHAMPIONS_MD`)
- 6마리 등록, 상대 6마리를 보고 3마리 선출 (첫 번째가 선봉)
- Lv50, 개체값 31 고정, 능력포인트(SP) 총 66 / 스탯당 최대 32, 1SP = 실능치 +1
- 메가진화 배틀당 1회, 도구 중복 금지, 같은 종 중복 금지, PP 최대 20
- 챔피언스 상태이상 수치: 마비 행동불가 12.5%, 잠듦 2~3턴, 얼음 25% 해동·3턴째 자동 해동
- 챔피언스 기술·도구 변경은 Showdown `data/mods/champions`에서 추출해 반영 (`pokesim/data/champions_patch.json`,
  `tools/apply_champions_mod.py`). 예: 골드러시 명중 95, 스톤샤워 명중 95, 더블펀처(doubleshock) 펀치 판정
- 20분 시간 제한은 턴 상한(기본 80턴)으로 근사, 도달 시 무승부
- `CHAMPIONS_MC`, `SV_RANKED` 프리셋도 있음 (테라스탈 자체는 미구현)

## 기능 on/off (pokesim/features.py)
엔진은 모든 메커니즘을 구현하고, 학습에 쓸 기능만 켠다. 꺼진 기능에 속한 기술·특성·도구는 파티와 풀 샘플링에서 빠진다.
특성이 전부 꺼진 기능에 묶인 포켓몬(예: 그래스메이커 고릴타)은 도감의 다른 특성으로 대체된다 (`pool.substituted`).
기능 40종: weather, hazards, protect, taunt, pivot, mega, lockedmove, recharge, charge, forceswitch, confusion,
substitute, encore, trick, trickroom, tailwind, terrain, screens, yawn, leechseed, toxicspikes, hazardremoval, rest,
wish, healingwish, destinybond, curse, haze, painsplit, stickyweb, trapping, batonpass, perishsong, transform, revival,
ohko, counter, endure, disable, semiinvuln. 기본값 = weather, hazards, protect, taunt, pivot, mega.

## 구조
| 파일 | 역할 |
|---|---|
| `pokesim/battle.py` | 배틀 엔진 (턴 진행, 데미지, 상태이상, 도구·특성, 로그, `observe()` 정보 은닉 관측) |
| `pokesim/rules.py` / `features.py` | 규칙 프리셋 / 기능 목록과 기능별 기술·특성·도구 매핑 |
| `pokesim/team.py` | `PokemonSet`, 실능치 계산, 파티 검증 |
| `pokesim/pool.py` | `RosterPool`: 입국 풀에서 개체·파티 샘플링 (모드 top1/topK/sample) |
| `pokesim/players.py` | `RandomPlayer`, `HeuristicPlayer`(기준선 AI), `HumanPlayer`(터미널 대전) |
| `sets/roster_mc_top30.json` | **1차 학습 풀**: M-C 원본 사용률 상위 30종 + 메가 6종, 기술 상위 8개, 사용자가 X 표시한 도구 47종 제외 (`_excluded_items`) |
| `sets/roster_mc_v1.json` | 이전 풀 (원본 66종 + 메가 20종, 기술 채용률 10% 이상) |
| `tools/build_roster_from_smogon.py` | Smogon 통계 + 선택 엑셀 → 풀 JSON (`--top-n`, `--top-k`) |
| `tools/validate_damage.py` | 데미지 공식을 @smogon/calc와 대조 검증 |

새 AI는 `players.Player`를 상속해 `choose_team / choose_action / choose_switch` 세 메서드만 구현하면 된다.
`battle.observe(side)`는 그 시점의 플레이어가 볼 수 있는 정보만 돌려준다 (상대 기술·도구·특성은 공개된 것만).
`battle.events`에는 학습용 구조화 기록(턴, 사이드, 행동)이 쌓인다.

풀 재생성:
```bash
python tools/build_roster_from_smogon.py data_raw/smogon <선택결과.xlsx> sets/roster_mc_top30.json --top-n 30 --top-k 8 --items-xlsx <도구선택.xlsx>
```

## 검증 (v0.2, top30 풀)
- 데미지: @smogon/calc 0.12 와 무작위 3,000건 비교, 2,802건 완전 일치. 나머지 198건은 모두 설명되는 차이:
  리베로/변환자재(실전에서는 기술 사용 시 타입이 바뀌지만 정적 계산 함수엔 미적용), 트릭플라워 확정 급소(실전 적용),
  연속기(계산기는 전타 합산), 폴터가이스트(계산기는 상대 도구 없으면 0), 더블펀처 펀치 판정(챔피언스 변경 반영)
- 퍼징: 모든 기능 켜고 랜덤 대전 3,000판 무예외
- 휴리스틱 vs 랜덤 1,000판: 937승 63패 (top1, 기본 기능)
- 속도: 1코어 기준 랜덤 약 350판/초, 휴리스틱 약 230판/초

## 알려진 한계
헤롱헤롱바디(헤롱헤롱) 미구현, 미러아머는 능력 하락 차단만(반사 없음), 플라워베일·심바이오시스는 싱글에서 효과 없음,
테라스탈 미구현. 데이터는 Showdown 공개 데이터와 Smogon(Showdown BSS) 사용률 통계이며 게임 데이터가 아니다.
