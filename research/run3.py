# -*- coding: utf-8 -*-
"""실험 3: 과열 매도 + 추세 붕괴 매도 + 되사기 규칙 (워크포워드, 비용 반영)."""
import os, sys, itertools, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lab import load, features, backtest, COSTS

START = "2008-01-01"
D = features(load())
dates = [r["d"] for r in D]; P = [r["P"] for r in D]
fi = lambda Y: next(k for k, d in enumerate(dates) if d >= f"{Y}-01-01")
MA = {n: [None] * len(P) for n in (50, 200, 250)}
for n in MA:
    s = 0.0
    for k in range(len(P)):
        s += P[k] - (P[k - n] if k >= n else 0)
        if k >= n - 1:
            MA[n][k] = s / n


def rule(heat_d200, heat_m20, stop, dip, wait):
    """보유 중 매도: ① 과열(200일선 대비 heat_d200 이상 + 20일 상승률 heat_m20 이상)
                    ② 추세 붕괴(진입 후 최고가 대비 stop 하락 + 200일선 아래)
       미보유 매수: ① 판 가격보다 dip 이상 싸지고 20일 흐름이 돌아섬
                    ② wait 거래일이 지났는데 판 가격 위로 다시 오르고 50일선>200일선 (상승 추세 복귀)"""
    pos, h, top, sp, sk = [], 1, P[0], None, 0
    for k, r in enumerate(D):
        f = r["f"]
        if h:
            top = max(top, P[k])
            if (f["d200"] >= heat_d200 and f["m20"] >= heat_m20) or (P[k] < top * (1 - stop) and P[k] < MA[200][k]):
                h, sp, sk = 0, P[k], k
        else:
            cheap = P[k] <= sp * (1 - dip) and f["m20"] > 0
            back = k - sk >= wait and P[k] > sp and MA[50][k] > MA[200][k] and f["d200"] < heat_d200 * .7
            if cheap or back:
                h, top = 1, P[k]
        pos.append(h)
    return pos


grid = list(itertools.product((.2, .25, .3), (.06, .08, .1), (.15, .2, .25), (.15, .2, .25), (40, 120)))
cache = {g: rule(*g) for g in grid}
summary = {}
for cn, c in COSTS.items():
    print(f"\n===== {cn} =====")
    hold = backtest(D, [1] * len(D), c, START)
    print("보유", f'{hold["mult"]:.2f}배 연{hold["cagr"]*100:.1f}% MDD{hold["mdd"]*100:.1f}%')
    pos = [1] * len(D); picks = {}
    for Y in range(2008, 2027):
        a = fi(Y); b = fi(Y + 1) if Y < 2026 else len(D)
        best = max(grid, key=lambda g: backtest(D, cache[g], c, "2005-01-01", dates[a - 1])["mult"])
        picks[Y] = best; pos[a:b] = cache[best][a:b]
    r = backtest(D, pos, c, START)
    print("과열·추세 규칙(연별 선택)", f'{r["mult"]:.2f}배 연{r["cagr"]*100:.1f}% MDD{r["mdd"]*100:.1f}% 거래{len(r["trades"])//2}회 보유{r["inmkt"]*100:.0f}%')
    print("  2026년 선택 설정:", picks[2026], " 2020~2025:", sorted(set(picks[y] for y in range(2020, 2026))))
    print("  전체 거래:", [(d, t, f"{p/31.1035*3.75:,.0f}") for d, t, p in r["trades"]])
    allm = sorted(backtest(D, cache[g], c, START)["mult"] for g in grid)
    print(f"  {len(grid)}개 설정 중 보유보다 나은 비율 {sum(m > hold['mult'] for m in allm)/len(allm)*100:.0f}% · 중앙 {allm[len(allm)//2]:.2f}배")
    # 최근 2년
    for g in [picks[2026]]:
        rr = backtest(D, cache[g], c, "2024-12-18")
        hh = backtest(D, [1] * len(D), c, "2024-12-18")
        print(f"  최근 2년(2024-12-18~): 규칙 {rr['mult']:.2f}배 vs 보유 {hh['mult']:.2f}배")
    summary[cn] = {"pick2026": picks[2026], "mult": r["mult"], "hold": hold["mult"], "mdd": r["mdd"], "hmdd": hold["mdd"]}
json.dump({k: {**v, "pick2026": list(v["pick2026"])} for k, v in summary.items()}, open(os.path.join(os.path.dirname(__file__), "run3.json"), "w"), ensure_ascii=False)
