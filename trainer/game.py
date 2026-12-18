"""동시 행동 게임 풀이: 승률표에서 '읽히지 않는' 혼합 전략을 구한다 (regret matching+)."""
import numpy as np


def solve(A, mask=None, iters=100):
    """A: (D, m, n) 내 승률표. D 는 상대 정보 가정의 수.
    나는 상대가 어떤 가정인지 모르므로 전략이 하나, 상대는 가정마다 전략을 따로 가진다.
    mask: (D, n) 그 가정에서 상대가 할 수 있는 행동. 반환: (내 전략, 상대 전략(D,n), 승률)"""
    D, m, n = A.shape
    if mask is None:
        mask = np.ones((D, n), bool)
    fm = mask.astype(np.float64)
    uni_y = fm / fm.sum(1, keepdims=True)
    A = A.astype(np.float64)
    rx, ry = np.zeros(m), np.zeros((D, n))
    sx, sy = np.zeros(m), np.zeros((D, n))
    x, y = np.full(m, 1 / m), uni_y
    for t in range(1, iters + 1):
        ux = (A @ y[:, :, None])[:, :, 0].mean(0)
        rx = np.maximum(rx + ux - x @ ux, 0)
        tot = rx.sum()
        x = rx / tot if tot > 1e-12 else np.full(m, 1 / m)
        uy = -(x @ A)
        ry = np.maximum(ry + uy - (y * uy).sum(1, keepdims=True), 0) * fm
        tot = ry.sum(1, keepdims=True)
        y = np.where(tot > 1e-12, ry / np.maximum(tot, 1e-12), uni_y)
        sx += t * x
        sy += t * y
    x, y = sx / sx.sum(), sy / sy.sum(1, keepdims=True)
    value = float((x @ (A @ y[:, :, None])[:, :, 0].T).mean())
    return x, y, value


def prune(x, floor=0.03):
    """계산 오차로 남은 아주 작은 확률은 0으로."""
    x = np.where(x < floor * x.max(), 0, x)
    return x / x.sum()
