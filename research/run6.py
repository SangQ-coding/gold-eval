# -*- coding: utf-8 -*-
"""실험 6: 금리는 금값에 영향을 주는가 — 다시 검토.
run5는 '기준금리의 6개월 변화'만 봤다. 여기서는 시장 금리(미 10년 실질금리 DFII10, 10년 DGS10, 2년 DGS2)를
쓰고, (1) 같은 기간에 함께 움직이는가(동행) (2) 미리 알 수 있는가(선행) (3) 인상기/인하기 수익률을 나눠 본다.
자료: FRED csv (research/dl/*.csv, 공개하지 않음)."""
import os, sys, csv, statistics as st
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lab import load


def fred(name):
    out = {}
    with open(os.path.join(HERE, "dl", name + ".csv")) as f:
        for row in csv.reader(f):
            try:
                out[row[0]] = float(row[1])
            except (ValueError, IndexError):
                pass
    return out


R = load()
S = {n: fred(n) for n in ("DFII10", "DGS10", "DGS2", "T10YIE")}
# 금 거래일에 맞추고 빈 날은 직전 값으로
rows, last = [], {}
for r in R:
    for n, s in S.items():
        if r["d"] in s:
            last[n] = s[r["d"]]
    if len(last) == len(S) and r["d"] >= "2003-01-02":
        rows.append(dict(r, **last))
D = [r["d"] for r in rows]
G = [r["gc"] for r in rows]          # 국제 금(달러)
P = [r["P"] for r in rows]           # 원화 금
FF = [r["us"] or 0 for r in rows]    # 미 기준금리


def col(n):
    return [r[n] for r in rows]


RY, N10, N2, BE = col("DFII10"), col("DGS10"), col("DGS2"), col("T10YIE")


def pearson(a, b):
    ma, mb = st.mean(a), st.mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    return num / (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** .5


def beta(x, y):  # y = a + b x
    mx, my = st.mean(x), st.mean(y)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / sum((a - mx) ** 2 for a in x)


PER = [("2003~2012", "2003", "2013"), ("2013~2021", "2013", "2022"), ("2022~2026", "2022", "2100"), ("전체", "2003", "2100")]
RATES = [("실질금리 10년", RY), ("명목 10년", N10), ("명목 2년", N2), ("기대인플레", BE), ("기준금리", FF)]

print("== (1) 동행: 같은 기간 금리 변화(%p)와 금값(달러) 변화의 상관, 그리고 1%p 오를 때 금값 변화 ==")
for H in (20, 60):
    print(f"-- {H}거래일 단위(겹치지 않게) --")
    for name, X in RATES:
        out = []
        for pn, a, b in PER:
            ks = [k for k in range(H, len(rows), H) if a <= D[k] < b]
            dx = [X[k] - X[k - H] for k in ks]; dy = [G[k] / G[k - H] - 1 for k in ks]
            if st.pstdev(dx) == 0:
                out.append(f"{pn} -"); continue
            out.append(f"{pn} r={pearson(dx, dy):+.2f} β={beta(dx, dy) * 100:+.0f}%")
        print(f"  {name:8s} " + " | ".join(out))

print("\n== (2) 수준: 실질금리 수준과 금값(로그)의 상관 — 2022년 이후 관계가 깨졌는지 ==")
import math
for pn, a, b in PER:
    ks = [k for k in range(0, len(rows), 5) if a <= D[k] < b]
    print(f"  {pn}: r={pearson([RY[k] for k in ks], [math.log(G[k]) for k in ks]):+.2f}")
for y in range(2018, 2027):
    ks = [k for k in range(len(rows)) if D[k].startswith(str(y))]
    if ks:
        print(f"  {y}: 실질금리 {RY[ks[0]]:+.2f}→{RY[ks[-1]]:+.2f}  2년 {N2[ks[0]]:.2f}→{N2[ks[-1]]:.2f}  기준 {FF[ks[0]]:.2f}→{FF[ks[-1]]:.2f}  금($) {G[ks[0]]:,.0f}→{G[ks[-1]]:,.0f} ({G[ks[-1]] / G[ks[0]] - 1:+.0%})")


def rank(v):
    o = sorted(range(len(v)), key=lambda i: v[i]); r = [0] * len(v)
    for j, i in enumerate(o):
        r[i] = j
    return r


def rcorr(a, b):
    return pearson(rank(a), rank(b))


print("\n== (3) 선행: 지난 금리 변화로 앞으로의 금값(원화)을 맞힐 수 있는가 (순위상관, -면 '금리 오르면 이후 금 약세') ==")
for L in (60, 126):
    for H in (60, 120, 250):
        ks = [k for k in range(L, len(rows) - H, 5)]
        line = []
        for name, X in RATES:
            out = []
            for pn, a, b in PER[:3]:
                kk = [k for k in ks if a <= D[k] < b]
                out.append(f"{rcorr([X[k] - X[k - L] for k in kk], [P[k + H] / P[k] - 1 for k in kk]):+.2f}")
            line.append(f"{name} " + "/".join(out))
        print(f"  지난{L}일→다음{H}일: " + " | ".join(line))

print("\n== (4) 국면: 기준금리 인상기·동결·인하기의 금 연환산 수익률 (지난 6개월 기준금리 변화로 국면 판정) ==")
for pn, a, b in PER:
    acc = {"인상기": [], "동결": [], "인하기": []}
    for k in range(126, len(rows) - 1):
        if not (a <= D[k] < b):
            continue
        ch = FF[k] - FF[k - 126]
        g = "인상기" if ch > 0.1 else "인하기" if ch < -0.1 else "동결"
        acc[g].append(math.log(G[k + 1] / G[k]))
    print(f"  {pn}: " + " | ".join(f"{g} {math.exp(st.mean(v) * 252) - 1:+.0%} ({len(v) / 252:.1f}년)" for g, v in acc.items() if v))
print("  -- 시장금리 기준(지난 3개월 2년물 ±0.25%p) --")
for pn, a, b in PER:
    acc = {"상승": [], "횡보": [], "하락": []}
    for k in range(63, len(rows) - 1):
        if not (a <= D[k] < b):
            continue
        ch = N2[k] - N2[k - 63]
        g = "상승" if ch > .25 else "하락" if ch < -.25 else "횡보"
        acc[g].append(math.log(G[k + 1] / G[k]))
    print(f"  {pn}: " + " | ".join(f"{g} {math.exp(st.mean(v) * 252) - 1:+.0%} ({len(v) / 252:.1f}년)" for g, v in acc.items() if v))
