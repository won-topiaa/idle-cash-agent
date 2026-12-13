"""Step 3 of the signal feature: run a saved (or drafted) signal plan over past data.

What it answers, for the indicators the user picked:
  - when the warning and entry alerts would have gone off in the past,
  - what the S&P 500 did 3, 6 and 12 months after each alert (and the worst drop after an entry alert),
  - what a simple "cash on warning, back in on entry" rule would have done next to just holding,
  - which way of combining the picked indicators worked best on a TRAINING period, and how that same
    choice did on a later VALIDATION period it never saw.

Nothing here trades or advises. It only shows how the user's own rules behaved in the past.

Honest limits (also returned in every result):
  - monthly data (weekly for the technical set): daily rules are turned into monthly/weekly ones;
  - prices are S&P 500 price only (no dividends), cash earns 0%, no costs or taxes;
  - each value is used only after its release delay (release_lag_days), but some series were revised later;
  - the numbers in data/history were read from FRED / DataHub on 2026-12-13; tools/fetch_history.py
    downloads the raw files again so anyone can check them.
"""
from __future__ import annotations
import calendar, datetime as dt, json, math, os

HERE = os.path.dirname(os.path.abspath(__file__))
HIST = os.path.join(HERE, "..", "data", "history")
W_START = dt.date(2016, 12, 16)  # first Friday in the weekly files
HOLD_MONTHS, HOLD_WEEKS = 2, 8   # a reversal entry stays "on" this long after it fires (about 60 days)
HORIZONS = {"month": (3, 6, 12), "week": (13, 26, 52)}
PER_YEAR = {"month": 12, "week": 52}
MIN_ENTRIES = 3
WEEKLY_ITEMS = {"spx_200dma", "spx_10m", "spx_cross", "spx_rsi", "spx_mom12_1", "spx_drawdown", "vix", "vix_term"}
LIMITS = ["월 단위 자료(기술적 묶음은 주 단위)라서 일 단위 규칙을 월·주 단위로 바꿔 계산함",
          "S&P 500 가격만 봄(배당 빠짐). 현금 이자 0%, 거래 비용·세금 없음",
          "각 지표는 발표 지연만큼 늦춰서 씀. 다만 일부 지표는 나중에 고쳐진 값이라 실제보다 좋게 나올 수 있음",
          "자료는 2026-12-13에 FRED·DataHub에서 읽어 옮긴 값. tools/fetch_history.py로 원본을 다시 받아 대조할 수 있음",
          "과거 성적이 앞으로를 보장하지 않음. 이 결과는 알림 기준을 정하는 참고용"]


# ---------- data ----------
def _read(name):
    path = os.path.join(HIST, name + ".txt")
    if not os.path.exists(path):
        return None
    return [ln.split() for ln in open(path) if ln.strip() and not ln.startswith("#")]


def monthly(name):
    rows = _read(name)
    if rows is None:
        return None
    out = {}
    for r in rows:
        y = int(r[0])
        for m, v in enumerate(r[1:13], 1):
            if v != "NA":
                out[(y, m)] = float(v)
    return out


def weekly(name):
    rows = _read(name)
    if rows is None:
        return None
    vals = [float(v) if v != "NA" else None for r in rows for v in r]
    return {W_START + dt.timedelta(weeks=i): v for i, v in enumerate(vals) if v is not None}


def spx_monthly():
    s = monthly("SP500_SHILLER") or {}
    s = {k: v for k, v in s.items() if k <= (2016, 12)}
    s.update(monthly("SP500_FRED") or {})
    return s


def _mend(ym):
    y, m = ym
    return dt.date(y, m, calendar.monthrange(y, m)[1])


def _madd(ym, k):
    y, m = ym
    n = y * 12 + (m - 1) + k
    return (n // 12, n % 12 + 1)


# ---------- transforms on a regular series (list of values, None allowed) ----------
def _ma(xs, i, w):
    seg = xs[i - w + 1:i + 1] if i - w + 1 >= 0 else []
    return sum(seg) / w if len(seg) == w and None not in seg else None


def _rsi(xs, w):
    out = [None] * len(xs)
    gain = loss = None
    for i in range(1, len(xs)):
        if xs[i] is None or xs[i - 1] is None:
            continue
        d = xs[i] - xs[i - 1]
        g, l = max(d, 0), max(-d, 0)
        if i < w:
            continue
        if gain is None:
            ds = [xs[j] - xs[j - 1] for j in range(i - w + 1, i + 1)]
            gain = sum(max(x, 0) for x in ds) / w; loss = sum(max(-x, 0) for x in ds) / w
        else:
            gain = (gain * (w - 1) + g) / w; loss = (loss * (w - 1) + l) / w
        out[i] = 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)
    return out


