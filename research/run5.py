# -*- coding: utf-8 -*-
"""실험 5: 기존 '가격 적정성' 요인들이 실제로 앞으로의 수익을 맞혔는가.
요인 점수(페이지 산식 그대로)와 60/120/250거래일 뒤 수익률의 순위 상관, 상·하위 20% 평균 수익률."""
import os, sys, json, datetime as dt, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lab import load

R = load()
P = [r["P"] for r in R]; G = [r["gc"] for r in R]; FX = [r["fx"] for r in R]
US = [r["us"] for r in R]; KR = [r["kr"] for r in R]
clamp = lambda v: max(-100, min(100, v))


def ma(a, k, n):
    return sum(a[k - n + 1:k + 1]) / n


def rank(v):
    o = sorted(range(len(v)), key=lambda i: v[i]); r = [0] * len(v)
    for j, i in enumerate(o):
        r[i] = j
    return r


def corr(a, b):
    ra, rb = rank(a), rank(b); ma_, mb = st.mean(ra), st.mean(rb)
    num = sum((x - ma_) * (y - mb) for x, y in zip(ra, rb))
    return num / (sum((x - ma_) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** .5


F = {
    "환율 수준(1년 평균보다 높으면 매도)": lambda k: clamp(-(FX[k] / ma(FX, k, 252) - 1) * 1000),
    "미국 금리 방향(오르면 매도)": lambda k: clamp(-((US[k] or 0) - (US[k - 126] or 0)) * 100),
    "한국 금리 방향(오르면 매도)": lambda k: clamp(-(KR[k] - KR[k - 126]) * 100),
    "200일 평균 위치(높으면 매도)": lambda k: clamp(-(G[k] / ma(G, k, 200) - 1) * 500),
}
W = {"환율 수준(1년 평균보다 높으면 매도)": 20, "미국 금리 방향(오르면 매도)": 20, "한국 금리 방향(오르면 매도)": 10, "200일 평균 위치(높으면 매도)": 20}
F["기존 종합(프리미엄 제외)"] = lambda k: sum(W[n] * F[n](k) for n in W) / sum(W.values())
# 대안: 추세를 따르는 쪽
F["대안: 200일 평균 위(추세 추종)"] = lambda k: clamp((P[k] / ma(P, k, 200) - 1) * 500)
F["대안: 52주 고점 대비 낙폭(작을수록 매수)"] = lambda k: clamp((P[k] / max(P[k - 251:k + 1]) - 1) * -(-500))

start = next(k for k, r in enumerate(R) if r["d"] >= "2005-01-01")
PER = [("전체 2005~", "2005", "2100"), ("2005~2012", "2005", "2013"), ("2013~2019", "2013", "2020"), ("2020~", "2020", "2100")]
for H in (60, 120, 250):
    print(f"\n=== {H}거래일 뒤 수익률과의 순위 상관 (+면 점수가 높을수록 실제로 더 올랐음) ===")
    ks = [k for k in range(max(start, 260), len(R) - H)]
    fwd = {k: P[k + H] / P[k] - 1 for k in ks}
    for name, f in F.items():
        out = []
        for pn, a, b in PER:
            kk = [k for k in ks[::5] if a <= R[k]["d"] < b]
            out.append(f"{pn} {corr([f(k) for k in kk], [fwd[k] for k in kk]):+.2f}")
        kk = ks[::5]; sc = sorted(kk, key=lambda k: f(k)); n = len(sc) // 5
        hi = st.mean(fwd[k] for k in sc[-n:]) * 100; lo = st.mean(fwd[k] for k in sc[:n]) * 100
        print(f"  {name:28s} " + " | ".join(out) + f" | 상위20% {hi:+.1f}% vs 하위20% {lo:+.1f}%")

# 국내 프리미엄: 한국금거래소 3년치로 '프리미엄이 높을 때 사면 그만큼 손해인가' 점검
k3 = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "kgx3y.json")))
dom, intl = k3["dom"], k3["intl"]
idays = sorted(intl)
rows = []
for d in sorted(dom):
    if d not in intl:
        continue
    i = intl[d]; ig = (i["iBuy"] + i["iSell"]) / 2 * i["fx"] / 31.1035 * 3.75
    dm = (dom[d]["dBuy"] / 1.1 + dom[d]["dSell"]) / 2
    rows.append((d, dm / ig - 1, dom[d]["dBuy"], dom[d]["dSell"], ig))
