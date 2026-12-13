"""Download the raw history behind data/history/*.txt again, on your own PC, and compare.

    python tools/fetch_history.py            # download to data/history_raw/ and compare with data/history/
    python tools/fetch_history.py --write    # also rewrite data/history/ from the fresh downloads

Sources: FRED graph CSV (https://fred.stlouisfed.org/graph/fredgraph.csv?id=...) and DataHub core/s-and-p-500.
No key needed. The files in data/history were read on 2026-12-13; FRED revises some series, so small
differences in recent months are expected (the compare prints them)."""
import csv, datetime as dt, io, os, sys, urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "data", "history")
RAW = os.path.join(HERE, "data", "history_raw")
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={id}&cosd={start}&coed=2026-12-31{extra}"
EOP = "&fq=Monthly&fam=eop"
AVG = "&fq=Monthly&fam=avg"
WEEK = "&fq=Weekly,%20Ending%20Friday&fam=eop"
# file name: (series, start, extra url, how)
MONTHLY = {
    "VIXCLS": ("VIXCLS", "1990-01-01", EOP), "T10Y3M": ("T10Y3M", "1984-01-01", EOP),
    "SAHMREALTIME": ("SAHMREALTIME", "1984-01-01", ""), "BAA10Y": ("BAA10Y", "1986-01-01", EOP),
    "ICSA": ("ICSA", "1984-01-01", AVG), "STLFSI4": ("STLFSI4", "1994-01-01", EOP),
    "UMCSENT": ("UMCSENT", "1984-01-01", ""), "NFCI": ("NFCI", "1984-01-01", EOP),
    "SP500_FRED": ("SP500", "2017-01-01", AVG), "WALCL": ("WALCL", "2003-01-01", EOP),
    "WTREGEN": ("WTREGEN", "2003-01-01", EOP), "RRPONTSYD": ("RRPONTSYD", "2003-01-01", EOP),
    "M2SL": ("M2SL", "2004-01-01", ""), "DTWEXBGS": ("DTWEXBGS", "2006-01-01", EOP)}
WEEKLY = {"W_SP500": "SP500", "W_VIXCLS": "VIXCLS", "W_VXVCLS": "VXVCLS"}
SHILLER = "https://datahub.io/core/s-and-p-500/r/data.csv"


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "idle-cash-agent"}), timeout=60) as r:
        return r.read().decode()


def rows(text):
    out = []
    for r in list(csv.reader(io.StringIO(text)))[1:]:
        if len(r) >= 2:
            out.append((r[0], None if r[1] in ("", ".") else float(r[1])))
    return out


def by_month(rs):
    return {(int(d[:4]), int(d[5:7])): v for d, v in rs if v is not None}


def write_monthly(path, data, header):
    years = sorted({y for y, _ in data})
    with open(path, "w") as f:
        f.write(f"# {header}\n")
        for y in years:
            vals = [data.get((y, m)) for m in range(1, 13)]
            f.write(f"{y} " + " ".join("NA" if v is None else f"{v:g}" for v in vals) + "\n")


def read_monthly(path):
    out = {}
    for ln in open(path):
        if ln.startswith("#") or not ln.strip():
            continue
        p = ln.split()
        for m, v in enumerate(p[1:13], 1):
            if v != "NA":
                out[(int(p[0]), m)] = float(v)
    return out


def compare(name, fresh, old):
    diff = [(k, old[k], fresh.get(k)) for k in old if fresh.get(k) is None or abs(fresh[k] - old[k]) > 1e-6 * max(1, abs(old[k]))]
    print(f"{name:<14} {len(old)} values here, {len(diff)} differ" + (f", first: {diff[:3]}" if diff else ""))


def main():
    write = "--write" in sys.argv
    os.makedirs(RAW, exist_ok=True)
    for name, (sid, start, extra) in MONTHLY.items():
        text = get(FRED.format(id=sid, start=start, extra=extra))
        open(os.path.join(RAW, name + ".csv"), "w").write(text)
        data = by_month(rows(text))
        if name == "RRPONTSYD":  # months FRED leaves out had no operation
            for y in range(2003, 2027):
                for m in range(1, 13):
                    if (y, m) <= max(data):
                        data.setdefault((y, m), 0.0)
        compare(name, data, read_monthly(os.path.join(OUT, name + ".txt")))
        if write:
            write_monthly(os.path.join(OUT, name + ".txt"), data, f"FRED {sid}{extra or ' (native)'}, downloaded {dt.date.today()}")
    for name, sid in WEEKLY.items():
        text = get(FRED.format(id=sid, start="2016-12-12", extra=WEEK))
        open(os.path.join(RAW, name + ".csv"), "w").write(text)
        fresh = [v for _, v in rows(text)]
        old = [float(x) for ln in open(os.path.join(OUT, name + ".txt")) if not ln.startswith("#") for x in ln.split()]
        n = sum(1 for a, b in zip(fresh, old) if a is None or abs(a - b) > 1e-6)
        print(f"{name:<14} {len(old)} weeks here, {len(fresh)} downloaded, {n} differ")
    text = get(SHILLER)
    open(os.path.join(RAW, "SP500_SHILLER.csv"), "w").write(text)
    rd = list(csv.DictReader(io.StringIO(text)))
    data = {(int(r["Date"][:4]), int(r["Date"][5:7])): float(r["SP500"]) for r in rd if r.get("SP500") and r["Date"] >= "1983"}
    compare("SP500_SHILLER", data, read_monthly(os.path.join(OUT, "SP500_SHILLER.txt")))
    print("raw files saved in data/history_raw/")


if __name__ == "__main__":
    main()