def transform(kind, xs, freq, it):
    """Turn raw values into the indicator the rule reads. Windows in days/weeks map to months/weeks."""
    t = it["transform"]
    per = {"month": 21, "week": 5}[freq]  # trading days per period
    n = len(xs)
    out = [None] * n
    if kind == "level":
        return list(xs)
    if kind == "ma_gap":
        if t.get("step") == "month":
            w = t["window"] if freq == "month" else round(t["window"] * 52 / 12)
        else:
            w = max(2, round(t["window"] / per))
        for i in range(n):
            m = _ma(xs, i, w)
            out[i] = None if m is None or xs[i] is None else (xs[i] / m - 1) * 100
        return out
    if kind == "ma_cross":
        f, s = max(1, round(t["fast"] / per)), max(2, round(t["slow"] / per))
        for i in range(n):
            a, b = _ma(xs, i, f), _ma(xs, i, s)
            out[i] = None if a is None or b is None else (a / b - 1) * 100
        return out
    if kind == "rsi":
        return _rsi(xs, t["window"])
    if kind == "mom_12_1":
        a, b = (1, 12) if freq == "month" else (4, 52)
        for i in range(b, n):
            if xs[i - a] is not None and xs[i - b] is not None:
                out[i] = (xs[i - a] / xs[i - b] - 1) * 100
        return out
    if kind == "drawdown":
        w = 12 if freq == "month" else 52
        for i in range(w - 1, n):
            seg = xs[i - w + 1:i + 1]
            if None not in seg:
                out[i] = (xs[i] / max(seg) - 1) * 100
        return out
    if kind in ("change_diff", "change_pct", "yoy_pct", "net_liquidity"):
        if kind == "yoy_pct":
            k = 12 if freq == "month" else 52
        elif kind == "net_liquidity":
            k = 1 if freq == "month" else t["window"]
        elif t.get("step") == "month":
            k = t["window"]
        else:
            k = max(1, round(t["window"] / per))
        for i in range(k, n):
            if xs[i] is None or xs[i - k] is None:
                continue
            out[i] = xs[i] - xs[i - k] if kind == "change_diff" else (xs[i] / xs[i - k] - 1) * 100
        return out
    if kind == "from_min_pct":
        w = 12 if freq == "month" else t["window"]
        for i in range(w - 1, n):
            seg = xs[i - w + 1:i + 1]
            if None not in seg:
                out[i] = (xs[i] / min(seg) - 1) * 100
        return out
    if kind == "ratio":
        return list(xs)  # ratio is built in raw_series
    raise ValueError(f"transform {kind} not supported in the backtest")


# ---------- build one indicator on the decision calendar ----------
def raw_series(it, freq):
    """Return {period_key: raw value} for the item, or None when no file is here."""
    iid = it["id"]
    if iid.startswith("spx_"):
        return spx_monthly() if freq == "month" else weekly("W_SP500")
    if freq == "week":
        if iid == "vix":
            return weekly("W_VIXCLS")
        if iid == "vix_term":
            a, b = weekly("W_VIXCLS"), weekly("W_VXVCLS")
            return {k: a[k] / b[k] for k in a if k in b and b[k]}
        return None
    if iid == "vix_term":
        return None
    if iid == "net_liq":
        a, b, c = monthly("WALCL"), monthly("WTREGEN"), monthly("RRPONTSYD")
        if not (a and b and c):
            return None
        return {k: a[k] - b[k] - c[k] * 1000 for k in a if k in b and k in c}
    if iid == "claims":
        return monthly("ICSA")
    names = it["series"]
    return monthly(names[0]) if len(names) == 1 else None


def calendar_keys(freq, first, last):
    keys, k = [], first
    while k <= last:
        keys.append(k)
        k = _madd(k, 1) if freq == "month" else k + dt.timedelta(weeks=1)
    return keys


