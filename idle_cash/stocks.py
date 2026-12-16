"""Invest or keep parking: when idle stablecoins should go into tokenized stocks instead of a yield pool.
Pure logic, no LLM, no network. Paper mode only: nothing is bought.

The decision order matters, and macro data comes last on purpose:
  1. Can this money stay invested long enough?  money_horizon_days < min_hold_days  -> park
  2. How far is the user from their own target stock share?  gap = target% x (cash + stocks) - stocks
     Only cash above the reserve counts. A gap below min_ticket_usd -> park.
  3. Macro only sets the SPEED, never the direction. Each warning flag that is on slows the buy:
     0-1 flags: the whole gap, 2-3 flags: half, 4-5 flags: a third. The rest stays parked and is looked at again.
     Why only speed: macro indicators mostly fail to predict stock returns out of sample
     (Goyal & Welch 2008, RFS 21(4); updated 2024, RFS 37(11)).
  4. Pick candidates by the user's style (momentum, value, technical) from tokenized stocks the user can buy.
     Risk level 1-2: index ETF only (SPYx). Risk 3: half SPYx, half picks. Risk 4-5: picks only.

Decisions: propose / park / stale / silent.
User answers: approve -> paper_executed, decline -> hold, cancel -> paper_cancelled.
Candidates are screening results by the user's own rules, not investment advice.
"""
from __future__ import annotations
from datetime import date
from statistics import median

FLAG_TEXT = {
    "trend": "S&P 500(SPY)이 200일 평균선 아래",
    "vix": "변동성 지수(VIX)가 기준보다 높음",
    "credit": "하이일드 채권 가산금리가 기준보다 넓음",
    "curve": "장단기 금리(10년-2년)가 역전",
    "liquidity": "연준 자산이 4주 새 기준보다 많이 줄어듦",
}
STYLE_KO = {"momentum": "모멘텀·상대강도", "value": "가치(상대 저평가)", "technical": "기술적(추세·눌림목)"}


def _days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _ns(state):
    s = state.data.setdefault("stocks", {})
    for k, v in (("pending", None), ("declined", {}), ("positions", []), ("noted", {}), ("history", [])):
        s.setdefault(k, v)
    return s


# ---------- 1. macro: speed only ----------
def macro_flags(snap: dict, th: dict) -> dict:
    m = snap["macro"]
    spy = m["spy"]
    bs = [v for _, v in m["fed_balance_sheet_musd"]["series"]]
    bs_change = round((bs[-1] / bs[0] - 1) * 100, 2) if len(bs) >= 2 else None
    vals = {
        "trend": {"on": spy["price"] < spy["sma200"], "value": f"SPY {spy['price']} vs 200일선 {spy['sma200']}",
                  "as_of": spy["as_of"]},
        "vix": {"on": m["vix"]["value"] > th["vix_above"], "value": f"VIX {m['vix']['value']} (기준 {th['vix_above']})",
                "as_of": m["vix"]["as_of"]},
        "credit": {"on": m["hy_oas_pct"]["value"] > th["hy_oas_above_pct"],
                   "value": f"HY 가산금리 {m['hy_oas_pct']['value']}% (기준 {th['hy_oas_above_pct']}%)",
                   "as_of": m["hy_oas_pct"]["as_of"]},
        "curve": {"on": m["t10y2y_pct"]["value"] < th["curve_below_pct"],
                  "value": f"10년-2년 {m['t10y2y_pct']['value']}%p (기준 {th['curve_below_pct']}%p 미만이면 경고)",
                  "as_of": m["t10y2y_pct"]["as_of"]},
        "liquidity": {"on": bs_change is not None and bs_change < th["fed_bs_4w_change_below_pct"],
                      "value": f"연준 자산 4주 변화 {bs_change}% (기준 {th['fed_bs_4w_change_below_pct']}%)",
                      "as_of": m["fed_balance_sheet_musd"]["series"][-1][0]},
    }
    on = [k for k, v in vals.items() if v["on"]]
    n = len(on)
    speed = 1.0 if n <= 1 else (0.5 if n <= 3 else round(1 / 3, 4))
    return {"flags": vals, "on": on, "count": n, "speed": speed,
            "speed_text": "차이 전부" if speed == 1 else ("차이의 절반" if speed == 0.5 else "차이의 3분의 1"),
            "cash_yield_context": f"3개월 미국 국채 {m['tbill_3m_pct']['value']}% ({m['tbill_3m_pct']['as_of']})"}


