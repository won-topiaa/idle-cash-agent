"""Live pool data from DefiLlama's free yields endpoint (no key needed).
Not reachable from the build sandbox, so run this on your own machine.
Fields DefiLlama does not give (lockup, audit, KYC, peg, costs) get conservative defaults;
a pool without known audit status fails the audit rule until you mark it."""
from __future__ import annotations
import json, urllib.request
from datetime import date

POOLS_URL = "https://yields.llama.fi/pools"  # documented alternative: https://api.llama.fi/pools


def fetch_pools(allowed_assets: list[str], chains=("Ethereum", "Arbitrum", "Base", "Solana"), url: str = POOLS_URL,
                audited: set[str] | None = None, default_cost_usd: float = 0.5) -> list[dict]:
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.load(r)["data"]
    out = []
    for p in data:
        if p.get("chain") not in chains or not p.get("stablecoin"):
            continue
        syms = [s for s in p["symbol"].upper().replace("/", "-").split("-") if s]
        if not syms or any(s not in allowed_assets for s in syms):
            continue
        out.append({
            "pool": p["pool"], "project": p["project"], "category": "defillama", "symbol": p["symbol"],
            "chain": p["chain"].lower(), "as_of": date.today().isoformat(), "source": "DefiLlama yields (live)", "tvlUsd": p.get("tvlUsd") or 0, "apyBase": p.get("apyBase") or 0,
            "apyReward": p.get("apyReward") or 0, "apy": p.get("apy") or 0, "ilRisk": p.get("ilRisk", "no"),
            "lockup_days": 0, "audited": True if audited and p["project"] in audited else None, "kyc_required": False,
            "peg_price": 1.0, "entry_cost_usd": default_cost_usd, "exit_cost_usd": default_cost_usd,
        })
    return out
