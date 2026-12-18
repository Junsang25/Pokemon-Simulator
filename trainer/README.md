# trainer: 파이터 + 빌더 학습 코드

필요한 것: Python 3.12 이상, `numpy`, `torch` (CPU 버전으로 충분). 명령은 저장소 루트에서 실행한다.

## 실행

```powershell
python -m trainer.run --preset smoke
```
1분 정도 걸리는 동작 확인. 너무 짧아서 강해지지는 않는다.

```powershell
python -m trainer.run --preset stage1 --hours 8
```
1차 학습. 8시간이 지나면 그 세대까지만 하고 멈춘다. Ctrl+C 로 꺼도 되고, 같은 명령을 다시 실행하면 마지막으로 끝난 세대부터 이어서 한다.

```powershell
python -m trainer.play --run stage1
```
학습한 AI와 직접 대전. `--watch` 를 붙이면 AI끼리 두는 것을 승률과 함께 구경한다.

```powershell
python -m tests.test_trainer
```
코드 검사. 파이터가 상대의 숨은 정보를 엿보지 않는지도 여기서 확인한다.

## 결과 폴더

`C:\Users\<이름>\pokemon-ai-runs\<이름>` (용량이 커서 OneDrive와 저장소 밖에 둔다. `--out` 으로 변경 가능)

| 파일 | 내용 |
|---|---|
| `log.txt` | 세대별 진행 기록 |
| `상위파티.txt` | 빌더가 찾은 상위 10개 파티 |
| `state.json` | 이어하기 정보와 세대별 성적 |
| `nets/genNNN.npz` | 세대별 모델 |
| `data/` | 최근 5세대의 배틀 기록 (오래된 것은 자동 삭제) |

## 한 세대에 하는 일

1. **자가대전**: 현재 파이터끼리 3,000판. 20%는 과거 버전과 싸운다. 파티의 절반은 빌더가 만든 것, 절반은 M-C 통계 기반 무작위.
2. **신경망 학습**: 모든 턴의 상태에 실제 승패를 정답으로 붙여 가치망(승률)을, 탐색이 고른 확률을 정답으로 정책망(행동)을 학습한다.
3. **실력 평가**: 같은 파티로 자리를 바꿔 가며 기준선 AI, 직전 버전, 1세대와 겨룬다.
4. **빌더** (2세대마다): 1:1 상성표를 만들고, 파티 40개를 진화시킨다.

## 단계

| 프리셋 | 달라지는 것 |
|---|---|
| `stage1` | 풀 항목마다 대표 세트 1개 고정 (원본 30종 + 메가 6종) |
| `stage2` | 항목마다 상위 세트 4개. 상대 세트 추정이 중요해진다 |
| `stage3` | 빌더가 기술과 도구까지 바꿔 본다 |

다음 단계로 이어받기:
```powershell
python -m trainer.run --preset stage2 --init "$HOME\pokemon-ai-runs\stage1\nets\gen020.npz" --init-population "$HOME\pokemon-ai-runs\stage1\population.json"
```
도구·성격·능력포인트는 1단계부터 입력에 들어 있어서 모델을 그대로 이어서 학습할 수 있다.
엔진 기능을 더 켜려면 `--features default+trickroom` 처럼 주고 새 `--run` 이름을 쓴다.

## 파일

| 파일 | 역할 |
|---|---|
| `config.py` | 모든 설정 숫자 |
| `simlib.py` | pokesim 연결, 배틀 상태 복사 |
| `setpool.py` | 입국 풀에서 세트·파티 만들기, 상대 세트 가설의 출발점 |
| `belief.py` | 상대 숨은 정보 추정 |
| `encode.py` | 배틀 상태를 숫자로 변환 |
| `net.py` / `learn.py` | 가치망·정책망 / 학습 |
| `game.py` | 동시 행동 게임 풀이 (혼합 전략) |
| `fighter.py` | 파이터 |
| `preview.py` | 선출 60x60 승률표 |
| `builder.py` | 1:1 상성표와 파티 진화 |
| `arena.py` | 여러 프로세스로 배틀 돌리기 |
| `run.py` / `play.py` | 학습 실행 / 직접 대전 |

## 알려진 한계

- 탐색은 한 턴 앞까지만 보고 그 뒤는 가치망에 맡긴다.
- 상대 세트 추정은 드러난 기술·도구·특성·선출만 쓴다. 받은 데미지나 선공 여부로 좁히는 것은 아직 없다 (세트가 여러 개가 되는 2단계에서 필요).
- 상대의 교체 습관 같은 버릇은 기억하지 않는다. 혼합 전략은 상대가 최선을 다한다고 가정한다.
- Smogon 통계는 기술·도구·배분이 따로 집계되어 있어서, 대표 세트는 각각의 1위를 합친 근사치다. 구애 도구에는 변화기를 넣지 않는다.