def aligned(it, freq, keys):
    """Indicator value known at each decision point (end of month / Friday), after the release delay."""
    raw = raw_series(it, freq)
    if not raw:
        return None
    lag = it.get("release_lag_days", 1)
    if freq == "week":
        obs = sorted(raw)
        xs = [raw[k] for k in obs]
        ind = transform(it["transform"]["kind"], xs, "week", it)
        out, j = [], -1
        for d in keys:
            while j + 1 < len(obs) and obs[j + 1] + dt.timedelta(days=max(0, lag - 1)) <= d:
                j += 1
            out.append(ind[j] if j >= 0 else None)
        return out
    first, last = min(raw), max(raw)
    months = calendar_keys("month", first, last)
    xs = [raw.get(m) for m in months]
    ind = dict(zip(months, transform(it["transform"]["kind"], xs, "month", it)))
    out = []
    for d in keys:
        # the newest month whose value was out by the end of month d
        m = d
        while m >= first and _mend(m) + dt.timedelta(days=lag if lag > 1 else 0) > _mend(d):
            m = _madd(m, -1)
        out.append(ind.get(m))
    return out


# ---------- rules ----------
def _cmp(op, v, x):
    return {">": v > x, "<": v < x, ">=": v >= x, "<=": v <= x}[op]


MIN_PCTILE_OBS = 24


def _thr(rule, vals, i):
    """The line a rule compares with at point i. A percentile line uses only values up to i (no future data)."""
    if "pctile" not in rule:
        return rule["value"]
    past = sorted(v for v in vals[:i + 1] if v is not None)
    if len(past) < MIN_PCTILE_OBS:
        return None
    k = (len(past) - 1) * rule["pctile"] / 100
    lo = int(k)
    return past[lo] + (past[min(lo + 1, len(past) - 1)] - past[lo]) * (k - lo)


def _test(rule, vals, i):
    v = vals[i]
    if v is None:
        return None
    x = _thr(rule, vals, i)
    return None if x is None else _cmp(rule["op"], v, x)


def active(rule, vals, freq):
    """For each decision point: is this rule 'on'? Crossings count as states (above / below the line);
    a reversal is on for about 60 days after it fires."""
    n = len(vals)
    if rule is None:
        return None
    op = rule["op"]
    on = [None] * n
    if op in (">", "<", ">=", "<="):
        return [_test(rule, vals, i) for i in range(n)]
    if op in ("cross_above", "cross_below"):
        side = {**rule, "op": ">" if op == "cross_above" else "<"}
        return [_test(side, vals, i) for i in range(n)]
    if op == "reversal":
        per = 30 if freq == "month" else 7
        win = max(1, math.ceil(rule["within_days"] / per))
        hold = HOLD_MONTHS if freq == "month" else HOLD_WEEKS
        fired_at = None
        for i, v in enumerate(vals):
            if v is None:
                continue
            armed = any(_test(rule["arm"], vals, j) for j in range(max(0, i - win), i))
            if armed and _test(rule["fire"], vals, i):
                fired_at = i
            elif _test(rule["arm"], vals, i):
                fired_at = None  # back in the danger zone: the earlier all-clear no longer stands
            on[i] = fired_at is not None and i - fired_at < hold
        return on
    raise ValueError(op)


# ---------- prices and stats ----------
def prices(freq, keys):
    p = spx_monthly() if freq == "month" else weekly("W_SP500")
    return [p.get(k) for k in keys]


def fwd(px, i, h):
    """Buy at the next period's price (i+1), hold h periods."""
    if i + 1 + h < len(px) and px[i + 1] and px[i + 1 + h]:
        return (px[i + 1 + h] / px[i + 1] - 1) * 100
    return None


def worst_after(px, i, h):
    seg = [x for x in px[i + 1:i + 2 + h] if x]
    if i + 1 + h >= len(px) or not seg:
        return None
    return (min(seg) / seg[0] - 1) * 100


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 2) if xs else None


def _hit(xs):
    xs = [x for x in xs if x is not None]
    return round(100 * sum(1 for x in xs if x > 0) / len(xs)) if xs else None


def equity_stats(rets, per_year):
    eq, peak, mdd = 1.0, 1.0, 0.0
    for r in rets:
        eq *= 1 + r
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
    yrs = len(rets) / per_year
    cagr = eq ** (1 / yrs) - 1 if yrs > 0 and eq > 0 else 0.0
    return {"cagr": round(cagr * 100, 2), "mdd": round(mdd * 100, 1), "growth": round(eq, 2)}


