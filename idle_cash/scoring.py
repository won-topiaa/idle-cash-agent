"""Deterministic scoring. The numbers are computed here, never by the LLM."""
from __future__ import annotations


def pool_assets(pool: dict) -> list[str]:
    return [s.strip().upper() for s in pool["symbol"].replace("/", "-").split("-") if s.strip()]


def reward_share(pool: dict) -> float:
    total = (pool.get("apyBase") or 0) + (pool.get("apyReward") or 0)
    return 0.0 if total <= 0 else (pool.get("apyReward") or 0) / total


def risk_check(pool: dict, prefs: dict) -> list[str]:
    """Return the list of reasons a pool fails the user's limits (empty = passes)."""
    r = prefs["risk"]
    reasons = []
    bad = [a for a in pool_assets(pool) if a not in prefs["assets_allowed"]]
    if bad:
        reasons.append(f"허용 안 한 자산 {', '.join(bad)}")
    if pool.get("tvl_checked") is False:
        reasons.append(f"풀 규모 확인 안 됨 (기준 ${r['min_tvl_usd']/1e6:.0f}M 이상)")
    elif pool["tvlUsd"] < r["min_tvl_usd"]:
        reasons.append(f"풀 규모 ${pool['tvlUsd']/1e6:.1f}M (기준 ${r['min_tvl_usd']/1e6:.0f}M 이상)")
    rs = reward_share(pool)
    if rs > r["max_reward_share"]:
        reasons.append(f"수익의 {rs:.0%}가 보상토큰 (기준 {r['max_reward_share']:.0%} 이하)")
    if pool.get("ilRisk") == "yes" and not r["allow_impermanent_loss"]:
        reasons.append("비영구적 손실 위험")
    if pool.get("lockup_days", 0) > r["max_lockup_days"]:
        reasons.append(f"{pool['lockup_days']}일 묶임 (기준 {r['max_lockup_days']}일 이하)")
    if r["require_audit"] and pool.get("audited") is None:
        reasons.append("감사 여부 확인 안 됨")
    elif r["require_audit"] and not pool.get("audited"):
        reasons.append("감사 안 받음")
    if pool.get("kyc_required") and not r["kyc_ok"]:
        reasons.append("KYC·자격요건 필요")
    lo, hi = r["peg_band"]
    if not lo <= pool.get("peg_price", 1.0) <= hi:
        reasons.append(f"페그 {pool['peg_price']} (기준 {lo}~{hi})")
    return reasons


def annualized_cost_pct(cost_usd: float, amount: float, hold_days: int) -> float:
    return cost_usd / amount * 365 / hold_days * 100


def swap_cost_usd(from_asset: str, pool: dict, amount: float, prefs: dict) -> float:
    need = pool_assets(pool)
    return 0.0 if from_asset in need else amount * prefs.get("swap_cost_pct", 0.0) / 100


def bridge_cost_usd(from_chain: str | None, pool: dict, prefs: dict) -> float:
    to = pool.get("chain")
    return 0.0 if not from_chain or not to or from_chain == to else prefs.get("bridge_cost_usd", 0.0)


def net_apy(pool: dict, amount: float, from_asset: str, prefs: dict, from_chain: str | None = None) -> dict:
    """Net expected APY = base APY minus annualized entry, exit, swap and bridge costs.
    Reward APY is shown but not counted, because reward tokens can drop in price."""
    hold = prefs["expected_hold_days"]
    swap = swap_cost_usd(from_asset, pool, amount, prefs)
    bridge = bridge_cost_usd(from_chain, pool, prefs)
    costs = pool["entry_cost_usd"] + pool["exit_cost_usd"] + swap + bridge
    cost_pct = annualized_cost_pct(costs, amount, hold)
    net = pool["apyBase"] - cost_pct
    return {
        "pool": pool["pool"], "project": pool["project"], "symbol": pool["symbol"], "chain": pool.get("chain"),
        "bridge_cost_usd": bridge, "source": pool.get("source"), "as_of": pool.get("as_of"),
        "apy_base": pool["apyBase"], "apy_reward_not_counted": pool.get("apyReward", 0),
        "cost_usd": round(costs, 2), "cost_apy_pct": round(cost_pct, 2),
        "net_apy": round(net, 2), "tvl_usd": pool["tvlUsd"],
        "monthly_gain_usd": round(amount * net / 100 / 12, 2),
    }


def rank_pools(pools: list[dict], amount: float, from_asset: str, prefs: dict, from_chain: str | None = None):
    passed, rejected = [], []
    for p in pools:
        reasons = risk_check(p, prefs)
        if reasons:
            rejected.append({"pool": p["pool"], "project": p["project"], "headline_apy": p.get("apy"), "reasons": reasons})
        else:
            passed.append(net_apy(p, amount, from_asset, prefs, from_chain))
    passed.sort(key=lambda x: (x["net_apy"], x["tvl_usd"]), reverse=True)
    return passed, rejected
