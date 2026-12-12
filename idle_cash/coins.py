"""Idle coins (SOL, ETH): earn on them without selling them. Pure logic, no LLM, no network.

Same shape as the stablecoin engine:
  propose  a coin sat idle and an option clears the user's monthly bar after costs
  reject   the best-looking option fails the user's limits: say once why it was skipped
  stale    every option for that coin is too old to act on: say once
  silent   nothing new (pending question, declined and not clearly better, already placed)
User answers: approve -> paper_executed, decline -> hold, cancel -> paper_cancelled.

Costs counted: entry, exit and network fees. Exit uses the instant-swap cost when the normal
way out (unstaking) takes longer than the user's need_cash_within_days.
Reward-token APY is never counted. Volatile LP (half the coin becomes USDC) is off unless the
user allows exposure change; the impermanent-loss check lives in il.py.
"""
from __future__ import annotations
from datetime import date
from . import il


def _days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _ns(state):
    c = state.data.setdefault("coins", {})
    for k, v in (("pending", None), ("declined", {}), ("positions", {}), ("noted", {}), ("history", [])):
        c.setdefault(k, v)
    return c


def option_apy(opt, by_id):
    """APY the option earns on the coin. A correlated LP also earns the staking yield on the half held as LST."""
    apy = opt.get("apy")
    if apy is None:
        return None
    half = opt.get("half_earns")
    if half and by_id.get(half, {}).get("apy") is not None:
        apy = apy + 0.5 * by_id[half]["apy"]
    return round(apy, 3)


def evaluate(opt, amount, price, snap, prefs, today, by_id=None):
    """Money math and limit checks for one option. Returns a dict with ok/reasons and the numbers."""
    by_id = by_id or {o["id"]: o for o in snap["options"]}
    hold = prefs.get("expected_hold_days", 30)
    need = prefs.get("need_cash_within_days", 3)
    value = amount * price
    apy = option_apy(opt, by_id)
    reasons = []
    il_info = None
    if opt["kind"] == "lp_volatile" and apy is not None:
        # Fees swing a lot day to day: use the lowest rate we have a source for.
        seen = [apy] + [h["apy"] for h in opt.get("apy_history", []) if h.get("apy") is not None]
        apy = min(seen)
        move = prefs.get("max_expected_move_pct", 20)
        be = il.break_even(apy, hold)
        up = il.scenario(value, apy, hold, move)
        il_info = {"apy_used": apy, "apy_seen": seen, **be, "expected_move_pct": move,
                   "lp_minus_coin_usd_if_up": up["lp_minus_coin_usd"],
                   "explain": il.explain(opt["coin"], apy, hold, move),
                   "table": il.table(value, apy, hold)}
        if prefs.get("allow_exposure_change", False):
            if prefs.get("risk_level", 3) < 4:
                reasons.append(f"변동성 풀은 위험 성향 4 이상에서만 (지금 {prefs.get('risk_level', 3)})")
            if be["vs_coin_up_pct"] < move:
                reasons.append(f"{opt['coin']} 가격이 {be['vs_coin_up_pct']}% 넘게 오르면 그냥 들고 있는 것보다 손해, "
                               f"설정한 예상 변동폭 {move}%보다 좁음 (+{move}%일 때 ${-up['lp_minus_coin_usd']:,.0f} 덜 벌어)")
    age = None
    try:
        age = _days(opt["apy_as_of"][:10], today)
    except (KeyError, TypeError, ValueError):
        pass
    if age is None or age > prefs.get("max_data_age_days", 3):
        reasons.append(f"데이터가 오래됨 ({opt.get('apy_as_of', '날짜 없음')} 기준)")
    if apy is None:
        reasons.append("수익률 확인 안 됨")
    tvl = opt.get("tvl_usd")
    if tvl is None:
        reasons.append(f"풀 규모 확인 안 됨 (기준 ${prefs.get('min_tvl_usd', 0)/1e6:,.0f}M 이상)")
    elif tvl < prefs.get("min_tvl_usd", 0):
        reasons.append(f"풀 규모 ${tvl/1e6:,.1f}M, 기준 ${prefs['min_tvl_usd']/1e6:,.0f}M 미만")
    if opt.get("exposure_kept", 1.0) < 1.0 and not prefs.get("allow_exposure_change", False):
        reasons.append(f"{opt['coin']} 절반이 USDC로 바뀜 (코인을 다른 자산으로 바꾸는 건 허용 안 함)")
    slow = opt.get("exit_wait_days", 0) > need
    exit_pct = opt.get("exit_instant_cost_pct", 0.0) if slow else opt.get("exit_wait_cost_pct", 0.0)
    fees = opt.get("txs", 2) * snap.get("tx_cost_usd", {}).get(opt["chain"], 0.0)
    cost = value * (opt.get("entry_cost_pct", 0.0) + exit_pct) / 100 + fees
    gross = value * (apy or 0) / 100 * hold / 365
    net = gross - cost
    return {
        "option": opt["id"], "name": opt["name"], "coin": opt["coin"], "kind": opt["kind"],
        "apy": apy, "apy_status": opt.get("apy_status"), "apy_as_of": opt.get("apy_as_of"),
        "amount": round(amount, 6), "value_usd": round(value, 2), "hold_days": hold,
        "gross_usd": round(gross, 2), "cost_usd": round(cost, 2),
        "exit": f"바로 스왑 ({exit_pct}%)" if slow else (f"언스테이킹 {opt['exit_wait_days']}일" if opt.get("exit_wait_days") else "바로 출금"),
        "net_usd": round(net, 2), "net_usd_per_month": round(net * 30 / hold, 2),
        "net_apy_pct": round(net / value * 365 / hold * 100, 2) if value else 0.0,
        "assumed": opt.get("assumed", []) + (opt.get("assumed_if_instant_exit", []) if slow else []),
        "exposure_kept": opt.get("exposure_kept", 1.0), "risks": opt.get("risks", []),
        "il": il_info,
        "ok": not reasons, "reasons": reasons, "stale": any("오래됨" in r for r in reasons),
    }