# ---------- 2. screening by style ----------
def _universe(snap, today, max_age, allowed=None):
    """Stocks the agent may pick from. allowed is the user's own buy list (tokens like NVDAx); None means all."""
    ok, out = [], []
    for s in snap["stocks"]:
        age = _days(s["as_of"], today)
        if allowed is not None and s["token"] not in allowed:
            continue  # not on the user's buy list: never considered
        if not s.get("xstock_listed"):
            out.append({"ticker": s["ticker"], "reason": "토큰화 주식(xStocks) 목록에 없어서 살 수 없음"})
        elif age > max_age:
            out.append({"ticker": s["ticker"], "reason": f"가격 자료가 {age}일 지남 ({s['as_of']}), 기준 {max_age}일"})
        else:
            ok.append({**s, "age_days": age})
    return ok, out


def sector_momentum(snap) -> list[dict]:
    """12-1 momentum: last 12 months without the last month (Jegadeesh & Titman 1993; industry: Moskowitz & Grinblatt 1999)."""
    rows = []
    for r in snap["sectors"]["rows"]:
        m = ((1 + r["perf_year"] / 100) / (1 + r["perf_month"] / 100) - 1) * 100
        rows.append({"sector": r["sector"], "mom_12_1_pct": round(m, 2), "perf_year": r["perf_year"],
                     "perf_month": r["perf_month"]})
    return sorted(rows, key=lambda x: x["mom_12_1_pct"], reverse=True)


def _momentum(uni, snap, n):
    spy1y = snap["macro"]["spy"]["total_return_1y_pct"]
    top = [r["sector"] for r in sector_momentum(snap)[:3]]
    picks, skip = [], []
    for s in uni:
        rs = round(s["change_52w_pct"] - spy1y, 2)
        if s["price"] <= s["sma200"]:
            skip.append({"ticker": s["ticker"], "reason": "가격이 200일 평균선 아래라 추세가 꺾임"})
            continue
        if rs <= 0:
            skip.append({"ticker": s["ticker"], "reason": f"1년 수익률이 SPY보다 낮음 (상대강도 {rs}%p)"})
            continue
        picks.append({"ticker": s["ticker"], "token": s["token"], "sector": s["sector"], "score": rs,
                      "why": f"1년 {s['change_52w_pct']}%로 SPY({spy1y}%)보다 {rs}%p 강함, 200일선 위"
                             + (", 강한 섹터" if s["sector"] in top else "")})
    picks.sort(key=lambda x: (x["sector"] in top, x["score"]), reverse=True)
    return picks[:n], skip, {"top_sectors": top}


def _value(uni, snap, n):
    by_sec = {}
    for s in uni:
        by_sec.setdefault(s["sector"], []).append(s["forward_pe"])
    all_med = median(s["forward_pe"] for s in uni)
    picks, skip = [], []
    for s in uni:
        peers = by_sec[s["sector"]]
        med = median(peers) if len(peers) >= 3 else all_med
        rel = round(s["forward_pe"] / med, 2)
        if s["pe"] <= 0 or s["forward_pe"] <= 0:
            skip.append({"ticker": s["ticker"], "reason": "이익이 마이너스라 PER로 비교 못 함"})
            continue
        if rel >= 1:
            skip.append({"ticker": s["ticker"], "reason": f"예상 PER {s['forward_pe']}가 비교 기준 {med}보다 높음"})
            continue
        warn = "가격이 200일선 아래라 싼 데는 이유가 있을 수 있음(가치 함정 주의)" if s["price"] < s["sma200"] else None
        picks.append({"ticker": s["ticker"], "token": s["token"], "sector": s["sector"], "score": -rel,
                      "why": f"예상 PER {s['forward_pe']}로 비교 기준 {round(med, 2)}의 {rel}배"
                             + (f", PEG {s['peg']}" if s.get("peg") else ""), "caution": warn})
    # Cheap and still in an uptrend first; trend-broken cheap names go last.
    picks.sort(key=lambda x: (x["caution"] is None, x["score"]), reverse=True)
    return picks[:n], skip, {"peer_rule": "같은 섹터 3종목 이상이면 섹터 중앙값, 아니면 전체 중앙값",
                             "universe_median_forward_pe": round(all_med, 2)}