print("\n=== 국내 프리미엄 (한국금거래소, %d일) ===" % len(rows))
for H in (20, 60, 120):
    ks = list(range(250, len(rows) - H))
    z = []
    for k in ks:
        past = [r[1] for r in rows[k - 250:k + 1]]
        z.append((rows[k][1] - st.mean(past)) / (st.pstdev(past) or 1))
    dp = [rows[k + H][1] - rows[k][1] for k in ks]                       # 프리미엄의 변화
    rel = [(rows[k + H][3] / rows[k][2]) / (rows[k + H][4] / rows[k][4]) - 1 for k in ks]  # 소매로 사서 판 결과 − 국제가 변화
    print(f"  {H}일: 프리미엄 높음 → 이후 프리미엄 변화 상관 {corr(z, dp):+.2f} · 소매 성과(국제 대비) 상관 {corr(z, rel):+.2f}"
          f" · 높을 때(z>1) 국제 대비 {st.mean(r for r, zz in zip(rel, z) if zz > 1)*100:+.1f}% vs 낮을 때(z<-1) {st.mean(r for r, zz in zip(rel, z) if zz < -1)*100:+.1f}%")

# ---- 새 점수 후보: 추세 + 52주 고점 대비 위치 (프리미엄은 3년치뿐이라 따로)
tr = lambda k: clamp((P[k] / ma(P, k, 200) - 1) * 500)
hi = lambda k: clamp(100 + (P[k] / max(P[k - 251:k + 1]) - 1) * 1000)
NEW = {"새 점수(추세 50 + 고점 위치 50)": lambda k: (tr(k) + hi(k)) / 2, "기존 종합(프리미엄 제외)": F["기존 종합(프리미엄 제외)"]}
print()
for H in (60, 120, 250):
    ks = [k for k in range(max(start, 260), len(R) - H)]
    fwd = {k: P[k + H] / P[k] - 1 for k in ks}
    for name, f in NEW.items():
        out = []
        for pn, a, b in PER:
            kk = [k for k in ks[::5] if a <= R[k]["d"] < b]
            out.append(f"{pn} {corr([f(k) for k in kk], [fwd[k] for k in kk]):+.2f}")
        # 점수 구간별 평균 수익
        kk = ks[::5]
        band = {"55 이상(매수 쪽)": [fwd[k] for k in kk if (f(k) + 100) / 2 >= 55], "45~55(중립)": [fwd[k] for k in kk if 45 <= (f(k) + 100) / 2 < 55], "45 미만(매도 쪽)": [fwd[k] for k in kk if (f(k) + 100) / 2 < 45]}
        print(f"  {H}일 {name:24s} " + " | ".join(out) + " || " + " · ".join(f"{b} 평균 {st.mean(v)*100:+.1f}% ({len(v)})" for b, v in band.items() if v))
print("\n새 점수의 매수 % (월초):")
prev = None
for k, r in enumerate(R):
    if r["d"] >= "2025-06-01" and r["d"][:7] != prev:
        prev = r["d"][:7]
        print(f"  {r['d']} 원/돈 {P[k]/31.1035*3.75:,.0f} 추세 {tr(k):+.0f} 고점위치 {hi(k):+.0f} → 매수 {round(((tr(k)+hi(k))/2+100)/2)}% | 기존(프리미엄 제외) {round((F['기존 종합(프리미엄 제외)'](k)+100)/2)}%")
