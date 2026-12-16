"""Build the user's own tokenized-stock portfolio from their criteria, on past monthly prices.

Flow: the model turns the user's words into a request -> build() checks what is missing and returns questions
(most important first) -> with the answers it searches weights on the training years under the user's limits
-> it shows the result next to the S&P 500 on the training years AND on held-back validation years -> the user
tweaks ("엔비디아 10%로", "코카콜라 빼") and build() runs again from the last result -> the user saves the
weights through draft_user_plan {"use_portfolio": true} + save_user_plan (human approves). Nothing is bought here.

Prices: data/prices/monthly.csv, made by tools/fetch_prices.py on the user's PC. Monthly rebalancing, no costs,
risk-free rate 0. The best weights of the past are not the best weights of the future: the validation years
are always shown, and the limits below are stated assumptions in profile.json (assumptions_invest.portfolio).
"""
from __future__ import annotations
import csv, json, math, os, random

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRICES = os.path.join(HERE, "data", "prices", "monthly.csv")
META = os.path.join(HERE, "data", "prices", "meta.json")

OBJECTIVES = {"sharpe": "위험 대비 수익 최대", "return": "수익 최대", "min_drawdown": "하락 최소"}
DEFAULT_LIMITS = {  # used when profile.json has no assumptions_invest.portfolio
    "1": {"max_drawdown_pct": -15, "max_weight_pct": 20, "max_sector_pct": 30, "objective": "min_drawdown"},
    "2": {"max_drawdown_pct": -20, "max_weight_pct": 25, "max_sector_pct": 35, "objective": "sharpe"},
    "3": {"max_drawdown_pct": -25, "max_weight_pct": 30, "max_sector_pct": 40, "objective": "sharpe"},
    "4": {"max_drawdown_pct": -35, "max_weight_pct": 35, "max_sector_pct": 50, "objective": "sharpe"},
    "5": {"max_drawdown_pct": -45, "max_weight_pct": 40, "max_sector_pct": 60, "objective": "return"},
}
QUESTIONS = {
    "max_drawdown_pct": {"ask": "과거에 가장 크게 떨어졌을 때 몇 %까지 버틸 수 있어?",
                         "choices": ["-15% (안정)", "-25% (중간)", "-35% (공격)", "알아서 해 (위험 단계 기본값)"]},
    "objective": {"ask": "제일 중요한 게 뭐야?",
                  "choices": ["위험 대비 수익", "수익 최대", "하락 최소", "알아서 해"]},
}
OPTIONAL = [
    {"field": "include / exclude", "ask": "꼭 넣거나 빼고 싶은 종목이나 업종 있어?"},
    {"field": "max_names / max_weight_pct", "ask": "종목 몇 개 정도, 한 종목 최대 몇 %가 좋아?"},
    {"field": "fixed", "ask": "비중을 직접 정하고 싶은 종목 있어? (예: 엔비디아 10%)"},
]
TRAIN_MONTHS, VALID_MONTHS = 84, 36
LABELS = {"max_drawdown_pct": "최대 하락 한도(%)", "objective": "목표", "max_weight_pct": "한 종목 최대(%)",
          "max_sector_pct": "한 업종 최대(%)", "max_names": "최대 종목 수", "min_names": "최소 종목 수",
          "min_weight_pct": "한 종목 최소(%)"}


def _ns(state):
    s = state.data.setdefault("portfolio", {})
    s.setdefault("last", None); s.setdefault("history", [])
    return s


# ---------- data ----------
def load_prices(path: str | None = None):
    path = path or PRICES
    if not os.path.exists(path):
        return None
    rows = list(csv.reader(open(path)))
    head, body = rows[0], rows[1:]
    months = [r[0] for r in body]
    series = {t: [float(r[i]) if i < len(r) and r[i] else None for r in body] for i, t in enumerate(head) if i}
    return {"months": months, "series": series}


