# -*- coding: utf-8 -*-
"""실험 4: 미리 정한 후보만 기간별로 비교 (추가 탐색 없음)."""
import os, sys, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lab import load, features, FEATS, fit_logit, prob, backtest, COSTS

D = features(load())
dates = [r["d"] for r in D]; P = [r["P"] for r in D]
fi = lambda Y: next(k for k, d in enumerate(dates) if d >= f"{Y}-01-01")
ma = lambda k, n: sum(P[k - n + 1:k + 1]) / n

# B. 추세 붕괴 규칙: 진입 후 최고가 대비 20% 하락 + 200일선 아래면 매도, 250일선 +5% 위로 오면 재매수
posB, h, top = [], 1, P[0]
for k in range(len(D)):
    if k >= 250:
        if h:
            top = max(top, P[k])
            if P[k] < top * .8 and P[k] < ma(k, 200):
                h = 0
        elif P[k] > ma(k, 250) * 1.05:
            h, top = 1, P[k]
    posB.append(h)

# C. 학습 모델 (120일 뒤 상승 확률, 연 단위 재학습, 0.6 이상 매수 / 0.4 미만 매도)
H = 120; pC = [None] * len(D)
for Y in range(2008, 2027):
    a = fi(Y); b = fi(Y + 1) if Y < 2026 else len(D)
    tr = list(range(0, a - H, 2))
    X = [[D[k]["f"][f] for f in FEATS] for k in tr]
    mu = [sum(c) / len(c) for c in zip(*X)]; sd = [max(1e-9, st.pstdev(c)) for c in zip(*X)]
    w = fit_logit([[1.0] + [(v - m) / s for v, m, s in zip(x, mu, sd)] for x in X], [1 if P[k + H] > P[k] else 0 for k in tr])
    for k in range(a, b):
        pC[k] = prob(w, [1.0] + [(D[k]["f"][f] - m) / s for f, m, s in zip(FEATS, mu, sd)])
posC, h = [], 1
for v in pC:
    if v is not None:
        h = 1 if v >= .6 else 0 if v < .4 else h
    posC.append(h)

S = {"A 보유": [1] * len(D), "B 추세붕괴 매도": posB, "C 학습모델": posC}
PER = [("전체 2008~2026", "2008-01-01", None), ("하락장 2011-09~2015-12", "2011-09-01", "2015-12-31"),
       ("하락장 2020-08~2022-10", "2020-08-01", "2022-10-31"), ("상승장 2019-01~2020-07", "2019-01-01", "2020-07-31"),
       ("상승장 2024-01~2026-01", "2024-01-01", "2026-01-29"), ("최근 고점 후 2026-01-29~", "2026-01-29", None)]
for cn, c in COSTS.items():
    print(f"\n===== 비용: {cn} =====")
    for pn, a, b in PER:
        line = []
        for sn, pos in S.items():
            # 기간 시작 시점에 보유 상태를 그대로 이어받도록: 기간 첫날 전략 상태로 시작 (시작 비용 1회)
            r = backtest(D, pos, c, a, b)
            line.append(f"{sn} {r['mult']:.2f}배(MDD {r['mdd']*100:.0f}%)")
        print(f"  {pn:24s} " + " | ".join(line))
print("\nB 거래 내역:", [(d, t, f"{p/31.1035*3.75:,.0f}원/돈") for d, t, p in backtest(D, posB, COSTS['KRX 금시장'], '2008-01-01')['trades']])
print("C 2026년 확률(월초):", [(r["d"], round(pC[k], 2)) for k, r in enumerate(D) if r["d"] >= "2026-01-01" and (k == 0 or D[k-1]["d"][:7] != r["d"][:7])])
k = len(D) - 1
print(f"\n오늘 {D[k]['d']}: B 상태 {'보유' if posB[k] else '매도(현금)'} · 200일선 {ma(k,200)/31.1035*3.75:,.0f} · 250일선+5% {ma(k,250)*1.05/31.1035*3.75:,.0f} · 현재 {P[k]/31.1035*3.75:,.0f} (원/돈, 국제 환산)")
print(f"C 오늘 확률 {pC[k]:.2f}")
