#!/usr/bin/env python3
"""Daily closes for the Claude Portfolio Tracker (paper research, not advice).

Reads tickers.txt ("LSE <T>" -> Yahoo <T>.L, "XETRA <T>" -> <T>.DE, "US <T>" -> <T>, "FX GBPUSD" -> GBPUSD=X) and writes
  data/<T>.csv (LSE and XETRA), data/US_<T>.csv, data/FX_GBPUSD.csv : date,close,adjclose  (one row per trading day)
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
        elif kind == "XETRA":
            out.append((t, t + ".DE", "XETRA"))
        elif kind == "US":
            out.append(("US_" + t, t, "US"))
        elif kind == "FX":
            out.append(("FX_" + t, t + "=X", "FX"))
    return out


_SESSION = None


def _session():
    """curl_cffi with a browser fingerprint (Yahoo throttles plain clients on cloud IPs); urllib if unavailable."""
    global _SESSION
    if _SESSION is None:
        try:
            from curl_cffi import requests as cr
            _SESSION = cr.Session(impersonate="chrome")
        except Exception:  # noqa
            _SESSION = False
    return _SESSION


def fetch(sym, rng=None, interval="1d"):
    last = None
    for host in ("query1", "query2"):
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(sym)}?range={rng or RANGE}&interval={interval}&events=div%7Csplit&includeAdjustedClose=true"
        for attempt in range(2):
            try:
                s = _session()
                if s:
                    r = s.get(url, timeout=15)
                    if r.status_code != 200:
                        raise RuntimeError(f"HTTP {r.status_code} {r.text[:80]!r}")
                    data = r.json()
                else:
                    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15) as r:
                        data = json.load(r)
                res = (data.get("chart") or {}).get("result")
                if not res:
                    raise RuntimeError(f"no result: {str((data.get('chart') or {}).get('error'))[:120]}")
                return res[0]
            except Exception as e:  # noqa
                last = e
                time.sleep(1.5 * (attempt + 1))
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
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    today = now.date().isoformat()
    meta = {}
    try:
        meta = json.load(open("meta.json"))
    except Exception:
        pass
    ok = bad = 0
    tick = read_tickers()
    try:
        fetch(tick[0][1]); print("probe ok", flush=True)
    except Exception as e:  # noqa
        print("probe FAILED:", e, flush=True)
    for name, sym, market in tick:
        m = {"yahoo": sym}
        try:
            r = fetch(sym)
            ts = r.get("timestamp") or []
            q = (r.get("indicators", {}).get("quote") or [{}])[0]
            adj = (r.get("indicators", {}).get("adjclose") or [{}])[0].get("adjclose") or [None] * len(ts)
            off = (r.get("meta") or {}).get("gmtoffset") or 0
            rows, holes = {}, []
            for t, c, a in zip(ts, q.get("close") or [], adj):
                d = dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date().isoformat()
                if d == today and not closed_today(market, now):
                    continue
                if c is None:
                    holes.append(d)
                    continue
                rows[d] = (round(c, 6), round(a if a is not None else c, 6), "")
            recent = sorted(h for h in holes if h >= (now.date() - dt.timedelta(days=14)).isoformat())
            if recent:
                # Yahoo sometimes leaves a recent daily bar without a close: rebuild it from the hourly bars
                filled = []
                try:
                    h = fetch(sym, rng="1mo", interval="60m")
                    hoff = (h.get("meta") or {}).get("gmtoffset") or 0
                    last = {}
                    for t, c in zip(h.get("timestamp") or [], ((h.get("indicators", {}).get("quote") or [{}])[0].get("close") or [])):
                        if c is not None:
                            last[dt.datetime.fromtimestamp(t + hoff, dt.timezone.utc).date().isoformat()] = c
                    for d in recent:
                        if d in last:
                            prev = [k for k in sorted(rows) if k < d]
                            ratio = (rows[prev[-1]][1] / rows[prev[-1]][0]) if prev and rows[prev[-1]][0] else 1.0
                            rows[d] = (round(last[d], 6), round(last[d] * ratio, 6), "hourly"); filled.append(d)
                except Exception as e:  # noqa
                    m["hourly_error"] = str(e)[:120]
                m["filled_from_hourly"] = filled
                m["holes"] = [d for d in recent if d not in filled]
            path = f"data/{name}.csv"
            old = {}
            if os.path.exists(path):
                for row in csv.DictReader(open(path)):
                    old[row["date"]] = (row["close"], row["adjclose"], row.get("src") or "")
            old.update({d: v for d, v in rows.items() if not (v[2] == "hourly" and d in old and not old[d][2])})
            ks = sorted(old)
            with open(path, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["date", "close", "adjclose", "src"])
                for d in ks:
                    w.writerow([d, old[d][0], old[d][1], old[d][2]])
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
        print(f"{name:10s} {sym:12s} {'OK ' + str(m.get('last')) + ' ' + str(m.get('currency')) if not m.get('error') else 'FAIL ' + m['error']}", flush=True)
        time.sleep(0.3)
    json.dump(meta, open("meta.json", "w"), indent=1, sort_keys=True)
    open("updated.txt", "w").write(dt.datetime.now(dt.timezone.utc).replace(tzinfo=None).replace(microsecond=0).isoformat() + "Z\n")
    print(f"ok {ok}, failed {bad}")
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
