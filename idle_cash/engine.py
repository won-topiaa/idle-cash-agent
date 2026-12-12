"""Decision engine. Pure logic, no LLM, no network.

Decisions:
  propose   idle money found and a pool beats the user's bar
  revise    already in a pool and moving is worth it after all costs
  alert     the pool the money is in now fails the user's limits or looks unsafe (depeg, TVL crash, gone)
  reject    a new pool looks better but fails the limits: say once why we skip it
  stale     the data is too old to act on: say once that it can't be checked
  silent    nothing worth saying (also: a pending proposal the user already resolved is dropped quietly)
User answers: approve -> paper_executed, decline -> hold, cancel -> paper_cancelled.
"""
from __future__ import annotations
from datetime import date
from .scoring import rank_pools, annualized_cost_pct, pool_assets, risk_check


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _key(kind, pool_id, from_pool=None):
    return f"{kind}:{from_pool or 'wallet'}->{pool_id}"


def _ensure(state):
    """Fill fields added after older state files were written."""
    for k, v in (("alerts", {}), ("last_tvl", {}), ("stale_noted", None), ("history", [])):
        if k not in state.data:
            state.data[k] = v
    if isinstance(state["declined"], list):  # old format: list of keys
        state["declined"] = {k: {"gain": None, "date": None} for k in state["declined"]}


def _fresh(pools, today, max_age):
    """Split pools into fresh and stale by their own as_of date."""
    fresh, stale = [], []
    for p in pools:
        a = (p.get("as_of") or "")[:10]
        try:
            age = _days(a, today)
        except ValueError:
            age = None
        (stale if age is None or age > max_age else fresh).append(p)
    return fresh, stale


def _declined_still(state, key, gain, prefs):
    """A declined proposal stays quiet unless it got clearly better than when it was declined
    (by reask_extra_pct more, 0.5%p by default)."""
    d = state["declined"].get(key)
    if d is None:
        return False
    if d.get("gain") is None:
        return True
    return gain < d["gain"] + prefs.get("reask_extra_pct", 0.5)


def _resolve_pending(state, wallet, today):
    """If the user already moved the money themselves, drop the pending proposal without pinging."""
    p = state["pending"]
    if not p or p["kind"] != "enter":
        return None
    left = sum(b["amount"] for b in wallet["balances"]
               if b["asset"] == p["asset"] and b.get("chain") == p.get("from_chain") and b["location"] == "wallet")
    if left >= p["amount"]:
        return None
    state["pending"] = None
    state["history"].append({"date": today, "event": "pending_resolved_by_user", "key": p["key"]})
    return {"resolved": p["key"], "reason": f"{p['asset']} balance now {left:,.0f}, below the proposed {p['amount']:,.0f}: "
                                            "the user already moved it, so the proposal was dropped"}


def _kind(reason: str) -> str:
    for k, w in (("tvl", "풀 규모"), ("peg", "페그"), ("missing", "데이터가 오늘"), ("stale", "데이터가 오래")):
        if w in reason:
            return k
    return reason.split(" ")[0]


def _position_alert(state, pos, pools, stale, prefs, today):
    """Is the money we hold in a pool now at risk? Returns alert details or None.
    Each kind of danger (size drop, depeg, missing data, ...) is told once; told again only after the
    pool has looked healthy in between."""
    cur = next((p for p in pools if p["pool"] == pos["pool"]), None)
    old = next((p for p in stale if p["pool"] == pos["pool"]), None)
    reasons = []
    if cur is None and old is not None:
        reasons.append(f"이 풀 데이터가 오래돼서({old.get('as_of')} 기준) 지금 상태를 확인할 수 없어")
    elif cur is None:
        reasons.append("이 풀 데이터가 오늘 안 들어와서 지금 상태를 확인할 수 없어")
    else:
        reasons += risk_check(cur, prefs)
        prev = state["last_tvl"].get(cur["pool"])
        drop = prefs["risk"].get("tvl_drop_alert", 0.5)
        if prev and cur["tvlUsd"] < prev * (1 - drop):
            reasons.append(f"풀 규모가 지난번보다 {1 - cur['tvlUsd'] / prev:.0%} 줄었어 "
                           f"(${prev/1e6:,.1f}M → ${cur['tvlUsd']/1e6:,.1f}M)")
    told = state["alerts"]
    if isinstance(told, list):
        told = state["alerts"] = {}
    if not reasons:
        told.pop(pos["pool"], None)  # healthy again: a later danger is news
        return None
    kinds = {_kind(r) for r in reasons}
    new = kinds - set(told.get(pos["pool"], []))
    told[pos["pool"]] = sorted(kinds | set(told.get(pos["pool"], [])))
    if not new:
        return {"repeat": True, "reasons": reasons}
    return {"pool": pos["pool"], "project": (cur or old or {}).get("project", pos["pool"]), "amount": pos["amount"],
            "asset": pos["asset"], "reasons": reasons, "data_missing": cur is None,
            "suggest": "Consider withdrawing to the wallet. Nothing is moved without your approval."}


