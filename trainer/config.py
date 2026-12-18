"""학습 설정. 숫자를 바꾸고 싶으면 이 파일만 고치면 된다."""
import os
from dataclasses import dataclass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def default_run_dir():
    # 코드 폴더가 OneDrive 안에 있으면 학습 데이터가 전부 동기화되므로, 결과는 홈 폴더 밑에 따로 둔다.
    return os.path.join(os.path.expanduser('~'), 'pokemon-ai-runs')


@dataclass
class Config:
    name: str = 'stage1'
    stage: int = 1               # 1: 대표 세트 1개 고정, 2: 상위 3세트, 3: 빌더가 기술·도구까지 변경
    features: str = 'default'    # 엔진에서 켤 기능 (pokesim/features.py). 예: 'default+trickroom', 'all'
    workers: int = 16            # 동시에 돌릴 배틀 프로세스 수

    # --- 자가대전 (파이터) ---
    generations: int = 20
    games_per_gen: int = 3000
    past_opponent_rate: float = 0.2   # 과거 버전과 싸우는 판의 비율
    population_rate: float = 0.5      # 빌더가 만든 파티를 쓰는 비율 (나머지는 통계 기반 무작위 파티)
    dets: int = 3                # 상대의 숨은 정보를 몇 가지로 가정해 볼지
    solver_iters: int = 100      # 혼합 전략 계산 반복 수
    explore: float = 0.05        # 학습 중 무작위 행동 비율

    # --- 신경망 학습 ---
    buffer_gens: int = 5         # 최근 몇 세대의 데이터를 쓸지
    epochs: int = 4
    batch_size: int = 1024
    lr: float = 1e-3
    weight_decay: float = 1e-4
    value_mix: float = 0.3       # 정답 = (1-mix)*실제 승패 + mix*탐색이 계산한 승률

    # --- 평가 ---
    eval_games: int = 400

    # --- 빌더 ---
    builder_every: int = 2       # 몇 세대마다 빌더를 돌릴지
    population: int = 40
    evolve_rounds: int = 5
    games_per_team: int = 60     # 한 라운드에 파티당 실제로 싸우는 판 수
    candidates: int = 400        # 1:1 상성표로 미리 걸러 볼 새 파티 수
    meta_teams: int = 60         # 통계 기반 상대 파티 수
    matchup_games: int = 10      # 1:1 상성표에서 한 쌍당 판 수


PRESETS = {
    'smoke': Config(name='smoke', workers=8, generations=2, games_per_gen=80, dets=2, epochs=2, eval_games=40,
                    builder_every=1, population=8, evolve_rounds=1, games_per_team=6, candidates=40,
                    meta_teams=10, matchup_games=1),
    'stage1': Config(),
    'stage2': Config(name='stage2', stage=2, dets=5),
    'stage3': Config(name='stage3', stage=3, dets=5, games_per_team=100),
}