# ---------- the backtest ----------
def _combine(warn_on, entry_on, warn_k, entry_k, block):
    n = len(next(iter(warn_on.values())) if warn_on else next(iter(entry_on.values())))
    W, E = [], []
    for i in range(n):
        wc = sum(1 for a in warn_on.values() if a[i])
        ec = sum(1 for a in entry_on.values() if a[i])
        w = bool(warn_on) and wc >= warn_k
        e = bool(entry_on) and ec >= entry_k and not (block and w)
        W.append(w); E.append(e)
    return W, E


def _positions(W, E, start_in=True):
    pos, inside = [], start_in
    for w, e in zip(W, E):
        if inside and w:
            inside = False
        elif not inside and e:
            inside = True
        pos.append(1 if inside else 0)
    return pos


def _episodes(flags, lo, hi):
    return [i for i in range(max(lo, 1), hi) if flags[i] and not flags[i - 1]]


def _run(px, W, E, lo, hi, freq):
    """Stats for decision points lo..hi-1 (alerts) and the strategy over the same span."""
    pos = _positions(W, E)
    # return of period t (price t-1 -> t) uses the position decided at t-2 (decide at the end, buy next period)
    s_rets, b_rets, inside = [], [], 0
    for t in range(lo + 2, hi):
        if px[t] and px[t - 1]:
            r = px[t] / px[t - 1] - 1
            b_rets.append(r); s_rets.append(r * pos[t - 2]); inside += pos[t - 2]
    py = PER_YEAR[freq]
    strat, hold = equity_stats(s_rets, py), equity_stats(b_rets, py)
    h1, h2, h3 = HORIZONS[freq]
    ent, wrn = _episodes(E, lo, hi), _episodes(W, lo, hi)
    switches = sum(1 for t in range(lo + 1, hi) if pos[t] != pos[t - 1])
    return {"strategy": strat, "buy_hold": hold, "time_in_market": round(100 * inside / max(1, len(s_rets))),
            "switches": switches, "n_entry": len(ent), "n_warn": len(wrn),
            "entry_after": {f"{h}": _avg([fwd(px, i, h) for i in ent]) for h in (h1, h2, h3)},
            "entry_hit_12": _hit([fwd(px, i, h3) for i in ent]),
            "entry_worst_12": _avg([worst_after(px, i, h3) for i in ent]),
            "warn_after": {f"{h}": _avg([fwd(px, i, h) for i in wrn]) for h in (h1, h2, h3)},
            "all_after": {f"{h}": _avg([fwd(px, i, h) for i in range(lo, hi)]) for h in (h1, h2, h3)},
            "_ent": ent, "_wrn": wrn}


def _score(r):
    if r["n_entry"] < MIN_ENTRIES:
        return -1e9
    return r["strategy"]["cagr"] / max(abs(r["strategy"]["mdd"]), 5.0)


def _label(k, freq):
    return f"{k[0]}-{k[1]:02d}" if freq == "month" else k.isoformat()


