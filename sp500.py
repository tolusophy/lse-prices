#!/usr/bin/env python3
"""S&P 500 constituents and the Long-Term Value ETF universe, for the Claude Portfolio Tracker (paper research).

Writes data/ltv/<TICKER>.csv (date,close,adjclose,src; Yahoo symbols with '-' for class shares, e.g. BRK-B) and
data/ltv/meta.json {ticker: {name, sector, sub_industry, kind: "sp500"|"etf", currency, rows, first, last, error}}.
Constituents come from github.com/datasets/s-and-p-500-companies (falls back to the last list in meta.json);
ETFs from ltv_etfs.txt. A ticker without a file gets 2 years of history, otherwise the last month is merged in.
"""
import csv, datetime as dt, io, json, os, sys, time, urllib.request
from fetch import fetch, closed_today

SRC = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
OUT = "data/ltv"


def constituents(meta):
    try:
        with urllib.request.urlopen(urllib.request.Request(SRC, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
            rows = list(csv.DictReader(io.StringIO(r.read().decode("utf-8"))))
        out = {}
        for x in rows:
            t = (x.get("Symbol") or "").strip().replace(".", "-")
            if t:
                out[t] = {"name": x.get("Security"), "sector": x.get("GICS Sector"), "sub_industry": x.get("GICS Sub-Industry"), "kind": "sp500"}
        if len(out) > 400:
            return out
        raise RuntimeError(f"only {len(out)} rows")
    except Exception as e:  # noqa
        print("constituents FAILED, using the last list:", e, flush=True)
        return {k: {kk: v.get(kk) for kk in ("name", "sector", "sub_industry", "kind")} for k, v in meta.items() if v.get("kind") == "sp500"}


def etfs():
    out = {}
    for line in open("ltv_etfs.txt"):
        line = line.split("#")[0].strip()
        if line:
            t, _, name = line.partition(" ")
            out[t] = {"name": name.strip() or None, "kind": "etf"}
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    today = now.date().isoformat()
    try:
        meta = json.load(open(f"{OUT}/meta.json"))
    except Exception:  # noqa
        meta = {}
    univ = constituents(meta)
    univ.update(etfs())
    for k in list(meta):
        if k not in univ:
            meta[k]["kind"] = "former"
    ok = bad = 0
    for t, info in sorted(univ.items()):
        path = f"{OUT}/{t}.csv"
        old = {}
        if os.path.exists(path):
            for row in csv.DictReader(open(path)):
                old[row["date"]] = (row["close"], row["adjclose"], row.get("src") or "")
        m = dict(meta.get(t, {}), **{k: v for k, v in info.items() if v})
        try:
            r = fetch(t, rng="1mo" if len(old) > 300 else "2y")
            ts = r.get("timestamp") or []
            q = (r.get("indicators", {}).get("quote") or [{}])[0]
            adj = (r.get("indicators", {}).get("adjclose") or [{}])[0].get("adjclose") or [None] * len(ts)
            off = (r.get("meta") or {}).get("gmtoffset") or 0
            new = {}
            for x, c, a in zip(ts, q.get("close") or [], adj):
                d = dt.datetime.fromtimestamp(x + off, dt.timezone.utc).date().isoformat()
                if (d == today and not closed_today("US", now)) or c is None:
                    continue
                new[d] = (round(c, 6), round(a if a is not None else c, 6), "")
            # a dividend or split rescales every older adjclose: rescale the stored rows by the factor on the overlap
            common = [d for d in new if d in old]
            if common and len(old) > len(new):
                d0 = min(common)
                fa = new[d0][1] / float(old[d0][1]) if float(old[d0][1]) else 1.0
                if abs(fa - 1) > 1e-6:
                    old = {d: (v[0], round(float(v[1]) * fa, 6), v[2]) if d < d0 else v for d, v in old.items()}
            old.update(new)
            ks = sorted(old)
            with open(path, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["date", "close", "adjclose", "src"])
                for d in ks:
                    w.writerow([d, old[d][0], old[d][1], old[d][2]])
            mt = r.get("meta") or {}
            m.update({"currency": mt.get("currency"), "rows": len(ks), "first": ks[0] if ks else None, "last": ks[-1] if ks else None,
                      "error": None, "name": m.get("name") or mt.get("longName") or mt.get("shortName")})
            ok += 1
        except Exception as e:  # noqa
            m["error"] = str(e)[:200]
            bad += 1
        meta[t] = m
        print(f"{t:8s} {'OK ' + str(m.get('last')) if not m.get('error') else 'FAIL ' + m['error']}", flush=True)
        time.sleep(0.25)
    json.dump(meta, open(f"{OUT}/meta.json", "w"), indent=1, sort_keys=True)
    open(f"{OUT}/updated.txt", "w").write(now.replace(microsecond=0).isoformat() + "Z\n")
    print(f"ok {ok}, failed {bad}")
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
