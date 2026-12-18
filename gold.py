# -*- coding: utf-8 -*-
"""
금 가격 적정성 평가 (개인용)

- 하루 한 번 아래 값을 모아 data.json에 저장합니다.
    국내 금 시세  : 한국금거래소 순금 1돈(3.75g) 내가 살 때(부가세 포함)·내가 팔 때
    국제 금 시세  : 한국금거래소가 함께 보여주는 XAU/USD 살 때(Ask)·팔 때(Bid)
    원/달러 환율  : 과거 = 한국금거래소 일별 환율, 오늘 = Yahoo Finance KRW=X
    한국 기준금리 : 한국은행 기준금리 변동 내역 (실패하면 ECOS)
    미국 기준금리 : 뉴욕 연준 EFFR 자료의 목표 범위
- 처음 실행할 때 최근 3년치를 한 번에 받아 표를 채우고, 이후에는 매일 오늘 값을 더합니다.
- 실행하면 http://localhost:8766 에서 화면을 볼 수 있습니다.
- "python gold.py --collect" 는 수집만 하고 끝납니다.
- "--publish" 를 붙이면 수집한 data.json을 GitHub 저장소에 올려 웹 주소(GitHub Pages)도 갱신합니다.
  한국금거래소가 해외 서버(GitHub Actions)의 접속을 막기 때문에, 수집은 국내 PC에서 하고 결과만 올립니다.

Python 기본 기능만 사용하므로 추가 설치가 필요 없습니다.
"""
import datetime as dt
import http.server
import json
import os
import re
import socketserver
import statistics
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(HERE, "data.json")
PORT = 8766

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
KGX = "https://www.koreagoldx.co.kr"
BOK_RATE_URL = "https://www.bok.or.kr/portal/singl/baseRate/list.do?dataSeCd=01&menuNo=200643"
ECOS_KEY = os.environ.get("ECOS_API_KEY") or "sample"   # 키가 없으면 ECOS 공개 샘플 키(최대 10줄)
NYFED_URL = "https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate={}&endDate={}"
UST_URL = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
           "{0}/all?type=daily_treasury_yield_curve&field_tdr_date_value={0}&page&_format=csv")
YAHOO_FX ="https://query1.finance.yahoo.com/v8/finance/chart/KRW=X?range=5d&interval=1d"

OZ, DON, VAT = 31.1035, 3.75, 1.1
KEEP_DAYS = 2 * 365          # 화면에 남길 기간 (기준값 계산에는 3년치를 씀)
COLLECT_HOUR = 11            # 이 시각 이후에 그날 값을 가져옴 (한국금거래소 오전 고시 뒤)
MIN_MANUAL_GAP_MIN = 30
PUBLISH = "--publish" in sys.argv   # 수집 후 GitHub에 올릴지

state = {"running": False, "last_error": None, "progress": ""}
lock = threading.Lock()


# ---------------------------------------------------------------- 공통
def http_get(url, data=None, headers=None, timeout=40):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept-Language": "ko-KR", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def kgx_post(path, form=None):
    body = urllib.parse.urlencode(form or {}).encode()
    return json.loads(http_get(KGX + path, data=body, headers={
        "X-Requested-With": "XMLHttpRequest", "Referer": KGX + "/",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "Accept": "application/json"}))


def step_value(series, day):
    """(날짜, 값) 오름차순 목록에서 day 당일 또는 그 이전 마지막 값."""
    v = None
    for d, val in series:
        if d <= day:
            v = val
        else:
            break
    return v


def log(msg):
    state["progress"] = msg
    print("  " + msg, flush=True)


# ---------------------------------------------------------------- 출처별 수집
def fetch_kgx_live():
    d = kgx_post("/api/main")
    op = d["officialPrice4"]
    au = next(m for m in d["marketPriceList"] if m["type"] == "au")
    return {"time": op["date"], "dBuy": int(op["s_pure"]), "dSell": int(op["p_pure"]),
            "iBuy": float(au["ask"]), "iSell": float(au["bid"]), "iTime": au["date"],
            "fxKgx": float(au["priceGram"]) * OZ / float(au["ask"])}


