"""Checks for the signal backtest (no network):
1. no look-ahead: scrambling every value after a cut date must not change any alert before it;
2. known episodes: the presets warn in the 2008 and 2020 sell-offs;
3. the result is the same on every run."""
import os, sys, random, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import idle_cash.backtest as bt
from idle_cash.signals import load_catalog

cat = load_catalog()


def flags(plan, freq):
    keys = bt.calendar_keys(freq, (1984, 1) if freq == "month" else bt.W_START,
                            (2026, 11) if freq == "month" else max(bt.weekly("W_SP500")))
    out = {}
    for i in plan["items"]:
        it = cat["by_id"][i["id"]]
        v = bt.aligned(it, freq, keys)
        if v is None:
            continue
        for kind in ("warn", "entry"):
            if i.get(kind):
                out[(i["id"], kind)] = bt.active(i[kind], v, freq)
    return keys, out


# 1. look-ahead
for preset, freq, cut in (("trend", "month", (2008, 6)), ("recession", "month", (2008, 6)), ("fear", "month", (2020, 1)),
                          ("liquidity", "month", (2015, 6)), ("technical", "week", dt.date(2020, 1, 3))):
    plan = bt.preset_plan(cat, preset)
    keys, before = flags(plan, freq)
    orig_m, orig_w, orig_s = bt.monthly, bt.weekly, bt.spx_monthly
    rnd = random.Random(7)

    def scramble(d):
        if d is None:
            return d
        return {k: (v * rnd.uniform(0.2, 3.0) if k > cut else v) for k, v in d.items()}

    bt.monthly = lambda n: scramble(orig_m(n))
    bt.weekly = lambda n: scramble(orig_w(n))
    bt.spx_monthly = lambda: scramble(orig_s())
    try:
        _, after = flags(plan, freq)
    finally:
        bt.monthly, bt.weekly, bt.spx_monthly = orig_m, orig_w, orig_s
    stop = keys.index(cut) if cut in keys else next(j for j, k in enumerate(keys) if k > cut)
    for key in before:
        assert before[key][:stop + 1] == after[key][:stop + 1], (preset, key, "uses data after the decision date")
    print(f"no look-ahead: {preset} ok up to {cut}")

# 2. known episodes (monthly)
keys, f = flags(bt.preset_plan(cat, "trend"), "month")
w10 = f[("spx_10m", "warn")]
assert w10[keys.index((2008, 1))] and w10[keys.index((2020, 3))], "S&P under its 10-month line in 2008 and 2020"
assert not w10[keys.index((2021, 6))], "and above it in mid-2021"
keys, f = flags(bt.preset_plan(cat, "recession"), "month")
assert f[("t10y3m", "warn")][keys.index((2007, 3))] and f[("sahm", "warn")][keys.index((2008, 7))], "curve and Sahm in 2007-08"
keys, f = flags(bt.preset_plan(cat, "fear"), "month")
assert f[("vix", "warn")][keys.index((2008, 10))] and f[("vix", "warn")][keys.index((2020, 3))], "VIX above 25 in 2008 and 2020"
print("known episodes ok")

# 3. same result twice
a = bt.backtest_plan(bt.preset_plan(cat, "liquidity"), cat, "2026-12-13")
b = bt.backtest_plan(bt.preset_plan(cat, "liquidity"), cat, "2026-12-13")
assert a == b
print("BACKTEST CHECK PASS")