def idle_coins(wallet, prefs, today):
    out = []
    keep = prefs.get("keep_liquid", {})
    for b in wallet["balances"]:
        if b["asset"] not in prefs.get("assets", []) or b.get("location", "wallet") != "wallet":
            continue
        idle = _days(b.get("idle_since", today), today)
        free = b["amount"] - keep.get(b["asset"], 0.0)
        if idle >= prefs.get("idle_days_trigger", 5) and free > 0:
            out.append({"coin": b["asset"], "chain": b.get("chain"), "amount": free, "idle_days": idle,
                        "kept": keep.get(b["asset"], 0.0)})
    return out


def rank(coin, amount, snap, prefs, today):
    price = snap["prices_usd"][coin]["price"]
    by_id = {o["id"]: o for o in snap["options"]}
    rows = [evaluate(o, amount, price, snap, prefs, today, by_id) for o in snap["options"] if o["coin"] == coin]
    rows.sort(key=lambda r: r["net_usd_per_month"], reverse=True)
    return [r for r in rows if r["ok"]], [r for r in rows if not r["ok"]]


def coin_check(state, wallet, snap, profile, today):
    c = _ns(state)
    prefs = profile["coin_preferences"]
    bar = prefs.get("min_net_gain_usd_per_month", 3.0)
    # The user moved the coin themselves: drop the pending question quietly.
    p = c["pending"]
    if p:
        left = sum(b["amount"] for b in wallet["balances"] if b["asset"] == p["coin"] and b.get("location", "wallet") == "wallet")
        if left - prefs.get("keep_liquid", {}).get(p["coin"], 0.0) + 1e-9 < p["amount"]:
            c["history"].append({"date": today, "event": "pending_resolved_by_user", "key": p["key"]})
            c["pending"] = None
        else:
            return {"decision": "silent", "why": "답을 기다리는 제안이 있음", "pending": p["key"]}
    candidates, notes = [], []
    for idle in idle_coins(wallet, prefs, today):
        coin = idle["coin"]
        if coin in c["positions"]:
            continue
        ok, bad = rank(coin, idle["amount"], snap, prefs, today)
        if not ok and bad and all(r["stale"] for r in bad):
            if c["noted"].get(f"stale:{coin}") != snap.get("as_of"):
                c["noted"][f"stale:{coin}"] = snap.get("as_of")
                notes.append({"decision": "stale", "coin": coin, "why": "선택지 데이터가 모두 오래돼서 판단 보류"})
            continue
        best = ok[0] if ok else None
        if best and best["net_usd_per_month"] >= bar:
            key = f"coin:{coin}->{best['option']}"
            d = c["declined"].get(key)
            if d and best["net_usd_per_month"] < d["gain"] + prefs.get("reask_extra_usd", 1.0):
                continue
            candidates.append({"idle": idle, "best": best, "others": ok[1:3], "rejected": bad, "key": key})
        else:
            # Say once why a better-looking option was skipped.
            loud = [r for r in bad if not r["stale"] and r["apy"] and (not best or r["apy"] > best["apy"])
                    and c["noted"].get(f"reject:{r['option']}") is None]
            for r in loud:
                c["noted"][f"reject:{r['option']}"] = today
            if loud:
                notes.append({"decision": "reject", "coin": coin, "rejected": loud,
                              "best_ok": best, "bar_usd_per_month": bar})
    if candidates:
        candidates.sort(key=lambda x: x["best"]["net_usd_per_month"], reverse=True)
        top = candidates[0]
        b = top["best"]
        c["pending"] = {"key": top["key"], "coin": b["coin"], "option": b["option"], "name": b["name"], "amount": b["amount"],
                        "gain": b["net_usd_per_month"], "date": today}
        return {"decision": "propose", "mode": "paper", "coin": b["coin"], "amount": b["amount"],
                "kept_in_wallet": top["idle"]["kept"], "idle_days": top["idle"]["idle_days"],
                "pick": b, "others": top["others"],
                "rejected": [{"option": r["option"], "name": r["name"], "kind": r["kind"], "apy": r["apy"], "reasons": r["reasons"]}
                             for r in top["rejected"]],
                "also_idle": [{"coin": x["best"]["coin"], "option": x["best"]["option"],
                               "net_usd_per_month": x["best"]["net_usd_per_month"]} for x in candidates[1:]],
                "notes": notes, "key": top["key"]}
    if notes:
        n = notes[0]
        return {**n, "more": notes[1:]}
    return {"decision": "silent", "why": "새로 말할 것 없음"}