def _technical(uni, snap, n, band=(40, 60), hot=70):
    picks, skip = [], []
    for s in uni:
        up = s["price"] > s["sma200"] and s["sma50"] > s["sma200"]
        if not up:
            skip.append({"ticker": s["ticker"], "reason": "상승 추세 아님(가격 또는 50일선이 200일선 아래)"})
            continue
        if s["rsi14"] >= hot:
            skip.append({"ticker": s["ticker"], "reason": f"RSI {s['rsi14']}로 과열, 눌릴 때까지 기다림"})
            continue
        if not band[0] <= s["rsi14"] <= band[1]:
            skip.append({"ticker": s["ticker"], "reason": f"RSI {s['rsi14']}가 눌림 구간 {band[0]}~{band[1]} 밖"})
            continue
        gap200 = round((s["price"] / s["sma200"] - 1) * 100, 2)
        picks.append({"ticker": s["ticker"], "token": s["token"], "sector": s["sector"], "score": -abs(s["rsi14"] - 50),
                      "why": f"200일선 위 {gap200}%, 50일선>200일선, RSI {s['rsi14']}(상승 추세 속 눌림)"})
    picks.sort(key=lambda x: x["score"], reverse=True)
    return picks[:n], skip, {"rule": f"가격>200일선, 50일선>200일선, RSI {band[0]}~{band[1]}; {hot} 이상은 대기"}


STYLES = {"momentum": _momentum, "value": _value, "technical": _technical}


def buy_list(snap: dict, allowed) -> dict:
    """The user's buy list against the data: which tokens can be screened, which have no data, whether SPYx is in."""
    if allowed is None:
        return {"set": False, "spy_ok": True}
    known = {s["token"] for s in snap["stocks"]}
    allowed = list(dict.fromkeys(allowed))
    return {"set": True, "tokens": allowed, "spy_ok": "SPYx" in allowed,
            "no_data": [t for t in allowed if t != "SPYx" and t not in known]}


def screen(snap: dict, style: str, today: str, max_age: int = 10, n: int = 3, risk_level: int = 3,
           allowed=None) -> dict:
    uni, out = _universe(snap, today, max_age, allowed)
    bl = buy_list(snap, allowed)
    core = "SPYx" if bl["spy_ok"] else None
    spy = snap["macro"]["spy"]
    spy_age = _days(spy["as_of"], today)
    if risk_level <= 2:
        return {"style": "index", "picks": [], "core": core, "excluded": out, "skipped": [], "buy_list": bl,
                "note": "위험 단계 1~2: 개별 종목 없이 S&P 500 ETF(SPYx)만", "spy_age_days": spy_age}
    picks, skip, meta = STYLES[style](uni, snap, n)
    return {"style": style, "style_ko": STYLE_KO[style], "picks": picks, "core": core if risk_level == 3 else None,
            "excluded": out, "skipped": skip, "meta": meta, "universe_size": len(uni), "buy_list": bl,
            "spy_age_days": spy_age}


# ---------- 3. the decision ----------
def _cash(wallet, prefs):
    return round(sum(b["amount"] for b in wallet["balances"] if b["asset"] in prefs["assets_allowed"]), 2)


def portfolio_split(weights: dict, snap: dict, allowed=None) -> dict:
    """The user's saved portfolio weights, minus tokens that can't be bought now, scaled back to 100%."""
    info = {s["token"]: s for s in snap["stocks"]}
    info.setdefault("SPYx", {"token": "SPYx", "xstock_listed": True})
    keep, dropped = {}, []
    for t, pct in weights.items():
        s = info.get(t)
        if not s:
            dropped.append({"token": t, "reason": "종목 자료에 없음"})
        elif not s.get("xstock_listed", True):
            dropped.append({"token": t, "reason": "xStocks 목록에 없음"})
        elif allowed is not None and t not in allowed:
            dropped.append({"token": t, "reason": "매수 가능 목록에서 빠짐"})
        else:
            keep[t] = pct
    tot = sum(keep.values())
    scaled = {t: round(p * 100 / tot, 1) for t, p in keep.items()} if tot else {}
    out = {"style": "portfolio", "style_ko": "내 포트폴리오 비중", "weights": scaled, "dropped": dropped, "picks": [],
           "buy_list": buy_list(snap, allowed)}
    if dropped and scaled:
        out["note"] = "살 수 없는 종목을 빼고 남은 비중을 100%로 다시 맞춤"
    return out