def fetch_kgx_history():
    d = kgx_post("/api/main/chart", {"domesicType": "Au", "internationalType": "Au",
                                      "domesticDt": "3Y", "internationalDt": "3Y"})
    dom = {}
    for e in d.get("domesticList") or []:           # 하루에 여러 번 고시 → 그날 마지막 값
        day, t = e["date"][:10], e["date"]
        if e.get("s_pure") and e.get("p_pure") and (day not in dom or t > dom[day]["time"]):
            dom[day] = {"time": t, "dBuy": int(e["s_pure"]), "dSell": int(e["p_pure"])}
    intl = {}
    for e in d.get("internationalList") or []:
        if e.get("ask") and e.get("bid") and e.get("exchangeRate"):
            intl[e["date"][:10]] = {"iBuy": float(e["ask"]), "iSell": float(e["bid"]), "fx": float(e["exchangeRate"])}
    return dom, intl


def fetch_fx_live():
    d = json.loads(http_get(YAHOO_FX))
    return float(d["chart"]["result"][0]["meta"]["regularMarketPrice"])


def fetch_kr_rates():
    """한국은행 기준금리 변동 내역 → [(YYYY-MM-DD, 금리)] 오름차순."""
    try:
        s = http_get(BOK_RATE_URL)
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s[s.find("<tbody"):]))
        out = sorted({(f"{y}-{m}-{d}", float(r)) for y, m, d, r in
                      re.findall(r"(\d{4})\s+(\d{2})월\s+(\d{2})일\s+(\d+\.\d+)", text)})
        if len(out) >= 5:
            return out, "한국은행 기준금리 변동 내역"
    except Exception as e:
        print("  한국은행 페이지 실패, ECOS로 대체:", e, flush=True)
    # 대체: ECOS 일별 기준금리 최근 10일 (샘플 키는 10줄까지)
    today = dt.date.today()
    url = (f"https://ecos.bok.or.kr/api/StatisticSearch/{ECOS_KEY}/json/kr/1/10/722Y001/D/"
           f"{(today - dt.timedelta(days=9)):%Y%m%d}/{today:%Y%m%d}/0101000")
    rows = json.loads(http_get(url))["StatisticSearch"]["row"]
    t = rows[-1]["TIME"]
    return [(f"{t[:4]}-{t[4:6]}-{t[6:]}", float(rows[-1]["DATA_VALUE"]))], "한국은행 ECOS"


def fetch_us_rates(start):
    """뉴욕 연준 EFFR 자료의 목표 범위 → [(날짜, (하단, 상단))] 오름차순."""
    d = json.loads(http_get(NYFED_URL.format(start, dt.date.today().isoformat())))
    return sorted((r["effectiveDate"], (float(r["targetRateFrom"]), float(r["targetRateTo"])))
                  for r in d["refRates"] if r.get("targetRateTo") is not None)


def fetch_us2y(first_year):
    """미 재무부 일별 국채금리 중 2년물 → [(날짜, 금리)] 오름차순.
    기준금리보다 먼저 움직이는 시장 금리로, 과거 검증에서 금값과 반대로 움직였습니다 (research/run6·7)."""
    out = {}
    for y in range(first_year, dt.date.today().year + 1):
        lines = http_get(UST_URL.format(y)).splitlines()
        head = [h.strip().strip('"') for h in lines[0].split(",")]
        c = head.index("2 Yr")
        for ln in lines[1:]:
            v = ln.split(",")
            if len(v) > c and v[c].strip():
                m, d, yy = v[0].strip('"').split("/")
                out[f"{yy}-{m}-{d}"] = float(v[c])
    if len(out) < 200:
        raise RuntimeError("미국 2년물 금리 자료가 너무 적습니다")
    return sorted(out.items())


# ---------------------------------------------------------------- 추세 신호
# 2008~2026년 자료로 검증한 규칙 (research/ 폴더 참고)
SIG_DROP = 0.20      # 보유 중 최고가 대비 이만큼 하락하고
SIG_SELL_MA = 200    # 이 이동평균(거래일) 아래로 내려가면 매도
SIG_BUY_MA = 250     # 매도 후에는 이 이동평균보다
SIG_BUY_BAND = 0.05  # 이만큼 위로 올라오면 재매수
SIG_WAIT = 40        # 단, 매도 후 최소 이만큼(거래일) 지나야 함 (곧바로 되사는 일 방지)


