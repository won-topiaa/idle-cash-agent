"""Download monthly closing prices for SPY and the 27 stocks in data/stocks/day1.json, on your own PC.
The portfolio builder (idle_cash/portfolio.py) reads the result from data/prices/monthly.csv.

    pip install yfinance                 # once; prices adjusted for splits and dividends
    python tools/fetch_prices.py         # writes data/prices/monthly.csv and data/prices/meta.json
    python tools/fetch_prices.py --source stooq          # no extra package, Stooq CSV
    python tools/fetch_prices.py --from-dir my_csvs      # your own files: my_csvs/AAPL.csv with Date,Close

The default is yfinance when it is installed, otherwise Stooq. It keeps the last close of each month from
2015-12 to the last full month. Check meta.json before you push: it says the source, the date and whether
dividends are in the prices. Then: git add data/prices && git commit -m "prices" && git push
"""
import csv, datetime as dt, io, json, os, sys, urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "data", "prices")
START = "2015-12-01"


def tickers():
    snap = json.load(open(os.path.join(HERE, "data", "stocks", "day1.json")))
    return ["SPY"] + [s["ticker"] for s in snap["stocks"]]


def last_full_month():
    today = dt.date.today()
    return (today.replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")


def month_ends(rows):
    """rows: [(YYYY-MM-DD, close)] in any order -> {YYYY-MM: close on the last trading day of that month}."""
    out = {}
    for d, c in sorted(rows):
        if c is not None and d[:7] <= last_full_month():
            out[d[:7]] = c
    return out


def from_yfinance(t):
    import yfinance as yf
    h = yf.Ticker(t).history(start=START, interval="1d", auto_adjust=True)
    return month_ends([(str(i.date()), float(c)) for i, c in h["Close"].items()])


def from_stooq(t):
    url = f"https://stooq.com/q/d/l/?s={t.lower().replace('.', '-')}.us&i=d"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "idle-cash-agent"}), timeout=60) as r:
        text = r.read().decode()
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows or "Close" not in rows[0]:
        raise RuntimeError(f"Stooq gave no prices for {t}: {text[:80]!r}")
    return month_ends([(r["Date"], float(r["Close"])) for r in rows if r["Date"] >= START and r["Close"]])


def from_dir(folder, t):
    path = os.path.join(folder, f"{t}.csv")
    rows = list(csv.DictReader(open(path)))
    col = "Adj Close" if "Adj Close" in rows[0] else "Close"
    return month_ends([(r["Date"][:10], float(r[col])) for r in rows if r.get(col)])


def main():
    args = sys.argv[1:]
    folder = args[args.index("--from-dir") + 1] if "--from-dir" in args else None
    source = args[args.index("--source") + 1] if "--source" in args else None
    if not source and not folder:
        try:
            import yfinance  # noqa: F401
            source = "yfinance"
        except ImportError:
            source = "stooq"
    source = "files" if folder else source
    data, failed = {}, {}
    for t in tickers():
        try:
            data[t] = from_dir(folder, t) if folder else from_yfinance(t) if source == "yfinance" else from_stooq(t)
            print(f"{t:<6} {len(data[t])} months, last {max(data[t]) if data[t] else '-'}")
        except Exception as e:  # keep going; the builder leaves out what is missing and says so
            failed[t] = str(e)[:120]
            print(f"{t:<6} FAILED {failed[t]}")
    months = sorted({m for d in data.values() for m in d})
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "monthly.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["month"] + list(data))
        for m in months:
            w.writerow([m] + [("%.6g" % data[t][m]) if m in data[t] else "" for t in data])
    meta = {"source": {"yfinance": "Yahoo Finance via yfinance (auto_adjust=True)", "stooq": "Stooq daily CSV",
                       "files": f"your own CSV files in {folder}"}[source],
            "dividends_included": True if source == "yfinance" else "check the source",
            "fetched_at": dt.datetime.now().isoformat(timespec="minutes"), "first": months[0] if months else None,
            "last": months[-1] if months else None, "tickers": list(data), "failed": failed,
            "note": "Month-end closes. SPY and the stocks come from the same source, so the comparison is like for like."}
    json.dump(meta, open(os.path.join(OUT, "meta.json"), "w"), indent=2, ensure_ascii=False)
    print(f"wrote {len(data)} tickers x {len(months)} months to data/prices/monthly.csv; failed: {list(failed) or 'none'}")


if __name__ == "__main__":
    main()