def _returns(prices: list):
    return [None if a is None or b is None or a <= 0 else b / a - 1 for a, b in zip(prices, prices[1:])]


def metrics(rets: list) -> dict:
    n = len(rets)
    growth, peak, worst, wealth = 1.0, 1.0, 0.0, []
    for r in rets:
        growth *= 1 + r
        wealth.append(growth)
        peak = max(peak, growth)
        worst = min(worst, growth / peak - 1)
    mean = sum(rets) / n
    sd = math.sqrt(sum((r - mean) ** 2 for r in rets) / (n - 1)) if n > 1 else 0.0
    cagr = growth ** (12 / n) - 1
    vol = sd * math.sqrt(12)
    w12 = min((wealth[i] / (wealth[i - 12] if i >= 12 else 1.0) - 1) for i in range(11, n)) if n >= 12 else None
    return {"cagr_pct": round(cagr * 100, 2), "vol_pct": round(vol * 100, 2), "max_drawdown_pct": round(worst * 100, 2),
            "sharpe": round(mean * 12 / vol, 2) if vol else None, "worst_12m_pct": round(w12 * 100, 2) if w12 is not None else None,
            "months": n}


def _port(weights: dict, rets: dict, idx: range) -> list:
    return [sum(w * rets[t][i] for t, w in weights.items()) for i in idx]


# ---------- limits ----------
def _project(w: dict, fixed: dict, cap: float, sectors: dict, scap: float, total: float) -> dict:
    """Scale the free weights to `total`, then push them under the stock cap and the sector cap."""
    free = {t: max(v, 0.0) for t, v in w.items() if t not in fixed}
    s = sum(free.values()) or 1.0
    free = {t: v * total / s for t, v in free.items()}
    for _ in range(60):
        moved = False
        over = {t: v - cap for t, v in free.items() if v > cap + 1e-9}
        if over:
            moved = True
            for t in over:
                free[t] = cap
            room = {t: cap - v for t, v in free.items() if v < cap - 1e-9}
            ex, rs = sum(over.values()), sum(room.values())
            for t in room:
                free[t] += ex * room[t] / rs if rs else 0
        load = {}
        for t, v in list(free.items()) + list(fixed.items()):
            sec = sectors.get(t)
            if sec:
                load[sec] = load.get(sec, 0) + v
        for sec, tot in load.items():
            if tot > scap + 1e-9:
                in_sec = [t for t in free if sectors.get(t) == sec]
                cut = tot - scap
                base = sum(free[t] for t in in_sec)
                if base <= 0:
                    continue
                moved = True
                for t in in_sec:
                    free[t] -= cut * free[t] / base
                others = {t: v for t, v in free.items() if sectors.get(t) != sec and v < cap - 1e-9}
                os_ = sum(others.values()) or 0
                for t in others:
                    free[t] += cut * (others[t] / os_ if os_ else 1 / len(others))
        if not moved:
            break
    return {**free, **fixed}


def _ok(w, cap, sectors, scap, fixed):
    if any(v > cap + 0.005 for t, v in w.items() if t not in fixed):
        return False
    load = {}
    for t, v in w.items():
        if sectors.get(t):
            load[sectors[t]] = load.get(sectors[t], 0) + v
    return all(v <= scap + 0.005 for v in load.values())


