"""쌓인 배틀 기록으로 가치망·정책망을 학습한다 (PyTorch, GPU 가 있으면 GPU)."""
import glob
import os

import numpy as np

from .net import build_torch, load_torch, save

KEYS = ('toks', 'stat', 'dyn', 'glob', 'pi', 'mask', 'z', 'q')


def train(cfg, files, prev, out, log=print, seed=0):
    import torch
    import torch.nn.functional as F
    torch.manual_seed(seed)
    torch.set_num_threads(min(cfg.workers, os.cpu_count() or 1))
    dev = 'cuda' if torch.cuda.is_available() else 'cpu'
    parts = []
    for f in files:
        with np.load(f) as z:
            parts.append({k: z[k] for k in KEYS})
    rng = np.random.default_rng(seed)
    # 검증용은 최신 세대의 마지막 5%. 기록이 판 단위로 이어져 있어서 학습에 쓴 판과 거의 섞이지 않는다.
    last = parts[-1]
    cut = int(len(last['z']) * 0.95)
    val = {k: last[k][cut:] for k in KEYS}
    parts[-1] = {k: last[k][:cut] for k in KEYS}
    d = {k: np.concatenate([p[k] for p in parts]) for k in KEYS}
    n = len(d['z'])
    net = (load_torch(prev) if prev else build_torch()).to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
    per_epoch = max(1, n // cfg.batch_size)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, cfg.lr, total_steps=cfg.epochs * per_epoch + 1, pct_start=0.1)

    def batch(src, idx):
        t = {k: torch.from_numpy(src[k][idx]).to(dev) for k in KEYS}
        return {k: (v.float() if v.dtype == torch.float16 else v) for k, v in t.items()}

    def losses(b):
        v, logit = net(b['toks'], b['stat'], b['dyn'], b['glob'])
        target = (1 - cfg.value_mix) * b['z'] + cfg.value_mix * b['q']
        lv = F.binary_cross_entropy_with_logits(v, target)
        has = b['mask'].any(1)
        lp = torch.zeros((), device=v.device)
        if has.any():
            logp = F.log_softmax(logit[has].masked_fill(~b['mask'][has], -1e9), -1)
            lp = -(b['pi'][has] * logp.clamp(min=-30)).sum(1).mean()
        return v, lv, lp

    net.train()
    for ep in range(cfg.epochs):
        perm = rng.permutation(n)
        tv = tp = 0.0
        for i in range(per_epoch):
            _, lv, lp = losses(batch(d, np.sort(perm[i * cfg.batch_size:(i + 1) * cfg.batch_size])))
            opt.zero_grad()
            (lv + 0.5 * lp).backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            opt.step()
            sched.step()
            tv, tp = tv + lv.item(), tp + lp.item()
        log(f'  학습 {ep + 1}/{cfg.epochs}: 승률 오차 {tv / per_epoch:.4f}, 행동 오차 {tp / per_epoch:.4f}')
    net.eval()
    with torch.no_grad():
        v = torch.cat([losses(batch(val, np.arange(i, min(i + 4096, len(val['z'])))))[0]
                       for i in range(0, len(val['z']), 4096)]).sigmoid().cpu().numpy()
    decided = val['z'] != 0.5
    acc = float(((v > 0.5) == (val['z'] > 0.5))[decided].mean()) if decided.any() else float('nan')
    save(net, out)
    return {'samples': n, 'value_acc': round(acc, 4), 'value_brier': round(float(((v - val['z']) ** 2).mean()), 4),
            'device': dev}


def data_files(run, upto, k):
    """upto 세대까지의 기록 중 최근 k개."""
    files = sorted(glob.glob(os.path.join(run, 'data', 'gen*.npz')))
    return [f for f in files if int(os.path.basename(f)[3:6]) <= upto][-k:]
