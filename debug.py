import datetime as dt
from curl_cffi import requests as cr
s = cr.Session(impersonate="chrome")
for sym in ["IUCS.L", "VWRA.L", "SEMI.L", "SPY"]:
    for rng in ["5d", "1mo", "1y"]:
        r = s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={rng}&interval=1d&includeAdjustedClose=true", timeout=15).json()["chart"]["result"][0]
        m = r["meta"]; q = r["indicators"]["quote"][0]
        rows = list(zip(r.get("timestamp") or [], q.get("close") or []))[-4:]
        print(sym, rng, "tz", m.get("exchangeTimezoneName"), "off", m.get("gmtoffset"), "rmt", m.get("regularMarketTime"), "rmp", m.get("regularMarketPrice"), "pc", m.get("chartPreviousClose"), flush=True)
        for t, c in rows:
            print("   ", t, dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(), c, flush=True)