def invest_check(state, wallet: dict, snap: dict, profile: dict, today: str) -> dict:
    s = _ns(state)
    prefs, ip = profile["preferences"], profile["invest_preferences"]
    if not ip.get("enabled", True):
        return {"decision": "silent", "why": "투자 판단 꺼짐"}
    if s["pending"]:
        return {"decision": "silent", "why": "답을 기다리는 투자 제안이 있음"}
    if s["positions"] and _days(s["positions"][-1]["since"], today) < ip["days_between_buys"]:
        nxt = s["positions"][-1]["since"]
        return {"decision": "silent", "why": f"나눠 사는 중: 마지막 모의 매수 {nxt}, {ip['days_between_buys']}일 뒤 다시 봄"}
    max_age = ip.get("max_data_age_days", 10)
    if _days(snap["macro"]["spy"]["as_of"], today) > max_age:
        key = f"stale:{snap['macro']['spy']['as_of']}"
        if s["noted"].get(key):
            return {"decision": "silent", "why": "오래된 자료, 이미 말함"}
        s["noted"][key] = today
        return {"decision": "stale", "oldest": snap["macro"]["spy"]["as_of"], "max_age_days": max_age}

    reserve = prefs.get("keep_liquid_usd", 0)
    held = round(sum(p["amount_usd"] for p in s["positions"]), 2)
    cash = round(_cash(wallet, prefs) - held, 2)  # paper buys came out of this cash
    usable = max(0.0, cash - reserve)
    horizon, min_hold = ip["money_horizon_days"], ip["min_hold_days"]
    base = {"cash_usd": cash, "reserve_usd": reserve, "stocks_usd": held, "target_stock_pct": ip["target_stock_pct"],
            "money_horizon_days": horizon, "min_hold_days": min_hold}

    def park(reason, **extra):
        key = f"park:{reason}"
        if s["noted"].get(key):
            return {"decision": "silent", "why": "계속 이자 받기, 이유는 이미 말함", **base}
        s["noted"][key] = today
        return {"decision": "park", "reason": reason, **base, **extra}

    if horizon < min_hold:
        return park(f"이 돈을 {horizon}일 안에 쓸 수 있어서 주식에 둘 기간({min_hold}일 이상)이 안 됨")
    gap = round(ip["target_stock_pct"] / 100 * (cash + held) - held, 2)
    gap = min(gap, usable)
    if gap < ip["min_ticket_usd"]:
        return park(f"목표 주식 비중 {ip['target_stock_pct']}%에 이미 가까움 (남은 차이 ${max(gap, 0):,.0f})")
    mac = macro_flags(snap, profile["assumptions_invest"]["macro_thresholds"])
    amount = round(gap * mac["speed"], 2)
    cap = ip.get("max_buy_usd")
    capped = bool(cap) and amount > cap
    uncapped = amount
    if capped:
        amount = round(float(cap), 2)  # the user's own limit for one buy
    if amount < ip["min_ticket_usd"]:
        return park(f"시장 신호 {mac['count']}개라 이번에 살 금액이 최소 주문(${ip['min_ticket_usd']})보다 작음", macro=mac)
    risk = prefs.get("risk_level", 3)
    pw = ip.get("portfolio_weights")
    if pw:
        sc = portfolio_split(pw, snap, ip.get("allowed_tokens"))
        if not sc["weights"]:
            return park("저장한 내 포트폴리오 종목이 지금 모두 살 수 없는 상태 (" + ", ".join(
                f"{x['token']} {x['reason']}" for x in sc["dropped"]) + ")", screen=sc, macro=mac)
        plan, left = [], amount
        items = sorted(sc["weights"].items(), key=lambda kv: -kv[1])
        for i, (t, pct) in enumerate(items):
            a = round(left if i == len(items) - 1 else amount * pct / 100, 2)
            left = round(left - a, 2)
            plan.append({"token": t, "amount_usd": a, "why": f"내 포트폴리오 비중 {pct:g}%"})
        spy_ok = True
    else:
        sc = screen(snap, ip["style"], today, max_age, ip.get("max_picks", 3), risk, ip.get("allowed_tokens"))
        spy_ok = sc["buy_list"]["spy_ok"]
        plan = []
    if pw:
        pass
    elif risk <= 2 or not sc["picks"]:
        if not spy_ok:
            why = ("위험 1~2단계는 S&P 500 ETF(SPYx)만 사는데 SPYx가 매수 가능 목록에 없음" if risk <= 2
                   else "매수 가능 목록 안에서 기준에 맞는 종목이 없고 SPYx도 목록에 없음")
            return park(why, screen=sc, macro=mac)
        plan = [{"token": "SPYx", "amount_usd": amount, "why": "S&P 500 전체에 나눠 담기"
                 + (" (목록 안에 기준에 맞는 종목이 없음)" if risk > 2 else "")}]
    else:
        core = round(amount * 0.5, 2) if (risk == 3 and spy_ok) else 0.0
        if core:
            plan.append({"token": "SPYx", "amount_usd": core, "why": "위험 3단계: 절반은 S&P 500 ETF"})
        each = round((amount - core) / len(sc["picks"]), 2)
        plan += [{"token": p["token"], "amount_usd": each, "why": p["why"], "caution": p.get("caution")}
                 for p in sc["picks"]]
    key = f"invest:{'portfolio' if pw else ip['style']}:{'+'.join(x['token'] for x in plan)}"
    d = s["declined"].get(key)
    if d and amount < d["amount"] + ip.get("reask_extra_usd", 100):
        return {"decision": "silent", "why": "거절한 제안과 같고 금액도 크게 안 늘어남", **base}
    s["pending"] = {"key": key, "plan": plan, "amount_usd": amount, "date": today}
    return {"decision": "propose", "mode": "paper", **base, "gap_usd": gap, "amount_usd": amount,
            "left_parked_usd": round(cash - amount, 2), "max_buy_usd": cap if capped else None, "uncapped_usd": uncapped if capped else None, "macro": mac, "screen": sc, "plan": plan, "key": key,
            "disclaimer": "네 기준으로 거른 후보일 뿐 투자 권유가 아님. xStocks는 미국인·미국·영국에서 못 사고, 사는 곳 규정은 직접 확인해야 함."}


