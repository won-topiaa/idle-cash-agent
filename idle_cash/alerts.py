"""Step 4 of the signal feature: tell the user when the timing they set ahead of time has come.

check_alerts() reads the saved signal plan, works out today's warning/entry state from the data in
data/history (only values already released), and sends an alert only when a warning or an entry turns on
in a NEW episode. The alert carries:
  - which indicators are on, with their values,
  - the past times that looked most like now (nearest neighbours on the same indicators, using only data
    known at the time) and what the S&P 500 did in the 12 months after each,
  - how the same alert did in the past,
and always ends with: the choice is yours. Nothing is bought or sold. If the user wants to act, the agent
can run the invest check, whose plan still needs their approval.

as_of lets anyone replay a past date ("what would the alert have said at the end of 2007-11?") with only the
data that was out by then.
"""
from __future__ import annotations
import datetime as dt, math
from .backtest import prepare, fwd, worst_after, _episodes, _label, _mend, HORIZONS
from .signals import rt, _u

STATE_WORDS = {"ma_gap": ("평균 아래", "평균 위"), "ma_cross": ("단기 평균이 장기 평균 아래", "단기 평균이 장기 평균 위"),
               "mom_12_1": ("마이너스", "플러스"), "yoy_pct": ("마이너스", "플러스")}


def _unit(it):
    u = it.get("unit", "")
    return "%p" if "%p" in u else "%" if "%" in u else "배" if "배" in u else _u(it)


def _state_text(it, rule):
    """A crossing rule that has stayed on reads as a state ('평균 위'), not as the moment it crossed."""
    kind = it["transform"]["kind"]
    if rule["op"] in ("cross_above", "cross_below") and rule.get("value") == 0 and kind in STATE_WORDS:
        return STATE_WORDS[kind][1 if rule["op"] == "cross_above" else 0]
    return rt(it, rule)

STALE_DAYS = {"month": 45, "week": 10}
N_SIMILAR = 3


def _key_for(freq, keys, when: dt.date):
    """Last decision point that was complete on date `when`."""
    if freq == "month":
        cand = [i for i, k in enumerate(keys) if _mend(k) <= when]
    else:
        cand = [i for i, k in enumerate(keys) if k <= when]
    return cand[-1] if cand else None


def _date_of(freq, k):
    return _mend(k) if freq == "month" else k


def _run_start(flags, k):
    j = k
    while j > 0 and flags[j - 1]:
        j -= 1
    return j


def _similar(c, k, want):
    """Past points whose indicator values were closest to point k (z-scores from data up to k only)."""
    ids = [i["id"] for i in c["used"] if c["vals"][i["id"]][k] is not None]
    h = HORIZONS[c["freq"]][-1]
    stats = {}
    for iid in ids:
        xs = [v for v in c["vals"][iid][c["lo"]:k + 1] if v is not None]
        mu = sum(xs) / len(xs)
        sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / len(xs)) or 1.0
        stats[iid] = (mu, sd)
    cands = []
    for j in range(c["lo"], k - h):
        if any(c["vals"][iid][j] is None for iid in ids):
            continue
        d = math.sqrt(sum(((c["vals"][iid][j] - c["vals"][iid][k]) / stats[iid][1]) ** 2 for iid in ids) / max(1, len(ids)))
        same = (c["W"][j] if want == "warn" else c["E"][j])
        cands.append((0 if same else 1, d, j))
    cands.sort()
    gap = 6 if c["freq"] == "month" else 26
    picked = []
    for _, d, j in cands:
        if all(abs(j - p) >= gap for p, _ in picked):
            picked.append((j, d))
        if len(picked) == N_SIMILAR:
            break
    px = c["px"]
    return [{"date": _label(c["keys"][j], c["freq"]), "distance": round(d, 2),
             "after_12": None if fwd(px, j, h) is None else round(fwd(px, j, h), 1),
             "worst_12": None if worst_after(px, j, h) is None else round(worst_after(px, j, h), 1)} for j, d in picked]


def _past_same(c, k, want):
    h = HORIZONS[c["freq"]][-1]
    flags = c["W"] if want == "warn" else c["E"]
    eps = [j for j in _episodes(flags, c["lo"], k - h)]
    rets = [fwd(c["px"], j, h) for j in eps]
    rets = [r for r in rets if r is not None]
    base = [fwd(c["px"], j, h) for j in range(c["lo"], k - h)]
    base = [r for r in base if r is not None]
    return {"n": len(rets), "avg_12": round(sum(rets) / len(rets), 1) if rets else None,
            "up_pct": round(100 * sum(1 for r in rets if r > 0) / len(rets)) if rets else None,
            "base_12": round(sum(base) / len(base), 1) if base else None}


