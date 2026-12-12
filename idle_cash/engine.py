"""Decision engine: propose, revise, reject or stay silent. Pure logic, no LLM, no network."""
from __future__ import annotations
from datetime import date
from .scoring import rank_pools, annualized_cost_pct, pool_assets


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _key(kind, pool_id, from_pool=None):
    return f"{kind}:{from_pool or 'wallet'}->{pool_id}"


def daily_check(state, wallet: dict, pools: list[dict], profile: dict, today: str) -> dict:
    prefs = profile["preferences"]
    out = {"today": today, "decision": "silent", "message": None, "details": {}}

    passed, rejected = rank_pools(pools, 1.0, "USDC", prefs)  # placeholder amount, recomputed below
    new_rejects = [r for r in rejected if r["pool"] not in state["seen_rejected"]]

    pos = state["position"]
    if pos is None:
        idle = [b for b in wallet["balances"] if b["asset"] in prefs["assets_allowed"]
                and b["location"] == "wallet" and b.get("idle_since")
                and _days(b["idle_since"], today) >= prefs["idle_days_trigger"]]
        if not idle:
            out["details"]["reason"] = "no idle stablecoins past the trigger"
            return _with_rejects(state, out, new_rejects)
        b = idle[0]
        amount = b["amount"] - prefs["keep_liquid_usd"]
        passed, rejected = rank_pools(pools, amount, b["asset"], prefs, b.get("chain"))
        if not passed:
            out["details"]["reason"] = "no pool passes the risk limits"
            return _with_rejects(state, out, new_rejects)
        best = passed[0]
        if best["monthly_gain_usd"] < prefs["min_net_gain_usd_per_month"]:
            out["details"]["reason"] = f"best gain ${best['monthly_gain_usd']}/month below threshold"
            return _with_rejects(state, out, new_rejects)
        key = _key("enter", best["pool"])
        if key in state["declined"] or (state["pending"] and state["pending"]["key"] == key):
            out["details"]["reason"] = "same proposal already asked or declined"
            return _with_rejects(state, out, new_rejects)
        prop = {"key": key, "kind": "enter", "asset": b["asset"], "from_chain": b.get("chain"), "amount": amount,
                "to": best, "runner_up": passed[1:3], "rejected": rejected}
        state["pending"] = prop
        for r in new_rejects:  # the proposal already lists what was skipped and why
            state["seen_rejected"].append(r["pool"])
        out.update(decision="propose", details=prop)
        return out

    # Already in a pool: is moving worth it?
    cur = next((p for p in pools if p["pool"] == pos["pool"]), None)
    amount = pos["amount"]
    passed, rejected = rank_pools(pools, amount, pos["asset"], prefs, pos.get("chain"))
    cur_base = cur["apyBase"] if cur else 0.0
    alt = next((p for p in passed if p["pool"] != pos["pool"]), None)
    if alt is None:
        return _with_rejects(state, out, new_rejects, cur_base)
    exit_cost = cur["exit_cost_usd"] if cur else 0  # swap cost is already inside alt["net_apy"]
    alt_net_after_switch = round(alt["net_apy"] - annualized_cost_pct(exit_cost, amount, prefs["expected_hold_days"]), 2)
    gain = alt_net_after_switch - cur_base
    out["details"] = {"current_pool": pos["pool"], "current_apy_base": cur_base,
                      "best_alternative": alt, "alt_net_after_switch": alt_net_after_switch,
                      "improvement_pct": round(gain, 2)}
    if gain < prefs["min_apy_improvement_pct"]:
        out["details"]["reason"] = "moving does not beat the current pool by enough after costs"
        return _with_rejects(state, out, new_rejects, max(cur_base, alt["net_apy"]))
    key = _key("switch", alt["pool"], pos["pool"])
    if key in state["declined"] or (state["pending"] and state["pending"]["key"] == key):
        out["details"]["reason"] = "same switch already asked or declined"
        return _with_rejects(state, out, new_rejects)
    prop = {"key": key, "kind": "switch", "asset": pos["asset"], "amount": amount, "from": pos["pool"],
            "from_apy_base": cur_base, "to": alt, "alt_net_after_switch": alt_net_after_switch,
            "improvement_pct": round(gain, 2)}
    state["pending"] = prop
    out.update(decision="revise", details=prop)
    return out


def _with_rejects(state, out, new_rejects, best_now=None):
    """A newly seen pool that fails the limits is worth one note (refusal), once, when its headline APY
    is eye-catching (15%+) or beats what the user is earning now. Otherwise the user would wonder why
    the agent ignored a higher rate."""
    loud = [r for r in new_rejects if (r["headline_apy"] or 0) >= 15
            or (best_now is not None and (r["headline_apy"] or 0) > best_now)]
    for r in new_rejects:
        state["seen_rejected"].append(r["pool"])
    if loud and out["decision"] == "silent":
        out["decision"] = "reject"
        out["details"]["rejected"] = loud
    return out


def answer(state, choice: str, today: str) -> dict:
    p = state["pending"]
    if not p:
        return {"decision": "nothing_pending"}
    state["pending"] = None
    if choice == "approve":
        held = pool_assets({"symbol": p["to"]["symbol"]})[0]
        state["position"] = {"pool": p["to"]["pool"], "asset": held, "chain": p["to"].get("chain"),
                             "amount": p["amount"], "since": today}
        rec = {"decision": "paper_executed", "mode": "paper", "kind": p["kind"],
               "to": p["to"]["pool"], "amount": p["amount"], "note": "paper mode: no real transaction"}
    else:
        state["declined"].append(p["key"])
        rec = {"decision": "hold", "declined": p["key"]}
    return rec
