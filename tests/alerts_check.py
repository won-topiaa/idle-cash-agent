"""Checks for the signal alerts (no network, no API key):
1. walking every month (or week) of history with one memory gives exactly one alert per new warning or entry run;
2. nothing is sent when no plan is saved, when the plan is only a draft, or when the user declined it;
3. a date before any data says no_data, a date long after the data adds a staleness note;
4. a new saved plan starts a new memory, and going back to an earlier date replays from scratch;
5. the similar past dates are all before the date checked minus 12 months (their outcome was already known);
6. the alert text never tells the user to buy or sell, and always leaves the choice to them."""
import os, sys, tempfile, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import idle_cash.backtest as bt
from idle_cash.signals import load_catalog, draft_plan, signal_answer
from idle_cash.state import State
from idle_cash.alerts import check_alerts
from idle_cash.messages import render_alert

cat = load_catalog()
TODAY = "2026-12-13"


def fresh():
    return State(os.path.join(tempfile.mkdtemp(), "s.json"))


def saved(preset, st=None):
    st = st or fresh()
    draft_plan(st, cat, {"preset": preset}, {}, TODAY)
    assert signal_answer(st, "approve", TODAY)["decision"] != "nothing_pending"
    return st


def runs(flags, lo, hi):
    n, prev = 0, False
    for j in range(lo, hi):
        if flags[j] and not prev:
            n += 1
        prev = flags[j]
    return n


def date_of(freq, key):
    if freq == "month":
        y, m = key
        nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
        return nxt - dt.timedelta(days=1)
    return key


# 1. one alert per run, for every preset
for preset in ("trend", "recession", "fear", "liquidity", "technical"):
    st = saved(preset)
    c = bt.prepare(st.data["signals"]["plan"], cat)
    keys, lo, hi, freq = c["keys"], c["lo"], c["hi"], c["freq"]
    got = {"warn": 0, "entry": 0, "warn_off": 0, "silent": 0}
    for j in range(lo, hi):
        r = check_alerts(st, cat, TODAY, date_of(freq, keys[j]).isoformat())
        assert r["decision"] in got, (preset, keys[j], r["decision"])
        got[r["decision"]] += 1
        if r["decision"] in ("warn", "entry"):
            for s in r["similar"]:
                d = dt.date.fromisoformat(s["date"]) if len(s["date"]) == 10 else dt.date(int(s["date"][:4]), int(s["date"][5:7]), 28)
                assert d <= date_of(freq, keys[j]) - dt.timedelta(days=360), (preset, keys[j], s["date"], "similar past too close")
            text = render_alert(r)
            assert "네가 정해" in text, preset
            for bad in ("지금 사", "지금 팔", "매수하세요", "매도하세요", "사야 해", "팔아야 해"):
                assert bad not in text, (preset, bad)
    # if a warning and an entry start at the same check, the warning goes first and the entry at the next check
    want_w = runs(c["W"], lo, hi)
    want_e = runs(c["E"], lo, hi)
    assert got["warn"] == want_w and got["entry"] == want_e, (preset, got, want_w, want_e)
    print(f"{preset}: {hi - lo} checks -> warn {got['warn']} (runs {want_w}), entry {got['entry']} (runs {want_e}), "
          f"warn_off {got['warn_off']}, silent {got['silent']}")

# 2. no plan, draft only, declined
st = fresh()
assert check_alerts(st, cat, TODAY)["decision"] == "no_plan"
draft_plan(st, cat, {"preset": "trend"}, {}, TODAY)
assert check_alerts(st, cat, TODAY)["decision"] == "no_plan", "a draft the user has not approved sends nothing"
signal_answer(st, "decline", TODAY)
assert check_alerts(st, cat, TODAY)["decision"] == "no_plan", "a declined draft sends nothing"
print("no plan / draft / declined: ok")

# 3. before the data, and long after it
st = saved("trend")
assert check_alerts(st, cat, TODAY, "1970-01-31")["decision"] == "no_data"
r = check_alerts(st, cat, "2027-06-30")
assert r["stale"] and any("fetch_history" in n for n in r["notes"]), r["notes"]
st = saved("technical")
r = check_alerts(st, cat, "2026-12-31")
assert r["stale"], "weekly data more than 10 days old"
print("no_data and staleness: ok")

# 4. new plan resets memory; going back replays
st = saved("trend")
assert check_alerts(st, cat, TODAY, "2007-11-30")["decision"] == "warn"
assert check_alerts(st, cat, TODAY, "2007-12-31")["decision"] == "silent"
saved("trend", st)  # the user saves again (a new plan)
assert check_alerts(st, cat, TODAY, "2007-12-31")["decision"] == "warn", "a new plan starts a new memory"
r = check_alerts(st, cat, TODAY, "2007-11-30")
assert r["decision"] == "warn" and any("재생" in n for n in r["notes"]), "going back replays from scratch"
print("memory reset and replay: ok")

print("ALERTS CHECK PASS")