def trend_signal(intl):
    """국제 환산가(원/돈) 평일 값으로 보유/매도 상태를 계산 → {날짜: 상태}."""
    days = [d for d in sorted(intl) if dt.date.fromisoformat(d).weekday() < 5]
    px = [(intl[d]["iBuy"] + intl[d]["iSell"]) / 2 * intl[d]["fx"] / OZ * DON for d in days]
    out, hold, top, since, sell_k, events = {}, 1, None, None, -10**9, []
    for k, d in enumerate(days):
        if k < SIG_BUY_MA - 1:
            continue
        p = px[k]
        m_sell = sum(px[k - SIG_SELL_MA + 1:k + 1]) / SIG_SELL_MA
        m_buy = sum(px[k - SIG_BUY_MA + 1:k + 1]) / SIG_BUY_MA
        if top is None:
            top = max(px[:k + 1])
        if hold:
            top = max(top, p)
            if p < top * (1 - SIG_DROP) and p < m_sell:
                hold, since, sell_k = 0, d, k
                events.append({"date": d, "type": "매도", "px": round(p), "top": round(top)})
        elif k - sell_k >= SIG_WAIT and p > m_buy * (1 + SIG_BUY_BAND):
            hold, top, since = 1, p, d
            events.append({"date": d, "type": "매수", "px": round(p)})
        out[d] = {"hold": hold, "since": since, "top": round(top), "maSell": round(m_sell), "maBuy": round(m_buy),
                  "hi52": round(max(px[max(0, k - 251):k + 1])),
                  "sellLine": round(min(top * (1 - SIG_DROP), m_sell)), "buyLine": round(m_buy * (1 + SIG_BUY_BAND)),
                  "waitLeft": 0 if hold else max(0, SIG_WAIT - (k - sell_k))}
    return out, events