def daily_check(state, wallet: dict, pools: list[dict], profile: dict, today: str) -> dict:
    _ensure(state)
    prefs = profile["preferences"]
    out = {"today": today, "decision": "silent", "message": None, "details": {}}

    resolved = _resolve_pending(state, wallet, today)
    if resolved:
        out["details"]["resolved"] = resolved

    pools, stale = _fresh(pools, today, prefs.get("max_data_age_days", 3))
    pos = state["position"]
    if not pools:
        out["details"]["reason"] = (f"all {len(stale)} pool records are older than "
                                    f"{prefs.get('max_data_age_days', 3)} days")
        if state["stale_noted"] is None:
            state["stale_noted"] = today
            oldest = min((p.get("as_of") or "?") for p in stale) if stale else None
            out.update(decision="stale", details={**out["details"], "oldest": oldest, "holding": pos})
        return out
    state["stale_noted"] = None

    # 1. Money already in a pool: safety first.
    if pos:
        alert = _position_alert(state, pos, pools, stale, prefs, today)
        _remember_tvl(state, pools)
        if alert and not alert.get("repeat"):
            _mark_seen(state, pools, prefs)  # the alert is what matters; skip reject notes today
            out.update(decision="alert", details={**out["details"], **alert})
            return out
        if alert:
            out["details"]["reason"] = "same warning already sent: " + "; ".join(alert["reasons"])
            return out
    else:
        _remember_tvl(state, pools)

    passed, rejected = rank_pools(pools, 1.0, "USDC", prefs)
    new_rejects = [r for r in rejected if r["pool"] not in state["seen_rejected"]]

    if pos is None:
        idle = [b for b in wallet["balances"] if b["asset"] in prefs["assets_allowed"]
                and b["location"] == "wallet" and b.get("idle_since")
                and _days(b["idle_since"], today) >= prefs["idle_days_trigger"]]
        if not idle:
            out["details"]["reason"] = "no idle stablecoins past the trigger"
            return _with_rejects(state, out, new_rejects)
        # Look at every idle balance and keep the one with the biggest monthly gain.
        cands = []
        for b in idle:
            amount = b["amount"] - prefs["keep_liquid_usd"]
            if amount <= 0:
                continue
            ps, rj = rank_pools(pools, amount, b["asset"], prefs, b.get("chain"))
            if ps:
                cands.append((ps[0]["monthly_gain_usd"], b, amount, ps, rj))
        if not cands:
            out["details"]["reason"] = "no idle balance above the cash to keep, or no pool passes the limits"
            return _with_rejects(state, out, new_rejects)
        cands.sort(key=lambda c: c[0], reverse=True)
        _, b, amount, passed, rejected = cands[0]
        best = passed[0]
        if best["monthly_gain_usd"] < prefs["min_net_gain_usd_per_month"]:
            out["details"]["reason"] = f"best gain ${best['monthly_gain_usd']}/month below threshold"
            return _with_rejects(state, out, new_rejects)
        key = _key("enter", best["pool"])
        if (state["pending"] and state["pending"]["key"] == key) or _declined_still(state, key, best["net_apy"], prefs):
            out["details"]["reason"] = "same proposal already asked or declined"
            return _with_rejects(state, out, new_rejects)
        others = [{"asset": c[1]["asset"], "chain": c[1].get("chain"), "amount": c[2]} for c in cands[1:]]
        prop = {"key": key, "kind": "enter", "asset": b["asset"], "from_chain": b.get("chain"), "amount": amount,
                "to": best, "runner_up": passed[1:3], "rejected": rejected, "gain": best["net_apy"],
                "other_idle": others}
        state["pending"] = prop
        for r in new_rejects:  # the proposal already lists what was skipped and why
            state["seen_rejected"].append(r["pool"])
        out.update(decision="propose", details={**out["details"], **prop})
        return out

    # 2. Already in a pool and it is safe: is moving worth it?
    cur = next((p for p in pools if p["pool"] == pos["pool"]), None)
    amount = pos["amount"]
    passed, rejected = rank_pools(pools, amount, pos["asset"], prefs, pos.get("chain"))
    cur_base = cur["apyBase"]
    alt = next((p for p in passed if p["pool"] != pos["pool"]), None)
    if alt is None:
        return _with_rejects(state, out, new_rejects, cur_base)
    exit_cost = cur["exit_cost_usd"]  # swap and bridge costs are already inside alt["net_apy"]
    alt_net_after_switch = round(alt["net_apy"] - annualized_cost_pct(exit_cost, amount, prefs["expected_hold_days"]), 2)
    gain = round(alt_net_after_switch - cur_base, 2)
    out["details"].update({"current_pool": pos["pool"], "current_apy_base": cur_base,
                           "best_alternative": alt, "alt_net_after_switch": alt_net_after_switch,
                           "improvement_pct": gain})
    if gain < prefs["min_apy_improvement_pct"]:
        out["details"]["reason"] = "moving does not beat the current pool by enough after costs"
        return _with_rejects(state, out, new_rejects, max(cur_base, alt["net_apy"]))
    key = _key("switch", alt["pool"], pos["pool"])
    if (state["pending"] and state["pending"]["key"] == key) or _declined_still(state, key, gain, prefs):
        out["details"]["reason"] = "same switch already asked or declined, and it has not become clearly better"
        return _with_rejects(state, out, new_rejects)
    again = key in state["declined"]
    prop = {"key": key, "kind": "switch", "asset": pos["asset"], "amount": amount, "from": pos["pool"],
            "from_apy_base": cur_base, "to": alt, "alt_net_after_switch": alt_net_after_switch,
            "improvement_pct": gain, "gain": gain, "asked_again": again,
            "declined_gain": state["declined"][key]["gain"] if again else None}
    state["pending"] = prop
    out.update(decision="revise", details={**out["details"], **prop})
    return out


