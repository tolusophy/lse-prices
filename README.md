# lse-prices

Daily closing prices for the funds tracked by the Claude Portfolio Tracker (Sector Weekly, Tech Rotation, Daily split).
A scheduled GitHub Action (`.github/workflows/daily.yml`) runs `fetch.py` on weekdays, downloads daily closes from
Yahoo Finance for every ticker in `tickers.txt`, and commits them to `data/`.

- `data/<TICKER>.csv` - London (LSE) line, Yahoo `<TICKER>.L`; `data/US_<TICKER>.csv` - US ETFs; `data/FX_GBPUSD.csv`
- columns: `date,close,adjclose,src` (`src` = "hourly" when Yahoo had no daily close yet and the last hourly bar stood in; replaced by the daily close later) (prices in the listing's quote currency; see `meta.json` -> `currency`: USD, GBP or GBp = pence)
- `meta.json` - per symbol: Yahoo symbol, currency, exchange, rows, first/last date, last error

Paper research only; not financial advice. Data from Yahoo Finance, unverified.