# ---------- the build ----------
def build(state, request: dict, profile: dict, snap: dict, today: str, prices=None) -> dict:
    ns = _ns(state)
    req = dict(request or {})
    base = None
    if req.pop("base", None) == "last":
        if not ns["last"]:
            return {"decision": "nothing_to_adjust", "message": "아직 만든 포트폴리오가 없어."}
        base = ns["last"]
        merged = dict(base["criteria"])
        for k in ("include", "exclude"):
            if k in req:
                merged[k] = sorted(set(merged.get(k) or []) | set(req.pop(k)))
        if "fixed" in req:
            merged["fixed"] = {**(merged.get("fixed") or {}), **req.pop("fixed")}
        merged.update(req)
        req = merged

    risk = int(req.get("risk_level") or (profile.get("preferences") or {}).get("risk_level", 3))
    limits_all = (profile.get("assumptions_invest") or {}).get("portfolio") or DEFAULT_LIMITS
    lim = dict(limits_all[str(risk)])
    use_defaults = bool(req.get("use_defaults"))
    questions, defaults_used = [], []
    for key in ("max_drawdown_pct", "objective"):
        if req.get(key) is None:
            if use_defaults:
                req[key] = lim[key]
                defaults_used.append({"field": key, "value": lim[key], "why": f"위험 {risk}단계 기본값"})
            else:
                questions.append({"field": key, **QUESTIONS[key]})
    if questions:
        return {"decision": "need_info", "questions": questions[:2], "risk_level": risk,
                "message": "포트폴리오를 짜기 전에 이것만 알려 줘."}
    if req["objective"] not in OBJECTIVES:
        return {"decision": "need_info", "questions": [{"field": "objective", **QUESTIONS["objective"]}],
                "message": f"목표는 {', '.join(OBJECTIVES.values())} 중 하나로 알려 줘."}
    if req.get("sectors") and req.get("max_sector_pct") is None:
        req["max_sector_pct"] = 100  # "기술주로만": one sector may hold everything
    for key, dflt in (("max_weight_pct", lim["max_weight_pct"]), ("max_sector_pct", lim["max_sector_pct"]),
                      ("min_weight_pct", 5),
                      ("max_names", 8), ("min_names", 4)):
        if req.get(key) is None:
            req[key] = dflt
            defaults_used.append({"field": key, "value": dflt, "why": f"위험 {risk}단계 기본값" if key in ("max_weight_pct", "max_sector_pct") else "기본값"})

    from_file = prices is None
    prices = prices or load_prices()
    if not prices:
        return {"decision": "no_prices", "message": ("종목별 과거 가격 자료가 아직 없어. 네 PC에서 python tools/fetch_prices.py 를 "
                                                     "돌리고 data/prices 를 저장소에 올리면 바로 계산할 수 있어.")}
    meta = json.load(open(META)) if (from_file and os.path.exists(META)) else {"source": "prices passed in by the caller"}

    # universe: the user's buy list, plus include, minus exclude (tickers or sectors)
    info = {s["token"]: s for s in snap.get("stocks", [])}
    info["SPYx"] = {"token": "SPYx", "ticker": "SPY", "sector": None, "beta": 1.0, "xstock_listed": True}
    allowed = (profile.get("invest_preferences") or {}).get("allowed_tokens") or list(info)
    excl = set(req.get("exclude") or [])
    tokens, out = [], []
    for t in list(dict.fromkeys(list(allowed) + list(req.get("include") or []))):
        s = info.get(t)
        if not s:
            out.append({"token": t, "reason": "종목 자료에 없음"}); continue
        if t in excl or (s.get("sector") and s["sector"] in excl):
            out.append({"token": t, "reason": "네가 뺌"}); continue
        if req.get("sectors") and s.get("sector") not in req["sectors"] and t not in (req.get("include") or []):
            continue  # outside the sectors the user chose: not a candidate, not worth listing
        if not s.get("xstock_listed", True):
            out.append({"token": t, "reason": "xStocks 목록에 없음"}); continue
        tokens.append(t)

    months = prices["months"][-(TRAIN_MONTHS + VALID_MONTHS + 1):]
    off = len(prices["months"]) - len(months)
    rets = {}
    for t in tokens:
        p = prices["series"].get(info[t]["ticker"])
        r = _returns(p[off:]) if p else None
        if not r or any(x is None for x in r):
            out.append({"token": t, "reason": "가격 자료가 비거나 모자람"}); continue
        rets[t] = r
    n = len(months) - 1
    spy = prices["series"].get("SPY")
    if n < 60 + 12 or spy is None:
        return {"decision": "no_prices", "message": f"가격 자료가 {n}개월뿐이라 학습·검증을 나눌 수 없어 (최소 72개월)."}
    valid_n = min(VALID_MONTHS, n // 3)
    train, valid = range(0, n - valid_n), range(n - valid_n, n)
    spy_r = _returns(spy[off:])

    fixed = {}
    for t, pct in (req.get("fixed") or {}).items():
        if t not in rets:
            out.append({"token": t, "reason": "비중을 정했지만 가격 자료가 없어 못 넣음"}); continue
        fixed[t] = float(pct) / 100
    free_total = 1 - sum(fixed.values())
    if free_total < -1e-9:
        return {"decision": "invalid", "message": "직접 정한 비중 합이 100%를 넘어."}
    cap, scap = req["max_weight_pct"] / 100, req["max_sector_pct"] / 100
    sectors = {t: info[t].get("sector") for t in rets}
    free = [t for t in rets if t not in fixed]
    kept_names = False
    if base:  # a tweak keeps the earlier names and re-weights them, unless that can't fill the rest
        prev = [x["token"] for x in base["weights"]] + list(req.get("include") or [])
        narrow = [t for t in free if t in prev]
        if narrow and len(narrow) * cap >= free_total - 1e-9:
            free, kept_names = narrow, True
    kmax = max(1, min(int(req["max_names"]) - len(fixed), len(free)))
    kmin = max(1, min(int(req["min_names"]) - len(fixed), kmax))
    # with a cap, k stocks can hold at most k*cap: need enough names to place all the free weight
    kmin = max(kmin, min(kmax, math.ceil(free_total / cap - 1e-9) if cap else kmin))
    mdd = req["max_drawdown_pct"]
    obj = req["objective"]

    def score(m):
        return {"sharpe": m["sharpe"] or -9, "return": m["cagr_pct"], "min_drawdown": m["max_drawdown_pct"]}[obj]

    rnd = random.Random(7)  # same answer every run for the same data and criteria
    best, best_any = None, None

    def consider(w):
        nonlocal best, best_any
        w = {t: v for t, v in w.items() if v > 1e-6}
        if not _ok(w, cap, sectors, scap, fixed) or abs(sum(w.values()) - 1) > 1e-6:
            return
        m = metrics(_port(w, rets, train))
        key = (m["max_drawdown_pct"] >= mdd, score(m))
        if best_any is None or key > best_any[0]:
            best_any = (key, w, m)
        if m["max_drawdown_pct"] >= mdd and (best is None or score(m) > best[0]):
            best = (score(m), w, m)

    if free_total <= 1e-9:
        consider(dict(fixed))
    else:
        for _ in range(3000):
            k = rnd.randint(kmin, kmax)
            pick = rnd.sample(free, k)
            raw = {t: rnd.gammavariate(1.0, 1.0) for t in pick}
            consider(_project(raw, fixed, cap, sectors, scap, free_total))
        for i in range(len(free)):  # equal weight among single names and pairs as plain starting points
            consider(_project({free[i]: 1.0}, fixed, cap, sectors, scap, free_total))
        # local search: move 1%p at a time between held names while it improves and stays within limits
        cur = best or best_any
        if cur:
            w = dict(cur[1])
            for _ in range(400):
                held = [t for t in w if t not in fixed]
                improved = False
                for a in held:
                    for b in free:
                        if a == b or (b not in w and len(held) >= kmax):
                            continue
                        step = min(0.01, w[a])
                        trial = dict(w); trial[a] -= step; trial[b] = trial.get(b, 0) + step
                        trial = {t: v for t, v in trial.items() if v > 1e-6}
                        if not _ok(trial, cap, sectors, scap, fixed):
                            continue
                        m = metrics(_port(trial, rets, train))
                        if m["max_drawdown_pct"] >= mdd and score(m) > score(metrics(_port(w, rets, train))) + 1e-9:
                            w, improved = trial, True
                            consider(w)
                            break
                    if improved:
                        break
                if not improved:
                    break
    # tidy up: names under min_weight_pct are noise and below a sensible order size; drop them and re-weight the
    # rest, kept only if every limit still holds
    min_w = float(req.get("min_weight_pct", 5)) / 100
    cur = best or best_any
    if cur and free_total > 1e-9:
        small = [t for t, v in cur[1].items() if t not in fixed and v < min_w - 1e-9]
        if small:
            kept = {t: v for t, v in cur[1].items() if t not in fixed and t not in small}
            if kept and len(kept) * cap >= free_total - 1e-9:
                w2 = _project(kept, fixed, cap, sectors, scap, free_total)
                w2 = {t: v for t, v in w2.items() if v > 1e-6}
                if _ok(w2, cap, sectors, scap, fixed) and abs(sum(w2.values()) - 1) <= 1e-6:
                    m2 = metrics(_port(w2, rets, train))
                    if best is None or m2["max_drawdown_pct"] >= mdd:
                        if best is not None:
                            best = (score(m2), w2, m2)
                        else:
                            best_any = ((m2["max_drawdown_pct"] >= mdd, score(m2)), w2, m2)
    if best is None and best_any is None:
        return {"decision": "infeasible", "message": "이 기준을 다 지키는 구성이 없어. 한 종목·업종 최대 비중을 늘리거나 빼는 종목을 줄여 줘."}
    feasible = best is not None
    _, w, mt = best if feasible else best_any
    mv = metrics(_port(w, rets, valid))
    weights = sorted(({"token": t, "pct": round(v * 100, 1), "sector": info[t].get("sector") or "S&P 500 전체",
                       "beta": info[t].get("beta"), "fixed": t in fixed} for t, v in w.items()), key=lambda x: -x["pct"])
    beta = round(sum(v * (info[t].get("beta") or 1.0) for t, v in w.items()), 2)
    criteria = {k: req[k] for k in ("max_drawdown_pct", "objective", "max_weight_pct", "max_sector_pct", "max_names",
                                    "min_names", "min_weight_pct") if k in req}
    criteria.update({k: req[k] for k in ("include", "exclude", "fixed", "sectors") if req.get(k)})
    criteria["risk_level"] = risk
    res = {"decision": "built" if feasible else "built_over_limit", "mode": "paper",
           "objective_ko": OBJECTIVES[obj], "weights": weights, "beta": beta,
           "train": {"from": months[train[0] + 1], "to": months[train[-1] + 1], "portfolio": mt,
                     "sp500": metrics([spy_r[i] for i in train])},
           "validation": {"from": months[valid[0] + 1], "to": months[valid[-1] + 1], "portfolio": mv,
                          "sp500": metrics([spy_r[i] for i in valid])},
           "criteria": criteria, "defaults_used": defaults_used, "left_out": out,
           "optional_questions": _next_optional(req, defaults_used),
           "kept_names": kept_names,
           "data": {"source": meta.get("source", "data/prices/monthly.csv"), "fetched_at": meta.get("fetched_at"),
                    "dividends_included": meta.get("dividends_included")},
           "limits": ("비중은 학습 기간 성과로 골랐고, 검증 기간은 고를 때 안 본 기간이야. 과거가 미래를 보장하지 않아. "
                      "후보가 지금 남아 있는 대형주라서 과거 성과가 좋게 나오는 쪽으로 치우쳐(생존 편향). "
                      "매달 비중 맞추기, 거래 비용·세금 0, 무위험 수익률 0 가정. 네 기준으로 계산한 결과일 뿐 투자 권유가 아님.")}
    if not feasible:
        res["over_limit"] = f"최대 하락 {mdd}% 안쪽인 구성이 없어서 가장 가까운 걸 보여 줘 (학습 기간 {mt['max_drawdown_pct']}%)."
    if base:
        before = {x["token"]: x["pct"] for x in base["weights"]}
        res["changed_from_last"] = {
            "weights": [{"token": t, "before": before.get(t, 0), "after": next((x["pct"] for x in weights if x["token"] == t), 0)}
                        for t in sorted(set(before) | {x["token"] for x in weights})
                        if before.get(t, 0) != next((x["pct"] for x in weights if x["token"] == t), 0)],
            "validation_before": base["validation"]["portfolio"], "train_before": base["train"]["portfolio"]}
    ns["last"] = {"weights": weights, "criteria": criteria, "train": res["train"], "validation": res["validation"],
                  "built": today}
    ns["history"].append({"date": today, "event": "built", "tokens": [x["token"] for x in weights]})
    return res


def _next_optional(req, defaults_used) -> list:
    """At most one more question, the first the user hasn't answered yet."""
    said_default = {d["field"] for d in defaults_used}
    for q in OPTIONAL:
        if q["field"] == "include / exclude" and not (req.get("include") or req.get("exclude")):
            return [q]
        if q["field"] == "max_names / max_weight_pct" and {"max_names", "max_weight_pct"} <= said_default:
            return [q]
        if q["field"] == "fixed" and not req.get("fixed"):
            return [q]
    return []


def last_weights(state) -> dict | None:
    last = _ns(state)["last"]
    return {x["token"]: x["pct"] for x in last["weights"]} if last else None


def render_portfolio(r: dict) -> str | None:
    d = r.get("decision")
    if d == "need_info":
        lines = [r["message"]]
        for q in r["questions"]:
            lines.append(f"- {q['ask']} ({' / '.join(q['choices'])})")
        return "\n".join(lines)
    if d in ("no_prices", "infeasible", "invalid", "nothing_to_adjust"):
        return r["message"]
    if d not in ("built", "built_over_limit"):
        return None
    tr, va = r["train"], r["validation"]
    w = ", ".join(f"{x['token']} {x['pct']:g}%" + (" (고정)" if x["fixed"] else "") for x in r["weights"])
    def line(name, p):
        return (f"{name}: 연 {p['cagr_pct']:+.1f}%, 변동성 {p['vol_pct']:.1f}%, 최대 하락 {p['max_drawdown_pct']:.1f}%"
                + (f", 샤프 {p['sharpe']}" if p.get("sharpe") is not None else ""))
    out = [f"{r['objective_ko']} 기준으로 짠 포트폴리오야 (베타 {r['beta']}): {w}.",
           f"학습 {tr['from']}~{tr['to']}", "- " + line("내 포트폴리오", tr["portfolio"]), "- " + line("S&P 500", tr["sp500"]),
           f"검증 {va['from']}~{va['to']} (고를 때 안 본 기간)", "- " + line("내 포트폴리오", va["portfolio"]),
           "- " + line("S&P 500", va["sp500"])]
    if r.get("over_limit"):
        out.append(r["over_limit"])
    if r.get("kept_names"):
        out.append("다른 종목은 그대로 두고 비중만 다시 맞췄어. 종목도 새로 고르려면 말해 줘.")
    if r.get("changed_from_last", {}).get("weights"):
        out.append("바뀐 비중: " + ", ".join(f"{c['token']} {c['before']:g}→{c['after']:g}%" for c in r["changed_from_last"]["weights"]))
    if r.get("defaults_used"):
        out.append("정해 주지 않아서 기본값을 썼어: " + ", ".join(
            f"{LABELS.get(x['field'], x['field'])} {OBJECTIVES.get(x['value'], x['value'])}" for x in r["defaults_used"]))
    if r.get("left_out"):
        out.append("뺀 종목: " + ", ".join(f"{x['token']}({x['reason']})" for x in r["left_out"][:8]))
    out.append(r["limits"])
    if r.get("optional_questions"):
        out.append("더 맞추고 싶으면: " + r["optional_questions"][0]["ask"])
    out.append("이대로 저장하면 다음 매수부터 이 비중대로 나눠 (승인 후 모의 매수만).")
    return "\n".join(out)