def prepare(plan: dict, cat: dict) -> dict:
    """Every indicator of the plan on the decision calendar, with its warning/entry on-off states."""
    by_id = cat["by_id"]
    items = plan["items"]
    want_week = any(i["id"] == "vix_term" for i in items) or plan.get("preset") == "technical"
    freq = "week" if want_week and all(i["id"] in WEEKLY_ITEMS for i in items) else "month"
    notes, skipped = [], []
    if freq == "week":
        notes.append("기술적 지표라 주 단위로 계산했어(200일선은 40주선, 50/200일 교차는 10/40주 교차로 근사). 자료가 2016년 12월부터라 10년뿐이야.")
    first = (1984, 1) if freq == "month" else W_START
    last = (2026, 11) if freq == "month" else max(weekly("W_SP500"))
    keys = calendar_keys(freq, first, last)
    px = prices(freq, keys)
    warn_on, entry_on, used = {}, {}, []
    vals_by = {}
    for i in items:
        it = by_id[i["id"]]
        vals = aligned(it, freq, keys) if it.get("backtest") else None
        if vals is None or all(v is None for v in vals):
            skipped.append(i["name"]); continue
        vals_by[i["id"]] = vals
        if i.get("warn"):
            warn_on[i["id"]] = active(i["warn"], vals, freq)
        if i.get("entry"):
            entry_on[i["id"]] = active(i["entry"], vals, freq)
        used.append(i)
    if skipped:
        notes.append(f"{', '.join(skipped)}: 여기엔 긴 과거 자료가 없어서 백테스트에서 뺐어. 지금 값 알림에는 그대로 써.")
    if not entry_on:
        return {"invalid": True, "notes": notes}
    # start when every used indicator has a value, end at the last price
    allv = list(warn_on.values()) + list(entry_on.values())
    lo = next(i for i in range(len(keys)) if all(a[i] is not None for a in allv) and px[i])
    hi = max(i for i in range(len(keys)) if px[i]) + 1
    for a in allv:  # treat a missing value later on (e.g. a blank month) as "off"
        for j in range(len(a)):
            if a[j] is None:
                a[j] = False
    W, E = _combine(warn_on, entry_on, plan.get("warn_k", 1), plan.get("entry_k", 1), plan.get("block_entry_on_warn", True))
    return {"freq": freq, "keys": keys, "px": px, "used": used, "vals": vals_by, "warn_on": warn_on,
            "entry_on": entry_on, "W": W, "E": E, "lo": lo, "hi": hi, "notes": notes, "by_id": by_id}