def _on_list(c, k, kind):
    by = c["by_id"]
    out = []
    for i in c["used"]:
        flags = (c["warn_on"] if kind == "warn" else c["entry_on"]).get(i["id"])
        if flags and flags[k]:
            v = c["vals"][i["id"]][k]
            out.append({"id": i["id"], "name": i["name"], "rule": _state_text(by[i["id"]], i[kind]),
                        "value": None if v is None else round(v, 2), "unit": _unit(by[i["id"]])})
    return out


def check_alerts(state, cat: dict, today: str, as_of: str | None = None) -> dict:
    ns = state.data.setdefault("signals", {})
    plan = ns.get("plan")
    if not plan:
        return {"decision": "no_plan"}
    c = prepare(plan, cat)
    if c.get("invalid"):
        return {"decision": "no_plan", "notes": c["notes"]}
    freq, keys = c["freq"], c["keys"]
    today_d = dt.date.fromisoformat(today)
    when = dt.date.fromisoformat(as_of) if as_of else today_d
    k = _key_for(freq, keys, when)
    if k is None or k < c["lo"]:
        return {"decision": "no_data", "as_of": as_of}
    k = min(k, c["hi"] - 1)
    notes = list(c["notes"])
    data_date = _date_of(freq, keys[k])
    stale = (when - data_date).days > STALE_DAYS[freq]
    if stale:
        notes.append(f"자료가 {data_date}까지라 {(when - data_date).days}일 지났어. tools/fetch_history.py로 새로 받아야 정확해.")
    missing = [i["name"] for i in c["used"] if c["vals"][i["id"]][k] is None]
    if missing:
        notes.append(f"{', '.join(missing)}: 이 시점 값이 아직 발표 전이라 꺼진 걸로 봤어.")
    mem = ns.setdefault("alerts", {"plan_saved": None, "warn_from": None, "entry_from": None, "checked": None, "log": []})
    plan_id = f"{plan.get('saved')}#{plan.get('save_no', 0)}"
    if mem.get("plan_saved") != plan_id:  # a new plan (even one saved the same day) starts a new memory
        mem.update(plan_saved=plan_id, warn_from=None, entry_from=None, checked=None)
    if mem.get("checked") and as_of and as_of < mem["checked"]:  # replaying an earlier date: start over
        mem.update(warn_from=None, entry_from=None)
        notes.append("예전 날짜로 돌아가서 다시 봤어(재생). 그 시점까지 나온 자료만 썼어.")
    W, E = c["W"][k], c["E"][k]
    w_from = _label(keys[_run_start(c["W"], k)], freq) if W else None
    e_from = _label(keys[_run_start(c["E"], k)], freq) if E else None
    new_warn = W and w_from != mem.get("warn_from")
    new_entry = E and e_from != mem.get("entry_from")
    warn_off = (not W) and mem.get("warn_from") is not None and not E
    mem["warn_from"], mem["entry_from"] = w_from, e_from
    if new_warn and new_entry:  # one message per check: send the warning now, the entry at the next check
        mem["entry_from"] = None
    mem["checked"] = as_of or today
    base = {"plan_name": plan["name"], "freq": freq, "at": _label(keys[k], freq), "as_of": as_of or today,
            "warn_on": _on_list(c, k, "warn"), "entry_on": _on_list(c, k, "entry"),
            "warn": W, "entry": E, "warn_k": plan.get("warn_k"), "entry_k": plan.get("entry_k"),
            "n_warn_items": len(c["warn_on"]), "n_entry_items": len(c["entry_on"]),
            "notes": notes, "stale": stale}
    if new_warn or new_entry:
        kind = "warn" if new_warn else "entry"
        since = w_from if kind == "warn" else e_from
        res = {**base, "decision": kind, "since": since, "similar": _similar(c, k, kind),
               "past_same": _past_same(c, k, kind)}
    elif warn_off:
        res = {**base, "decision": "warn_off"}
    else:
        res = {**base, "decision": "silent"}
    mem["log"] = (mem.get("log") or [])[-19:] + [{"as_of": as_of or today, "at": base["at"], "decision": res["decision"]}]
    return res
