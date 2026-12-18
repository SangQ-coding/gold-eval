# -*- coding: utf-8 -*-
"""실험 2: 드물게 거래하는 하락 회피 규칙 + 학습 모델 필터, 고점 전후 행동, 신호 기반 분할매수."""
import os, sys, itertools, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lab import load, features, FEATS, fit_logit, prob, backtest, COSTS

START = "2008-01-01"
D = features(load())
dates = [r["d"] for r in D]; P = [r["P"] for r in D]
fi = lambda Y: next(k for k, d in enumerate(dates) if d >= f"{Y}-01-01")


def fmt(r):
    return f'{r["mult"]:6.2f}배 연{r["cagr"]*100:5.1f}% MDD{r["mdd"]*100:6.1f}% 거래{len(r["trades"])//2:3d}회 보유{r["inmkt"]*100:4.0f}%'


# ---- 학습 확률(H=120) 워크포워드
H = 120
prob120 = [None] * len(D)
for Y in range(2008, 2027):
    a = fi(Y); b = fi(Y + 1) if Y < 2026 else len(D)
    tr = list(range(0, a - H, 2))
    X = [[D[k]["f"][f] for f in FEATS] for k in tr]
    mu = [sum(c) / len(c) for c in zip(*X)]
    sd = [max(1e-9, st.pstdev(c)) for c in zip(*X)]
    Z = [[1.0] + [(v - m) / s for v, m, s in zip(x, mu, sd)] for x in X]
    w = fit_logit(Z, [1 if D[k + H]["P"] > D[k]["P"] else 0 for k in tr])
    for k in range(a, b):
        prob120[k] = prob(w, [1.0] + [(D[k]["f"][f] - m) / s for f, m, s in zip(FEATS, mu, sd)])


def ma(k, n):
    return sum(P[k - n + 1:k + 1]) / n


def crash_rule(stop, n, m, band, use_model=False):
    """보유 중: 진입 후 최고가 대비 stop 이상 하락하고 MA(n) 아래면 매도.
       미보유: MA(m)보다 band 이상 위로 올라오면 재매수 (학습 확률 필터 선택)."""
    pos, h, top = [], 1, P[0]
    for k in range(len(D)):
        if k < max(n, m):
            pos.append(1); continue
        if h:
            top = max(top, P[k])
            if P[k] < top * (1 - stop) and P[k] < ma(k, n) and (not use_model or (prob120[k] or .5) < .5):
                h = 0
        else:
            if P[k] > ma(k, m) * (1 + band) and (not use_model or (prob120[k] or .5) >= .5):
                h, top = 1, P[k]
        pos.append(h)
    return pos


grid = list(itertools.product((.1, .15, .2, .25), (100, 150, 200), (150, 200, 250), (.02, .05, .1), (False, True)))
cache = {g: crash_rule(*g) for g in grid}

for cn, c in COSTS.items():
    print(f"\n===== {cn} =====")
    print(f'{"보유":34s}', fmt(backtest(D, [1] * len(D), c, START)))
    # 연별 워크포워드 선택
    pos = [1] * len(D); picks = {}
    for Y in range(2008, 2027):
        a = fi(Y); b = fi(Y + 1) if Y < 2026 else len(D)
        best = max(grid, key=lambda g: backtest(D, cache[g], c, "2005-01-01", dates[a - 1])["mult"])
        picks[Y] = best; pos[a:b] = cache[best][a:b]
    r = backtest(D, pos, c, START)
    print(f'{"하락회피 규칙(연별 선택)":34s}', fmt(r))
    print("  선택 설정 2018~:", {y: picks[y] for y in range(2018, 2027)})
    print("  2024~ 거래:", [(d, t, round(p / 31.1035 * 3.75)) for d, t, p in r["trades"] if d >= "2024-01-01"])
    # 고정 설정 분포 (과최적화 점검)
    allm = sorted(backtest(D, cache[g], c, START)["mult"] for g in grid)
    print(f"  전체 {len(grid)}개 설정 결과 배수: 하위25% {allm[len(allm)//4]:.2f} · 중앙 {allm[len(allm)//2]:.2f} · 상위25% {allm[3*len(allm)//4]:.2f}")
    for g in [(.15, 200, 250, .05, False), (.2, 200, 250, .05, False), (.15, 200, 250, .05, True), (.2, 150, 200, .05, True), (.25, 200, 250, .1, False)]:
        rr = backtest(D, cache[g], c, START)
        print(f"  고정 {str(g):34s}", fmt(rr), "| 2024~:", [(d, t) for d, t, p in rr["trades"] if d >= "2024-01-01"])

# ---- 고점 전후 학습 확률
print("\n학습 확률(120일 뒤 상승 확률) 2025-10 ~ 2026-12, 월초:")
prev = None
for k, r in enumerate(D):
    if r["d"] >= "2025-10-01" and r["d"][:7] != prev:
        prev = r["d"][:7]
        print(" ", r["d"], f"금(원/돈) {P[k]/31.1035*3.75:,.0f}", f"확률 {prob120[k]:.2f}", f"52주고점대비 {r['f']['dd']*100:5.1f}%")

# ---- 신호 기반 분할매수 (매월 첫 거래일 같은 금액, 소매 비용)
print("\n분할매수 비교 (매월 100만원, 소매 매수비용 15%, 2008~ / 2016~ / 2024~):")
for start in ("2008-01-01", "2016-01-01", "2024-01-01"):
    out = {}
    for name in ("매월 같은 금액", "신호 가중"):
        oz = cash = paid = 0.0; prev = None
        for k, r in enumerate(D):
            if r["d"] < start:
                continue
            cash *= (1 + r["kr"] / 100) ** (1 / 252)
            if r["d"][:7] != prev:
                prev = r["d"][:7]; cash += 1e6; paid += 1e6
                if name == "매월 같은 금액":
                    amt = cash
                else:
                    p = prob120[k] or .5
                    amt = cash if p >= .6 else min(cash, 1e6) if p >= .45 else 0.0
                oz += amt / (P[k] * 1.15); cash -= amt
        val = oz * P[-1] + cash
        out[name] = (val / paid, oz)
    print(f"  {start}~: " + " · ".join(f"{n} 평가액/투입 {v:.2f}" for n, (v, oz) in out.items()))