def backtest_plan(plan: dict, cat: dict, today: str | None = None) -> dict:
    c = prepare(plan, cat)
    if c.get("invalid"):
        return {"decision": "invalid", "errors": ["과거 자료로 시험할 수 있는 진입 지표가 없어."], "notes": c["notes"]}
    freq, keys, px, used, warn_on, entry_on = c["freq"], c["keys"], c["px"], c["used"], c["warn_on"], c["entry_on"]
    lo, hi, notes, by_id = c["lo"], c["hi"], c["notes"], c["by_id"]
    start = keys[lo]
    if freq == "week":
        split = next(i for i, k in enumerate(keys) if k > dt.date(2021, 12, 31))
    else:
        split_key = (2012, 12) if start <= (1995, 12) else _madd(start, (_mdiff(start, keys[hi - 1]) * 6) // 10)
        split = keys.index(split_key) + 1
    n_w, n_e = len(warn_on), len(entry_on)
    W, E = c["W"], c["E"]
    mine = {"train": _run(px, W, E, lo, split, freq), "valid": _run(px, W, E, split, hi, freq),
            "all": _run(px, W, E, lo, hi, freq)}
    # search on the training span only
    grid = []
    for wk in (range(1, n_w + 1) if n_w else [1]):
        for ek in range(1, n_e + 1):
            for bl in (True, False):
                Wg, Eg = _combine(warn_on, entry_on, wk, ek, bl)
                r = _run(px, Wg, Eg, lo, split, freq)
                grid.append(((wk, ek, bl), _score(r), r))
    grid.sort(key=lambda g: -g[1])
    (bwk, bek, bbl), bscore, btrain = grid[0]
    Wb, Eb = _combine(warn_on, entry_on, bwk, bek, bbl)
    best = {"warn_k": bwk, "entry_k": bek, "block_entry_on_warn": bbl, "train": btrain,
            "valid": _run(px, Wb, Eb, split, hi, freq), "all": _run(px, Wb, Eb, lo, hi, freq),
            "found_enough_entries": bscore > -1e9}
    same = (bwk, bek, bbl) == (plan.get("warn_k"), plan.get("entry_k"), plan.get("block_entry_on_warn"))
    # each indicator alone
    alone = []
    h3 = HORIZONS[freq][2]
    for i in used:
        row = {"id": i["id"], "name": i["name"]}
        if i["id"] in entry_on:
            ep = _episodes(entry_on[i["id"]], lo, hi)
            row.update(entry_n=len(ep), entry_12=_avg([fwd(px, j, h3) for j in ep]), entry_hit=_hit([fwd(px, j, h3) for j in ep]))
        if i["id"] in warn_on:
            ep = _episodes(warn_on[i["id"]], lo, hi)
            row.update(warn_n=len(ep), warn_12=_avg([fwd(px, j, h3) for j in ep]))
        alone.append(row)
    # the alerts the user's own setting gave, newest first, with what came next
    timeline = []
    for kind, idx in (("진입", mine["all"]["_ent"]), ("경고", mine["all"]["_wrn"])):
        for j in idx:
            on = [x["name"] for x in used if (entry_on if kind == "진입" else warn_on).get(x["id"], [False] * len(keys))[j]]
            timeline.append({"date": _label(keys[j], freq), "kind": kind, "by": on,
                             "after_12": None if fwd(px, j, h3) is None else round(fwd(px, j, h3), 1),
                             "worst_12": None if kind != "진입" or worst_after(px, j, h3) is None else round(worst_after(px, j, h3), 1)})
    timeline.sort(key=lambda r: r["date"], reverse=True)
    # where things stand at the latest data point
    k = len(keys) - 1
    from .signals import rt
    now = {"date": _label(keys[k], freq),
           "warn_on": [f"{x['name']}({rt(by_id[x['id']], x['warn'])})" for x in used if warn_on.get(x["id"]) and warn_on[x["id"]][k]],
           "entry_on": [f"{x['name']}({rt(by_id[x['id']], x['entry'])})" for x in used if entry_on.get(x["id"]) and entry_on[x["id"]][k]],
           "warn": W[k], "entry": E[k]}
    for r in (mine["train"], mine["valid"], mine["all"], best["train"], best["valid"], best["all"]):
        r.pop("_ent", None); r.pop("_wrn", None)
    if mine["all"]["n_entry"] < MIN_ENTRIES:
        notes.append(f"진입 알림이 전체 기간에 {mine['all']['n_entry']}번뿐이라 평균을 믿기 어려워.")
    if not best["found_enough_entries"]:
        notes.append("학습 기간에 진입 알림이 3번 이상 나온 조합이 없어서 '가장 나은 조합'을 고를 수 없었어.")
    return {"decision": "done", "plan_name": plan["name"], "freq": freq, "unit": "개월" if freq == "month" else "주",
            "horizons": HORIZONS[freq], "period": {"from": _label(start, freq), "split": _label(keys[split - 1], freq),
                                                  "to": _label(keys[hi - 1], freq)},
            "items_used": [i["name"] for i in used], "n_warn_items": n_w, "n_entry_items": n_e,
            "mine": {"warn_k": plan.get("warn_k"), "entry_k": plan.get("entry_k"),
                     "block_entry_on_warn": plan.get("block_entry_on_warn"), **mine},
            "best": best, "best_is_mine": same, "alone": alone, "timeline": timeline[:40], "now": now,
            "notes": notes, "limits": LIMITS, "ran": today}


def _mdiff(a, b):
    return (b[0] - a[0]) * 12 + (b[1] - a[1])


def preset_plan(cat, key):
    p = cat["presets"][key]
    items = [{"id": i, "name": cat["by_id"][i]["name"], "family": cat["by_id"][i]["family"],
              "warn": cat["by_id"][i]["warn"], "entry": cat["by_id"][i]["entry"]} for i in p["items"]]
    return {"name": p["name"], "preset": key, "items": items, "warn_k": p["warn_k"], "entry_k": p["entry_k"],
            "block_entry_on_warn": p["block_entry_on_warn"]}


def run_for_state(state, cat: dict, which: str | None, today: str) -> dict:
    """Backtest the pending draft (if any, or when which='pending') or the saved plan ('saved')."""
    ns = state.data.setdefault("signals", {})
    plan = None
    if which in (None, "pending") and ns.get("pending"):
        plan, which = ns["pending"], "pending"
    elif which in (None, "saved") and ns.get("plan"):
        plan, which = ns["plan"], "saved"
    if not plan:
        return {"decision": "no_plan"}
    res = backtest_plan(plan, cat, today)
    res["which"] = which
    if res["decision"] == "done":
        ns.setdefault("backtests", []).append(
            {"date": today, "which": which, "name": plan["name"], "period": res["period"],
             "mine": {k: res["mine"][k] for k in ("warn_k", "entry_k", "block_entry_on_warn")},
             "best": {k: res["best"][k] for k in ("warn_k", "entry_k", "block_entry_on_warn")},
             "valid_mine": res["mine"]["valid"]["strategy"], "valid_best": res["best"]["valid"]["strategy"]})
        ns["backtests"] = ns["backtests"][-10:]
    return res