# ---------------------------------------------------------------- 계산
def build_rows(dom, intl, live, fx_live, kr, us, us2=None, prev=None):
    today = dt.date.today().isoformat()
    if live:
        dom = {**dom, today: {"time": live["time"], "dBuy": live["dBuy"], "dSell": live["dSell"]}}
        intl = {**intl, today: {"iBuy": live["iBuy"], "iSell": live["iSell"], "fx": fx_live or live["fxKgx"]}}
    idays = sorted(intl)
    sig, events = trend_signal(intl)
    sdays = sorted(sig)
    imid = [(d, (intl[d]["iBuy"] + intl[d]["iSell"]) / 2) for d in idays]
    ifx = [(d, intl[d]["fx"]) for d in idays]
    rows = []
    for day in sorted(dom):
        i = step_value([(d, intl[d]) for d in idays], day)
        if not i:
            continue
        lo_hi = step_value(us, day)
        kr_now = step_value(kr, day)
        d6 = (dt.date.fromisoformat(day) - dt.timedelta(days=182)).isoformat()
        d1y = (dt.date.fromisoformat(day) - dt.timedelta(days=365)).isoformat()
        past_mid = [v for d, v in imid if d <= day][-200:]
        past_fx = [v for d, v in ifx if d1y < d <= day]
        us6 = step_value(us, d6)
        r = {"date": day, "time": dom[day]["time"], "dBuy": dom[day]["dBuy"], "dSell": dom[day]["dSell"],
             "iBuy": i["iBuy"], "iSell": i["iSell"], "fx": round(i["fx"], 2),
             "kr": kr_now, "kr6m": step_value(kr, d6),
             "usLo": lo_hi[0] if lo_hi else None, "usHi": lo_hi[1] if lo_hi else None, "us6m": us6[1] if us6 else None,
             "g200": round(sum(past_mid) / len(past_mid), 2) if len(past_mid) >= 150 else None,
             "fx1y": round(sum(past_fx) / len(past_fx), 2) if len(past_fx) >= 180 else None}
        imid_now = (r["iBuy"] + r["iSell"]) / 2
        r["ig"] = round(imid_now * r["fx"] / OZ * DON)                    # 국제 환산가 (원/돈)
        r["dMid"] = round((r["dBuy"] / VAT + r["dSell"]) / 2)              # 국내 중간가 (부가세 제외)
        r["prem"] = round((r["dMid"] / r["ig"] - 1) * 100, 3)
        r["spr"] = round((r["dBuy"] - r["dSell"]) / r["dBuy"] * 100, 2)  # 사고 바로 팔 때 손실률
        s = step_value([(d, sig[d]) for d in sdays], day)
        r["sig"] = s                                                     # 추세 신호 (없으면 None)
        # 미국 2년물: 한국 오전에는 미국 전날 종가까지만 알 수 있으므로 '그날 이전' 값을 씀
        if us2:
            day0 = dt.date.fromisoformat(day)
            r["u2"] = step_value(us2, (day0 - dt.timedelta(days=1)).isoformat())
            r["u2_3m"] = step_value(us2, (day0 - dt.timedelta(days=92)).isoformat())
        else:                                                            # 받지 못한 날: 직전 data.json 값 유지
            p = (prev or {}).get(day) or (prev or {}).get("_last") or {}
            r["u2"], r["u2_3m"] = p.get("u2"), p.get("u2_3m")
        rows.append(r)
    # 국내 프리미엄의 1년 평균·표준편차 (그날 이전 값으로)
    for k, r in enumerate(rows):
        d1y = (dt.date.fromisoformat(r["date"]) - dt.timedelta(days=365)).isoformat()
        past = [x["prem"] for x in rows[:k + 1] if x["date"] > d1y]
        r["premAvg"] = round(statistics.mean(past), 3) if len(past) >= 120 else None
        r["premSd"] = round(statistics.pstdev(past), 3) if len(past) >= 120 else None
    cut = (dt.date.today() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    need = ("g200", "fx1y", "premAvg", "kr6m", "us6m", "kr", "usHi", "sig")
    return [r for r in rows if r["date"] >= cut and all(r[k] is not None for k in need)], events


# ---------------------------------------------------------------- 수집 전체
def load_data():
    if not os.path.exists(DATA_FILE):
        return None
    with open(DATA_FILE, encoding="utf-8") as f:
        return json.load(f)


def publish():
    """data.json을 GitHub 저장소에 올립니다. 이 폴더가 git 저장소일 때만."""
    if not os.path.isdir(os.path.join(HERE, ".git")):
        log("GitHub 올리기 건너뜀: 이 폴더가 git 저장소가 아닙니다.")
        return

    def git(*a):
        return subprocess.run(["git", *a], cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace")

    git("add", "data.json")
    if git("diff", "--cached", "--quiet").returncode == 0:
        log("GitHub: 바뀐 데이터가 없어 올리지 않았습니다.")
        return
    git("commit", "-q", "-m", f"데이터 갱신 {dt.datetime.now():%Y-%m-%d %H:%M}")
    git("pull", "--rebase", "-q")
    r = git("push", "-q")
    if r.returncode:
        raise RuntimeError("GitHub 올리기 실패: " + (r.stderr or r.stdout).strip()[:300])
    log("GitHub에 올렸습니다. 웹 주소는 1~2분 뒤 바뀝니다.")


def collect():
    with lock:
        if state["running"]:
            return
        state["running"] = True
    try:
        state["last_error"] = None
        notes = []
        log("한국금거래소 오늘 시세 가져오는 중")
        live = fetch_kgx_live()
        log("한국금거래소 3년치 기록 가져오는 중")
        dom, intl = fetch_kgx_history()
        log("환율 가져오는 중")
        try:
            fx_live, fx_src = fetch_fx_live(), "Yahoo Finance KRW=X"
        except Exception as e:
            fx_live, fx_src = None, "한국금거래소 환산 환율"
            notes.append(f"오늘 환율은 Yahoo Finance 대신 한국금거래소 환산값을 썼습니다 ({type(e).__name__}).")
        log("한국 기준금리 가져오는 중")
        kr, kr_src = fetch_kr_rates()
        log("미국 기준금리 가져오는 중")
        us = fetch_us_rates((dt.date.today() - dt.timedelta(days=3 * 365 + 200)).isoformat())
        log("미국 2년물 국채금리 가져오는 중")
        prev = None
        try:
            us2 = fetch_us2y(dt.date.today().year - 2)
        except Exception as e:
            us2 = None
            old = (load_data() or {}).get("rows") or []
            prev = {r["date"]: r for r in old if r.get("u2") is not None}
            if prev:
                prev["_last"] = old[-1]
            notes.append(f"미국 2년물 금리를 받지 못해 직전 값을 그대로 썼습니다 ({type(e).__name__}).")
        rows, events = build_rows(dom, intl, live, fx_live, kr, us, us2, prev)
        if not rows:
            raise RuntimeError("계산할 수 있는 날짜가 없습니다.")
        out = {
            "updatedAt": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "goldTime": live["time"], "intlTime": live["iTime"],
            "sources": {"국내 금": "한국금거래소 순금 시세 (koreagoldx.co.kr)",
                        "국제 금": "한국금거래소 국제 시세 XAU/USD",
                        "환율": f"과거: 한국금거래소 일별 환율 · 오늘: {fx_src}",
                        "한국 기준금리": kr_src, "미국 기준금리": "뉴욕 연준 EFFR 목표 범위",
                        "미국 2년물": "미 재무부 일별 국채금리 (home.treasury.gov)"},
            "krChanges": kr[-6:], "notes": notes, "events": events,
            "rule": {"drop": SIG_DROP, "sellMa": SIG_SELL_MA, "buyMa": SIG_BUY_MA, "band": SIG_BUY_BAND, "wait": SIG_WAIT},
            "rows": rows,
        }
        tmp = DATA_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, DATA_FILE)
        last = rows[-1]
        log(f'완료: {len(rows)}일 · 오늘 살때 {last["dBuy"]:,}원 · 팔때 {last["dSell"]:,}원 · 환율 {last["fx"]} ({out["updatedAt"]})')
        if PUBLISH:
            publish()
    except Exception as e:
        state["last_error"] = f"{type(e).__name__}: {e}"
        state["progress"] = ""
        print("  수집 실패:", state["last_error"], flush=True)
    finally:
        state["running"] = False


def needs_today():
    d = load_data()
    if not d:
        return True
    now = dt.datetime.now()
    return d.get("updatedAt", "")[:10] != now.date().isoformat() and now.hour >= COLLECT_HOUR


def auto_refresh_loop():
    while True:
        if not load_data() or needs_today():
            collect()
        time.sleep(600)


# ---------------------------------------------------------------- 웹 서버
class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=HERE, **kw)

    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/api/status"):
            return self.send_json(state)
        if self.path.startswith("/api/data"):
            return self.send_json(load_data() or {"rows": [], "updatedAt": None})
        if self.path in ("/", ""):
            self.path = "/index.html"
        if self.path.split("?")[0] != "/index.html":
            return self.send_error(404)
        return super().do_GET()

    def do_POST(self):
        if not self.path.startswith("/api/refresh"):
            return self.send_error(404)
        if state["running"]:
            return self.send_json({"ok": False, "msg": "이미 가져오는 중입니다."})
        if os.path.exists(DATA_FILE):
            age_min = (time.time() - os.path.getmtime(DATA_FILE)) / 60
            if age_min < MIN_MANUAL_GAP_MIN:
                return self.send_json({"ok": False, "msg": f"출처 사이트 부담을 줄이려고 {MIN_MANUAL_GAP_MIN}분 간격으로만 갱신합니다. {int(MIN_MANUAL_GAP_MIN - age_min) + 1}분 뒤에 다시 눌러주세요."})
        threading.Thread(target=collect, daemon=True).start()
        return self.send_json({"ok": True, "msg": "새로 가져오기 시작했습니다."})


def main():
    if "--collect" in sys.argv:
        collect()
        if "--strict" in sys.argv and state["last_error"]:
            sys.exit(1)   # GitHub Actions에서 실패를 알 수 있게
        return
    url = f"http://localhost:{PORT}"
    try:
        srv = socketserver.ThreadingTCPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        print("이미 실행 중입니다. 브라우저만 엽니다.", flush=True)
        webbrowser.open(url)
        return
    threading.Thread(target=auto_refresh_loop, daemon=True).start()
    with srv:
        print(f"금 가격 적정성 평가 실행 중: {url}  (끄려면 이 창을 닫으세요)", flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open(url)
        srv.serve_forever()


if __name__ == "__main__":
    main()
