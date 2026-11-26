#!/usr/bin/env python3
"""Daily closes for the Claude Portfolio Tracker (paper research, not advice).

Reads tickers.txt ("LSE <T>" -> Yahoo <T>.L, "US <T>" -> <T>, "FX GBPUSD" -> GBPUSD=X) and writes
  data/<T>.csv (LSE), data/US_<T>.csv, data/FX_GBPUSD.csv : date,close,adjclose  (one row per trading day)
  meta.json : {symbol: {yahoo, currency, exchange, rows, first, last, error}}  and  updated.txt
Rows dated today (UTC) are dropped unless the market has closed (LSE after 16:35 London, US after 21:05 UTC), so a
morning run never stores a partial session. Existing CSV rows are kept and updated; nothing is invented.
"""
import csv, datetime as dt, json, os, sys, time, urllib.request, urllib.error

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
RANGE = os.environ.get("RANGE", "1y")


def read_tickers():
    out = []
    for line in open("tickers.txt"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        kind, t = line.split()[:2]
        if kind == "LSE":
            out.append((t, t + ".L", "LSE"))
        elif kind == "US":
            out.append(("US_" + t, t, "US"))
        elif kind == "FX":
            out.append(("FX_" + t, t + "=X", "FX"))
    return out


def fetch(sym):
    last = None
    for host in ("query1", "query2"):
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(sym)}?range={RANGE}&interval=1d&events=div%7Csplit&includeAdjustedClose=true"
        for attempt in range(3):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                    return json.load(r)["chart"]["result"][0]
            except Exception as e:  # noqa
                last = e
                time.sleep(2 + 3 * attempt)
    raise RuntimeError(str(last))


def closed_today(market, now):
    if market == "US":
        return now.hour * 60 + now.minute >= 21 * 60 + 5
    if market == "FX":
        return now.hour >= 22
    lon = now + dt.timedelta(hours=1 if 3 <= now.month <= 10 else 0)   # rough BST; only decides today's row
    return lon.hour * 60 + lon.minute >= 16 * 60 + 35


def main():
    os.makedirs("data", exist_ok=True)
    now = dt.datetime.utcnow()
    today = now.date().isoformat()
    meta = {}
    try:
        meta = json.load(open("meta.json"))
    except Exception:
        pass
    ok = bad = 0
    for name, sym, market in read_tickers():
        m = {"yahoo": sym}
        try:
            r = fetch(sym)
            ts = r.get("timestamp") or []
            q = (r.get("indicators", {}).get("quote") or [{}])[0]
            adj = (r.get("indicators", {}).get("adjclose") or [{}])[0].get("adjclose") or [None] * len(ts)
            off = (r.get("meta") or {}).get("gmtoffset") or 0
            rows = {}
            for t, c, a in zip(ts, q.get("close") or [], adj):
                if c is None:
                    continue
                d = dt.datetime.utcfromtimestamp(t + off).date().isoformat()
                if d == today and not closed_today(market, now):
                    continue
                rows[d] = (round(c, 6), round(a if a is not None else c, 6))
            path = f"data/{name}.csv"
            old = {}
            if os.path.exists(path):
                for row in csv.DictReader(open(path)):
                    old[row["date"]] = (row["close"], row["adjclose"])
            old.update({d: v for d, v in rows.items()})
            ks = sorted(old)
            with open(path, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["date", "close", "adjclose"])
                for d in ks:
                    w.writerow([d, old[d][0], old[d][1]])
            mt = r.get("meta") or {}
            m.update({"currency": mt.get("currency"), "exchange": mt.get("exchangeName"), "name": mt.get("longName") or mt.get("shortName"),
                      "rows": len(ks), "first": ks[0] if ks else None, "last": ks[-1] if ks else None, "error": None})
            ok += 1
        except Exception as e:  # noqa
            prev = meta.get(name, {})
            m.update({k: prev.get(k) for k in ("currency", "exchange", "name", "rows", "first", "last")})
            m["error"] = str(e)[:200]
            bad += 1
        meta[name] = m
        time.sleep(0.4)
    json.dump(meta, open("meta.json", "w"), indent=1, sort_keys=True)
    open("updated.txt", "w").write(dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z\n")
    print(f"ok {ok}, failed {bad}")
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
