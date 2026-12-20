#!/usr/bin/env python3
"""data.json 의 종목(watch·picks·portfolio)에 대해 네이버 증권에서 시세·밸류에이션·일봉·분기 실적을 받아 market.json 을 만든다.
GitHub Actions(.github/workflows/update.yml)가 평일 장 마감 후 실행한다. 토큰·비밀값 필요 없음."""
import json, re, time, datetime, urllib.request
from pathlib import Path

BASE = Path(__file__).parent.resolve()
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
# 시세 이력 시작일: 오늘에서 400일 전 (신호 지도의 1년 수익률·52주·이동평균 계산에 1년 남짓이 필요)
START = (datetime.datetime.utcnow() + datetime.timedelta(hours=9) - datetime.timedelta(days=400)).strftime("%Y%m%d")


def get(url, raw=False):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                t = r.read().decode("utf-8", "replace")
                return t if raw else json.loads(t)
        except Exception:
            time.sleep(1 + i)
    return None


def num(s):
    if s is None:
        return None
    s = re.sub(r"[^\d.\-]", "", str(s).replace(",", ""))
    try:
        return float(s) if s not in ("", "-", ".") else None
    except ValueError:
        return None


def won_eok(s):
    """'4,337억' / '1조 2,345억' → 억원"""
    if not s:
        return None
    s = str(s).replace(",", "").replace(" ", "")
    m = re.fullmatch(r"(?:(\d+)조)?(?:(\d+)억)?", s)
    if not m or not (m.group(1) or m.group(2)):
        return num(s)
    return int(m.group(1) or 0) * 10000 + int(m.group(2) or 0)


def daily(symbol, today):
    t = get(f"https://api.finance.naver.com/siseJson.naver?symbol={symbol}&requestType=1&startTime={START}&endTime={today}&timeframe=day", raw=True)
    if not t:
        return [], []
    rows = re.findall(r'\["(\d{8})",\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+)', t)
    return [r[0] for r in rows], [float(r[4]) for r in rows]


KEYS = (("per", "per"), ("cns_per", "cnsPer"), ("pbr", "pbr"), ("eps", "eps"), ("cns_eps", "cnsEps"), ("bps", "bps"),
        ("div", "dividendYieldRatio"), ("foreign", "foreignRate"), ("hi52", "highPriceOf52Weeks"), ("lo52", "lowPriceOf52Weeks"))


def quarters(code):
    d = get(f"https://m.stock.naver.com/api/stock/{code}/finance/quarter")
    fi = (d or {}).get("financeInfo") or {}
    titles = fi.get("trTitleList") or []
    rows = {r.get("title"): (r.get("columns") or {}) for r in (fi.get("rowList") or [])}
    rev, op = rows.get("매출액"), rows.get("영업이익")
    if not titles or rev is None or op is None:
        return []
    out = []
    for t in titles:
        k = t["key"]
        r_, o_ = num((rev.get(k) or {}).get("value")), num((op.get(k) or {}).get("value"))
        if r_ is None and o_ is None:
            continue
        out.append({"k": k[:6], "rev": r_, "op": o_, "e": t.get("isConsensus") == "Y"})
    return out


def stock(code, today):
    b = get(f"https://m.stock.naver.com/api/stock/{code}/basic")
    g = get(f"https://m.stock.naver.com/api/stock/{code}/integration")
    if not b:
        return None
    info = {x.get("code"): x.get("value") for x in (g or {}).get("totalInfos", [])}
    o = {"name": b.get("stockName"), "mkt": ((b.get("stockExchangeType") or {}).get("nameKor")),
         "price": num(b.get("closePrice")), "chg": num(b.get("fluctuationsRatio")),
         "mcap": won_eok(info.get("marketValue"))}
    for k, src in KEYS:
        v = num(info.get(src))
        if v is not None:
            o[k] = v
    tp = num(((g or {}).get("consensusInfo") or {}).get("priceTargetMean"))
    if tp:
        o["tp"] = tp
    tr = (g or {}).get("dealTrendInfos") or []
    if tr:
        o["flow"] = {"n": len(tr[:5]), "foreign": sum(num(x.get("foreignerPureBuyQuant")) or 0 for x in tr[:5]),
                     "inst": sum(num(x.get("organPureBuyQuant")) or 0 for x in tr[:5])}
    o["d"], o["c"] = daily(code, today)
    o["q"] = quarters(code)
    return o


