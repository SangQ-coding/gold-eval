# -*- coding: utf-8 -*-
"""실험 1: 보유 전략 / 학습 모델(로지스틱) / 추세 규칙을 워크포워드로 비교."""
import json, math, os, sys, itertools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lab import load, features, FEATS, fit_logit, prob, backtest, COSTS

START = "2008-01-01"
D = features(load())
dates = [r["d"] for r in D]
print("days", len(D), D[0]["d"], D[-1]["d"])


def first_idx(year):
    return next(k for k, d in enumerate(dates) if d >= f"{year}-01-01")


def fmt(r):
    return f'{r["mult"]:6.2f}배  연{r["cagr"]*100:5.1f}%  MDD {r["mdd"]*100:6.1f}%  거래 {len(r["trades"])//2:3d}회  보유 {r["inmkt"]*100:4.0f}%'


# ---------------- 1. 보유
res = {}
for cn, c in COSTS.items():
    res[("보유", cn)] = backtest(D, [1] * len(D), c, START)

# ---------------- 2. 학습 모델 (예측 기간 H, 연 단위 재학습)
probs = {}
for H in (20, 60, 120):
    p = [None] * len(D)
    for Y in range(2008, 2027):
        a = first_idx(Y); b = first_idx(Y + 1) if Y < 2026 else len(D)
        tr = [k for k in range(0, a - H, 2)]
        X = [[r for r in (D[k]["f"][f] for f in FEATS)] for k in tr]
        mu = [sum(c) / len(c) for c in zip(*X)]
        sd = [max(1e-9, (sum((v - m) ** 2 for v in c) / len(c)) ** .5) for c, m in zip(zip(*X), mu)]
        Z = [[1.0] + [(v - m) / s for v, m, s in zip(x, mu, sd)] for x in X]
        y = [1 if D[k + H]["P"] > D[k]["P"] else 0 for k in tr]
        w = fit_logit(Z, y)
        for k in range(a, b):
            x = [D[k]["f"][f] for f in FEATS]
            p[k] = prob(w, [1.0] + [(v - m) / s for v, m, s in zip(x, mu, sd)])
        if Y == 2026:
            probs[f"w{H}"] = dict(zip(["const"] + FEATS, [round(v, 3) for v in w]))
    probs[H] = p
    for (hi, lo) in [(0.5, 0.5), (0.55, 0.45), (0.6, 0.45), (0.6, 0.4), (0.65, 0.45), (0.65, 0.4), (0.7, 0.4)]:
        pos, h = [], 0
        for v in p:
            if v is not None:
                h = 1 if v >= hi else 0 if v < lo else h
            pos.append(h)
        for cn, c in COSTS.items():
            res[(f"학습H{H} 진입{hi}/청산{lo}", cn)] = backtest(D, pos, c, START)


# ---------------- 3. 추세 규칙 (해마다 과거만 보고 설정 선택)
P = [r["P"] for r in D]


def rule_pos(n, band, stop):
    pos, h, top = [], 0, 0
    for k in range(len(D)):
        if k < n:
            pos.append(0); continue
        ma = sum(P[k - n + 1:k + 1]) / n
        if h:
            top = max(top, P[k])
            if P[k] < ma * (1 - band) or (stop and P[k] < top * (1 - stop)):
                h = 0
        elif P[k] > ma * (1 + band):
            h, top = 1, P[k]
        pos.append(h)
    return pos


grid = list(itertools.product((50, 100, 150, 200, 250), (0, .02, .05), (None, .1, .15, .2)))
rp = {g: rule_pos(*g) for g in grid}
for cn, c in COSTS.items():
    pos, chosen = [0] * len(D), {}
    for Y in range(2008, 2027):
        a = first_idx(Y); b = first_idx(Y + 1) if Y < 2026 else len(D)
        best = max(grid, key=lambda g: backtest(D, rp[g], c, "2005-01-01", dates[a - 1])["mult"])
        chosen[Y] = best
        pos[a:b] = rp[best][a:b]
    res[("추세규칙(연별 선택)", cn)] = backtest(D, pos, c, START)
    print(cn, "연별 선택된 설정:", {y: g for y, g in chosen.items() if y >= 2020})
    for g in [(200, 0, None), (200, .02, None), (100, 0, None), (150, .02, .15), (200, 0, .15), (250, .02, .2)]:
        res[(f"추세 MA{g[0]} 밴드{g[1]} 손절{g[2]}", cn)] = backtest(D, rp[g], c, START)

for cn in COSTS:
    print(f"\n=== 비용: {cn} · {START}~ ===")
    for (name, c2), r in res.items():
        if c2 == cn:
            print(f"{name:32s} {fmt(r)}")

json.dump({"w60": probs.get("w60"), "w120": probs.get("w120"), "w20": probs.get("w20")}, open(os.path.join(os.path.dirname(__file__), "weights1.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(probs.get("w60"), ensure_ascii=False))