def invest_answer(state, choice: str, today: str) -> dict:
    s = _ns(state)
    if choice == "cancel":
        if s["pending"]:
            p, s["pending"] = s["pending"], None
            s["declined"][p["key"]] = {"amount": p["amount_usd"], "date": today}
            return {"decision": "hold", "declined": p["key"]}
        if not s["positions"]:
            return {"decision": "nothing_to_cancel"}
        pos = s["positions"].pop()
        s["history"].append({"date": today, "event": "paper_cancelled", "plan": pos["plan"]})
        return {"decision": "paper_cancelled", "mode": "paper", "undone": pos["plan"], "amount_usd": pos["amount_usd"],
                "note": "paper mode: no real transaction"}
    p = s["pending"]
    if not p:
        return {"decision": "nothing_pending"}
    s["pending"] = None
    if choice == "approve":
        s["positions"].append({"plan": p["plan"], "amount_usd": p["amount_usd"], "since": today})
        s["history"].append({"date": today, "event": "paper_executed", "plan": p["plan"]})
        return {"decision": "paper_executed", "mode": "paper", "plan": p["plan"], "amount_usd": p["amount_usd"],
                "note": "paper mode: no real transaction"}
    s["declined"][p["key"]] = {"amount": p["amount_usd"], "date": today}
    return {"decision": "hold", "declined": p["key"]}


def stock_evidence(ticker: str, snap: dict, today: str, max_age: int = 10) -> dict | None:
    t = (ticker[:-1] if ticker.endswith("x") else ticker).upper()
    if t == "SPY":
        spy = snap["macro"]["spy"]
        return {"id": "SPYx", "as_of": spy["as_of"], "age_days": _days(spy["as_of"], today), "numbers": spy,
                "source": spy["source"], "warnings": []}
    s = next((x for x in snap["stocks"] if x["ticker"] == t), None)
    if not s:
        return None
    age, warn = _days(s["as_of"], today), []
    if age > max_age:
        warn.append(f"가격 자료가 {age}일 지남")
    if not s.get("xstock_listed"):
        warn.append("xStocks 목록에 없음")
    return {"id": s["token"], "as_of": s["as_of"], "age_days": age,
            "numbers": {k: s[k] for k in ("price", "pe", "forward_pe", "peg", "beta", "change_52w_pct", "sma50",
                                          "sma200", "rsi14")},
            "source": s["source"], "list_source": snap["xstocks"]["list_source"], "warnings": warn}
