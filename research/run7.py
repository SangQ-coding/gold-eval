# -*- coding: utf-8 -*-
"""실험 7: 시장금리(미 2년물·10년 실질금리)를 매매 규칙과 적정성 점수에 넣으면 나아지는가.
후보는 미리 정한 몇 개만 비교한다(기준값 탐색 없음)."""
import os, sys, csv, statistics as st
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lab import load, backtest, COSTS


def fred(name):
    out = {}
    with open(os.path.join(HERE, "dl", name + ".csv")) as f:
        for row in csv.reader(f):
            try:
                out[row[0]] = float(row[1])
            except (ValueError, IndexError):
                pass
    return out


S = {"N2": fred("DGS2"), "RY": fred("DFII10")}
D, last = [], {}
for r in load():
    for n, s in S.items():
        if r["d"] in s:
            last[n] = s[r["d"]]
    if len(last) == 2:
        D.append(dict(r, **last))
P = [r["P"] for r in D]; N2 = [r["N2"] for r in D]; RY = [r["RY"] for r in D]
ma = lambda k, n: sum(P[k - n + 1:k + 1]) / n
d2 = lambda k: N2[k] - N2[k - 63]     # 지난 3개월 2년물 변화(%p)
dr = lambda k: RY[k] - RY[k - 63]     # 지난 3개월 실질금리 변화(%p)


def rule(early=None, gate=None):
    """현재 규칙(최고가 -20% & 200일선 아래 매도, 40일 뒤 250일선 +5% 위 재매수)에
    early(k, top): 추가 매도 조건, gate(k): 재매수 허용 조건을 더한다."""
    pos, h, top, sk = [], 1, P[0], -999
    for k in range(len(D)):
        if k >= 250:
            if h:
                top = max(top, P[k])
                if (P[k] < top * .8 and P[k] < ma(k, 200)) or (early and early(k, top)):
                    h, sk = 0, k
            elif k - sk >= 40 and P[k] > ma(k, 250) * 1.05 and (gate is None or gate(k)):
                h, top = 1, P[k]
        pos.append(h)
    return pos


V = {
    "현재 규칙": rule(),
    "+금리 급등 시 조기매도(-10%·200일선 아래·2년물 3개월 +0.5%p↑)":
        rule(early=lambda k, t: P[k] < t * .9 and P[k] < ma(k, 200) and d2(k) > .5),
    "+금리 오르는 동안 재매수 보류(2년물 3개월 변화 ≤0)": rule(gate=lambda k: d2(k) <= 0),
    "+둘 다": rule(early=lambda k, t: P[k] < t * .9 and P[k] < ma(k, 200) and d2(k) > .5, gate=lambda k: d2(k) <= 0),
    "+둘 다(실질금리 +0.4%p 기준)": rule(early=lambda k, t: P[k] < t * .9 and P[k] < ma(k, 200) and dr(k) > .4, gate=lambda k: dr(k) <= 0),
    "금리만: 2년물 3개월 +0.5%p↑ & 200일선 아래면 현금": [
        1 if k < 250 else (0 if d2(k) > .5 and P[k] < ma(k, 200) else 1) for k in range(len(D))],
}
PER = [("전체 2008~", "2008-01-01", None), ("2008~2012", "2008-01-01", "2012-12-31"), ("2013~2018", "2013-01-01", "2018-12-31"),
       ("2019~2023", "2019-01-01", "2023-12-31"), ("2024~", "2024-01-01", None), ("고점 2026-01-29에 샀다면", "2026-01-29", None)]
for cn, c in COSTS.items():
    print(f"\n===== 비용: {cn} =====")
    for vn, pos in V.items():
        out = [f"{pn} {backtest(D, pos, c, a, b)['mult']:.2f}" for pn, a, b in PER]
        r = backtest(D, pos, c, "2008-01-01")
        print(f"  {vn}\n     " + " | ".join(out) + f" | MDD {r['mdd'] * 100:.0f}% 거래 {len(r['trades'])}회")
for vn in ("현재 규칙", "+둘 다"):
    print(vn, "거래:", [(d, t) for d, t, p in backtest(D, V[vn], COSTS["KRX 금시장"], "2008-01-01")["trades"]])


# ---- 적정성 점수: 금리 요인을 더하면?
def rank(v):
    o = sorted(range(len(v)), key=lambda i: v[i]); r = [0] * len(v)
    for j, i in enumerate(o):
        r[i] = j
    return r


def rc(a, b):
    ra, rb = rank(a), rank(b); ma_, mb = st.mean(ra), st.mean(rb)
    return sum((x - ma_) * (y - mb) for x, y in zip(ra, rb)) / (sum((x - ma_) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** .5


cl = lambda v: max(-100, min(100, v))
trend = lambda k: cl((P[k] / ma(k, 200) - 1) * 500)
high = lambda k: cl(100 + (P[k] / max(P[max(0, k - 251):k + 1]) - 1) * 1000)
rate = lambda k: cl(-d2(k) * 200)       # 3개월 동안 2년물 0.5%p 오르면 -100
rrate = lambda k: cl(-dr(k) * 250)      # 실질금리 0.4%p 오르면 -100
SC = {"현재 점수(추세40·고점40)": lambda k: (40 * trend(k) + 40 * high(k)) / 80,
      "금리 요인 단독(2년물 변화)": rate,
      "금리 요인 단독(실질금리 변화)": rrate,
      "추세30·고점30·2년물40": lambda k: .3 * trend(k) + .3 * high(k) + .4 * rate(k),
      "추세35·고점35·2년물30": lambda k: .35 * trend(k) + .35 * high(k) + .3 * rate(k),
      "추세35·고점35·실질금리30": lambda k: .35 * trend(k) + .35 * high(k) + .3 * rrate(k)}
SP = [("2005~2012", "2005", "2013"), ("2013~2021", "2013", "2022"), ("2022~", "2022", "2100"), ("전체", "2005", "2100")]
for H in (60, 120):
    print(f"\n== 점수와 {H}거래일 뒤 원화 금 수익률의 순위상관 / 점수 상위20% vs 하위20% 평균 ==")
    ks = [k for k in range(260, len(D) - H, 5) if D[k]["d"] >= "2005"]
    fw = {k: P[k + H] / P[k] - 1 for k in ks}
    for sn, f in SC.items():
        out = [f"{pn} {rc([f(k) for k in ks if a <= D[k]['d'] < b], [fw[k] for k in ks if a <= D[k]['d'] < b]):+.2f}" for pn, a, b in SP]
        so = sorted(ks, key=f); n = len(so) // 5
        print(f"  {sn:26s} " + " | ".join(out) + f" | 상위 {st.mean(fw[k] for k in so[-n:]) * 100:+.1f}% 하위 {st.mean(fw[k] for k in so[:n]) * 100:+.1f}%")
k = len(D) - 1
print(f"\n오늘 {D[k]['d']}: 2년물 {N2[k]:.2f}% (3개월 {d2(k):+.2f}%p), 실질금리 {RY[k]:.2f}% (3개월 {dr(k):+.2f}%p)")
for sn, f in SC.items():
    print(f"  {sn}: {f(k):+.0f}")