def _remember_tvl(state, pools):
    for p in pools:
        state["last_tvl"][p["pool"]] = p["tvlUsd"]


def _mark_seen(state, pools, prefs):
    for p in pools:
        if risk_check(p, prefs) and p["pool"] not in state["seen_rejected"]:
            state["seen_rejected"].append(p["pool"])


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
    _ensure(state)
    if choice == "cancel":
        # Undo the last paper move (or drop a pending question). Real moves never happen here.
        if state["pending"]:
            p = state["pending"]
            state["pending"] = None
            state["declined"][p["key"]] = {"gain": p.get("gain"), "date": today}
            return {"decision": "hold", "declined": p["key"], "note": "pending proposal cancelled"}
        pos = state["position"]
        if not pos:
            return {"decision": "nothing_to_cancel"}
        state["position"] = pos.get("previous")
        state["history"].append({"date": today, "event": "paper_cancelled", "pool": pos["pool"]})
        return {"decision": "paper_cancelled", "mode": "paper", "undone": pos["pool"], "amount": pos["amount"],
                "back_to": (pos.get("previous") or {}).get("pool", "wallet"),
                "note": "paper mode: the paper move was undone, no real transaction"}
    p = state["pending"]
    if not p:
        return {"decision": "nothing_pending"}
    state["pending"] = None
    if choice == "approve":
        held = pool_assets({"symbol": p["to"]["symbol"]})[0]
        prev = state["position"]
        if prev:
            prev = {k: v for k, v in prev.items() if k != "previous"}
        state["position"] = {"pool": p["to"]["pool"], "asset": held, "chain": p["to"].get("chain"),
                             "amount": p["amount"], "since": today, "previous": prev}
        state["history"].append({"date": today, "event": "paper_executed", "pool": p["to"]["pool"]})
        rec = {"decision": "paper_executed", "mode": "paper", "kind": p["kind"],
               "to": p["to"]["pool"], "amount": p["amount"], "note": "paper mode: no real transaction"}
    else:
        state["declined"][p["key"]] = {"gain": p.get("gain"), "date": today}
        rec = {"decision": "hold", "declined": p["key"]}
    return rec