def fund_index(data, out, today):
    """펀드 기준가(시작 100)를 오늘 값으로 계산해 fund_history.json 에 덧붙인다.
    기준가 = index_asof × (현금 비중 + Σ 종목 비중 × 현재가 ÷ asof 종가)"""
    f = data.get("fund") or {}
    p = BASE / "fund_history.json"
    start = str(f.get("start") or "").replace("-", "")
    kd = out["index"]["KOSPI"]["d"]
    last = kd[-1] if kd else today
    if not p.exists() or not start or last < start:
        return                      # 펀드 시작일 전에는 기록하지 않는다
    growth = (f.get("cash_w") or 0) / 100
    for h in f.get("holdings") or []:
        s = out["stocks"].get(h["code"])
        if not s or f["asof"] not in s["d"] or not s.get("price"):
            return
        growth += h["w"] / 100 * s["price"] / s["c"][s["d"].index(f["asof"])]
    if f.get("holdings") and last <= f["asof"]:
        return
    hist = json.loads(p.read_text())
    hist = [x for x in hist if x[0] < last] + [[last, round(f["index_asof"] * growth, 3)]]
    p.write_text(json.dumps(hist, separators=(",", ":")))


def cons_history(out):
    """컨센서스 스냅샷을 날짜별로 쌓는다: {d, v:{code:[목표주가 평균, 다음 분기 영업이익 컨센서스(억), 추정 EPS]}}"""
    p = BASE / "consensus_history.json"
    hist = json.loads(p.read_text()) if p.exists() else []
    d = out["index"]["KOSPI"]["d"][-1]
    v = {}
    for c, s in out["stocks"].items():
        e = next((q["op"] for q in s.get("q") or [] if q.get("e")), None)
        if s.get("tp") or e is not None or s.get("cns_eps"):
            v[c] = [s.get("tp"), e, s.get("cns_eps")]
    hist = [x for x in hist if x["d"] != d] + [{"d": d, "v": v}]
    p.write_text(json.dumps(hist[-400:], separators=(",", ":")))


def main():
    data = json.loads((BASE / "data.json").read_text(encoding="utf-8"))
    codes = []
    groups = [(data.get("fund") or {}).get("holdings"), data.get("picks"), data.get("watch")]
    for grp in groups:
        for s in grp or []:
            c = str(s.get("code") or "").strip()
            if re.fullmatch(r"[0-9A-Z]{6}", c) and c not in codes:
                codes.append(c)
    kst = datetime.datetime.utcnow() + datetime.timedelta(hours=9)
    today = kst.strftime("%Y%m%d")
    out = {"asof": kst.strftime("%Y-%m-%d %H:%M"), "index": {}, "stocks": {}}
    for ix in ("KOSPI", "KOSDAQ"):
        b = get(f"https://m.stock.naver.com/api/index/{ix}/basic") or {}
        d, c = daily(ix, today)
        out["index"][ix] = {"price": num(b.get("closePrice")), "chg": num(b.get("fluctuationsRatio")), "d": d, "c": c}
    fail = []
    for c in codes:
        s = stock(c, today)
        if s and s.get("c"):
            out["stocks"][c] = s
        else:
            fail.append(c)
        time.sleep(0.25)
    if len(out["stocks"]) < len(codes) * 0.7 or not out["index"]["KOSPI"]["c"]:
        raise SystemExit(f"수집 실패가 많아 저장하지 않음: {fail}")
    (BASE / "market.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    fund_index(data, out, today)
    cons_history(out)
    print(f"저장 {len(out['stocks'])}종목, 실패 {fail}, 기준 {out['asof']}")


if __name__ == "__main__":
    main()
