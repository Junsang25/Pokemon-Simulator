"""가치망(승률)과 정책망(행동 확률). 몸통을 공유하는 작은 신경망 하나다.

학습은 PyTorch 로, 배틀 중 계산은 numpy 로 한다 (배틀 프로세스마다 PyTorch 를 띄우지 않아 가볍다).
"""
import os

import numpy as np

from .encode import F_DYN, F_GLOBAL, F_STATIC, N_ACTIONS, N_TOKENS, VERSION

EMB, H1, MON, H2, H3 = 16, 160, 96, 256, 128
IN_MON = 7 * EMB + F_STATIC + F_DYN
IN_TRUNK = 4 * MON + F_GLOBAL


def build_torch():
    import torch
    from torch import nn

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.emb = nn.Embedding(N_TOKENS, EMB)
            nn.init.normal_(self.emb.weight, std=0.1)
            self.m1, self.m2 = nn.Linear(IN_MON, H1), nn.Linear(H1, MON)
            self.t1, self.t2 = nn.Linear(IN_TRUNK, H2), nn.Linear(H2, H3)
            self.value, self.policy = nn.Linear(H3, 1), nn.Linear(H3, N_ACTIONS - 2)
            # 벤치 교체는 그 포켓몬을 직접 보고 점수를 매긴다
            self.s1, self.s2 = nn.Linear(H3 + MON, 32), nn.Linear(32, 1)

        def forward(self, toks, stat, dyn, glob):
            x = torch.cat([self.emb(toks.long()).flatten(2), stat, dyn], -1)
            x = torch.relu(self.m2(torch.relu(self.m1(x))))
            bench = x[:, 1:3]
            x = torch.cat([x[:, 0], x[:, 1] + x[:, 2], x[:, 3], x[:, 4] + x[:, 5], glob], -1)
            x = torch.relu(self.t2(torch.relu(self.t1(x))))
            sw = [self.s2(torch.relu(self.s1(torch.cat([x, bench[:, k]], -1)))) for k in (0, 1)]
            return self.value(x)[:, 0], torch.cat([self.policy(x)] + sw, -1)

    return Net()


def save(net, path):
    arrays = {k: v.detach().cpu().numpy() for k, v in net.state_dict().items()}
    tmp = path + '.tmp.npz'
    np.savez(tmp, _version=VERSION, **arrays)
    os.replace(tmp, path)


def load_torch(path):
    import torch
    net = build_torch()
    with np.load(path) as z:
        _check(z, path)
        net.load_state_dict({k: torch.from_numpy(z[k].copy()) for k in z.files if k != '_version'})
    return net


def _check(z, path):
    if int(z['_version']) != VERSION:
        raise RuntimeError(f'{path} 는 예전 형식의 모델이라 지금 코드와 맞지 않아요. 새 --run 이름으로 다시 시작해 주세요.')


class NumpyNet:
    def __init__(self, path):
        with np.load(path) as z:
            _check(z, path)
            self.w = {k: z[k] for k in z.files if k != '_version'}

    def _lin(self, name, x):
        return x @ self.w[name + '.weight'].T + self.w[name + '.bias']

    def forward(self, toks, stat, dyn, glob, policy=False):
        n = len(toks)
        x = np.concatenate([self.w['emb.weight'][toks].reshape(n, 6, -1), stat, dyn], -1).reshape(n * 6, -1)
        x = np.maximum(self._lin('m1', x), 0)
        x = np.maximum(self._lin('m2', x), 0).reshape(n, 6, -1)
        bench = x[:, 1:3]
        x = np.concatenate([x[:, 0], x[:, 1] + x[:, 2], x[:, 3], x[:, 4] + x[:, 5], glob], -1)
        x = np.maximum(self._lin('t1', x), 0)
        x = np.maximum(self._lin('t2', x), 0)
        v = 1 / (1 + np.exp(-np.clip(self._lin('value', x)[:, 0], -20, 20)))
        if not policy:
            return v, None
        sw = [self._lin('s2', np.maximum(self._lin('s1', np.concatenate([x, bench[:, k]], -1)), 0)) for k in (0, 1)]
        return v, np.concatenate([self._lin('policy', x)] + sw, -1)


_cache = {}


def get_net(path):
    """프로세스마다 모델을 한 번만 읽는다."""
    if not path:
        return None
    if path not in _cache:
        if len(_cache) > 6:
            _cache.clear()
        _cache[path] = NumpyNet(path)
    return _cache[path]


def heuristic_value(toks, stat, dyn, glob):
    """아직 신경망이 없는 0세대용 승률 어림: 남은 HP, 마리 수, 전투 중 상성."""
    hp = dyn[:, :, 2]
    alive = dyn[:, :, 1]
    score = (hp[:, :3] + 0.6 * alive[:, :3]).sum(1) - (hp[:, 3:] + 0.6 * alive[:, 3:]).sum(1)
    mu = dyn[:, 0, -12:-8]
    score = score + 0.5 * (mu[:, 1] - mu[:, 2]) + 0.15 * mu[:, 3] * (alive[:, 0] * alive[:, 3])
    boost = dyn[:, :, 16:21].sum(2)
    score = score + 0.15 * (boost[:, 0] - boost[:, 3])
    score = score - 0.15 * (dyn[:, :3, 8:14].sum((1, 2)) - dyn[:, 3:, 8:14].sum((1, 2)))
    return 1 / (1 + np.exp(-1.3 * score))


def values(net, batch):
    return heuristic_value(*batch) if net is None else net.forward(*batch)[0]