def coin_answer(state, choice, today):
    c = _ns(state)
    if choice == "cancel":
        if c["pending"]:
            p = c["pending"]
            c["pending"] = None
            c["declined"][p["key"]] = {"gain": p["gain"], "date": today}
            return {"decision": "hold", "declined": p["key"]}
        if not c["positions"]:
            return {"decision": "nothing_to_cancel"}
        coin, pos = sorted(c["positions"].items(), key=lambda kv: kv[1]["since"])[-1]
        del c["positions"][coin]
        c["history"].append({"date": today, "event": "paper_cancelled", "option": pos["option"]})
        return {"decision": "paper_cancelled", "mode": "paper", "undone": pos["option"], "undone_name": pos.get("name", pos["option"]), "coin": coin,
                "amount": pos["amount"], "note": "paper mode: no real transaction"}
    p = c["pending"]
    if not p:
        return {"decision": "nothing_pending"}
    c["pending"] = None
    if choice == "approve":
        c["positions"][p["coin"]] = {"option": p["option"], "name": p.get("name", p["option"]), "amount": p["amount"], "since": today}
        c["history"].append({"date": today, "event": "paper_executed", "option": p["option"]})
        return {"decision": "paper_executed", "mode": "paper", "coin": p["coin"], "to": p["option"], "to_name": p.get("name", p["option"]),
                "amount": p["amount"], "note": "paper mode: no real transaction"}
    c["declined"][p["key"]] = {"gain": p["gain"], "date": today}
    return {"decision": "hold", "declined": p["key"]}
