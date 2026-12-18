# -*- coding: utf-8 -*-
"""금 매수·매도 기준 연구: 특징 계산, 워크포워드 학습, 비용 반영 백테스트 (표준 라이브러리만)."""
import json, math, os, sys, datetime as dt, statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import gold  # noqa: E402

# ------------------------------------------------------------ 데이터
def load():
    y = json.load(open(os.path.join(HERE, "yahoo.json")))
    us = json.load(open(os.path.join(HERE, "us.json")))
    krf = os.path.join(HERE, "kr.json")
    if not os.path.exists(krf):
        json.dump(gold.fetch_kr_rates()[0], open(krf, "w"))
    kr = json.load(open(krf))
    gc, fx = y["gc"], y["fx"]
    days = sorted(d for d in gc if d >= "2003-12-01")
    usl = [(d, (t or f)) for d, f, t, _ in us if f is not None]
    rows, lastfx = [], None
    ui = ki = 0
    usv = krv = None
    for d in days:
        lastfx = fx.get(d, lastfx)
        if lastfx is None:
            continue
        while ui < len(usl) and usl[ui][0] <= d:
            usv = usl[ui][1]; ui += 1
        while ki < len(kr) and kr[ki][0] <= d:
            krv = kr[ki][1]; ki += 1
        rows.append({"d": d, "gc": gc[d], "fx": lastfx, "P": gc[d] * lastfx, "us": usv, "kr": krv or 3.0})
    return rows


# ------------------------------------------------------------ 특징
def rsi(p, n=14):
    g = l = 0.0
    for a, b in zip(p[-n - 1:-1], p[-n:]):
        ch = b - a
        g += max(ch, 0); l += max(-ch, 0)
    return 100 - 100 / (1 + g / l) if l else 100.0


FEATS = ["m20", "m60", "m120", "m250", "d50", "d200", "x50_200", "dd", "vol", "rsi", "fxd", "g60", "us6", "kr6"]


def features(rows):
    P = [r["P"] for r in rows]; FX = [r["fx"] for r in rows]; G = [r["gc"] for r in rows]
    lr = [0.0] + [math.log(P[i] / P[i - 1]) for i in range(1, len(P))]
    out = []
    for i, r in enumerate(rows):
        if i < 260:
            continue
        ma = lambda arr, n: sum(arr[i - n + 1:i + 1]) / n
        m50, m200 = ma(P, 50), ma(P, 200)
        f = {
            "m20": math.log(P[i] / P[i - 20]), "m60": math.log(P[i] / P[i - 60]),
            "m120": math.log(P[i] / P[i - 120]), "m250": math.log(P[i] / P[i - 250]),
            "d50": P[i] / m50 - 1, "d200": P[i] / m200 - 1, "x50_200": m50 / m200 - 1,
            "dd": P[i] / max(P[i - 251:i + 1]) - 1,
            "vol": st.pstdev(lr[i - 19:i + 1]) * math.sqrt(252),
            "rsi": rsi(P[: i + 1]) / 100,
            "fxd": FX[i] / ma(FX, 250) - 1, "g60": math.log(G[i] / G[i - 60]),
            "us6": r["us"] - rows[i - 126]["us"], "kr6": r["kr"] - rows[i - 126]["kr"],
        }
        out.append({**r, "i": i, "f": f})
    return out


# ------------------------------------------------------------ 로지스틱 회귀 (뉴턴법 + L2)
def solve(A, b):
    n = len(b); M = [row[:] + [b[k]] for k, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c])); M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c and M[c][c]:
                fct = M[r][c] / M[c][c]
                for k in range(c, n + 1):
                    M[r][k] -= fct * M[c][k]
    return [M[k][n] / M[k][k] for k in range(n)]


def fit_logit(X, y, lam=5.0, it=12):
    k = len(X[0]); w = [0.0] * k
    for _ in range(it):
        H = [[0.0] * k for _ in range(k)]; g = [0.0] * k
        for x, t in zip(X, y):
            z = sum(a * b for a, b in zip(w, x)); p = 1 / (1 + math.exp(-max(-30, min(30, z))))
            s = p * (1 - p)
            for a in range(k):
                g[a] += (p - t) * x[a]
                xa = s * x[a]
                for b in range(a, k):
                    H[a][b] += xa * x[b]
        for a in range(k):
            for b in range(a):
                H[a][b] = H[b][a]
            if a:  # 절편 제외 L2
                H[a][a] += lam; g[a] += lam * w[a]
        step = solve(H, g)
        w = [a - b for a, b in zip(w, step)]
    return w


def prob(w, x):
    z = sum(a * b for a, b in zip(w, x)); return 1 / (1 + math.exp(-max(-30, min(30, z))))


# ------------------------------------------------------------ 백테스트
COSTS = {"소매(한국금거래소)": (0.15, 0.0), "KRX 금시장": (0.003, 0.003)}


def backtest(D, pos, cost, start, end=None):
    """pos[k]: k일 종가 기준 다음 날 보유 여부. 현금은 한국 기준금리로 운용."""
    cb, cs = cost
    eq, hold, peak, mdd, trades, inmkt, n = 1.0, 0, 1.0, 0.0, [], 0, 0
    seq = [k for k, r in enumerate(D) if r["d"] >= start and (end is None or r["d"] <= end)]
    for a, b in zip(seq, seq[1:]):
        want = pos[a]
        if want != hold:
            eq *= (1 / (1 + cb)) if want else (1 - cs)
            trades.append((D[a]["d"], "매수" if want else "매도", D[a]["P"]))
            hold = want
        days = (dt.date.fromisoformat(D[b]["d"]) - dt.date.fromisoformat(D[a]["d"])).days
        eq *= D[b]["P"] / D[a]["P"] if hold else (1 + D[a]["kr"] / 100) ** (days / 365)
        inmkt += hold; n += 1
        peak = max(peak, eq); mdd = min(mdd, eq / peak - 1)
    if hold:  # 끝에 평가: 팔 때 비용 반영
        eq *= (1 - cs)
    yrs = (dt.date.fromisoformat(D[seq[-1]]["d"]) - dt.date.fromisoformat(D[seq[0]]["d"])).days / 365.25
    return {"mult": eq, "cagr": eq ** (1 / yrs) - 1 if yrs > 0 else 0, "mdd": mdd, "trades": trades,
            "inmkt": inmkt / max(n, 1)}
