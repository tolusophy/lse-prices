import datetime as dt
from curl_cffi import requests as cr
s = cr.Session(impersonate="chrome")
CANDS = ["NCLR", "NUCL", "RARE", "WQTM", "GRDU", "WCOA", "WTRE", "WCBR"]
for base in CANDS:
    for suf in (".L", ".DE"):
        sym = base + suf
        try:
            r = s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1y&interval=1d", timeout=15).json()
            res = (r.get("chart") or {}).get("result")
            if not res:
                print(sym, "NONE", ((r.get("chart") or {}).get("error") or {}).get("code"), flush=True); continue
            m = res[0]["meta"]; ts = res[0].get("timestamp") or []
            closes = [c for c in (res[0]["indicators"]["quote"][0].get("close") or []) if c]
            vols = [v for v in (res[0]["indicators"]["quote"][0].get("volume") or []) if v is not None]
            print(sym, "|", m.get("currency"), "|", m.get("longName") or m.get("shortName"), "|", m.get("exchangeName"),
                  "| rows", len(ts), "| first", dt.datetime.fromtimestamp(ts[0], dt.timezone.utc).date() if ts else None,
                  "| last", closes[-1] if closes else None, "| avgvol", int(sum(vols[-60:]) / max(1, len(vols[-60:]))) if vols else None, flush=True)
        except Exception as e:
            print(sym, "ERR", e, flush=True)
