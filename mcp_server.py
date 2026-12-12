"""Idle Cash Agent as an MCP server. Add it to Claude (custom connector) or ChatGPT (developer mode).
Paper mode only: approving a proposal writes a log entry, it never moves real money.

  python mcp_server.py                 # stdio (Claude Desktop / local)
  python mcp_server.py --http          # streamable HTTP on :8000 (for ChatGPT or a remote connector)
"""
import json, os, sys
from datetime import date
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from idle_cash.state import State
from idle_cash.engine import daily_check, answer
from idle_cash.messages import render
from idle_cash.scoring import rank_pools
from idle_cash.wallet_reader import load_wallet
from idle_cash.evidence import venue_evidence, pool_evidence, deposit_evidence, why_not
from idle_cash.trace import record
from idle_cash.krw import krw_check, krw_answer, plan_krw, render_krw, load_account
from idle_cash.recommend import recommend, render_ko, load as load_data

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = json.load(open(os.path.join(HERE, "profile.json")))
STATE = State(os.getenv("IDLE_CASH_STATE", os.path.join(HERE, "memory/state.json")))

server = MCPServer(
    name="idle-cash-agent",
    instructions=("Finds idle stablecoins and proposes where to put them, after costs and risk limits. "
                  "Never claim a move happened unless answer_proposal returned paper_executed. "
                  "If check_idle_cash returns silent, tell the user nothing needs them."),
)


def _pools(snapshot: str | None):
    if snapshot == "live":
        from idle_cash.live import fetch_pools
        return fetch_pools(PROFILE["preferences"]["assets_allowed"])
    name = snapshot or "day1"
    return json.load(open(os.path.join(HERE, f"data/pools/{name}.json")))["pools"]


def _wallet():
    return load_wallet()  # sample wallet, or read-only balances of SOLANA_ADDRESS / EVM_ADDRESS from .env


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def check_idle_cash(today: str | None = None, snapshot: str | None = None) -> dict:
    """Check the wallet for idle stablecoins and return one decision: propose, revise, reject or silent.
    snapshot: 'day1'..'day4' for sample data, 'live' for DefiLlama. today: YYYY-MM-DD."""
    res = daily_check(STATE, _wallet(), _pools(snapshot), PROFILE, today or date.today().isoformat())
    STATE.save()
    record("crypto_check", {"today": today, "snapshot": snapshot}, res)
    return {"decision": res["decision"], "message": render(res), "details": res["details"]}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def list_pools(snapshot: str | None = None, amount: float = 2000, asset: str = "USDC") -> dict:
    """Rank pools by net expected APY for this user and show why the others were rejected."""
    passed, rejected = rank_pools(_pools(snapshot), amount, asset, PROFILE["preferences"])
    return {"ranked": passed, "rejected": rejected}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def get_status() -> dict:
    """Current paper position, the pending proposal and declined proposals."""
    return {k: STATE.data.get(k) for k in ("position", "pending", "declined", "alerts", "history")}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def answer_proposal(choice: str, today: str | None = None) -> dict:
    """Record the user's answer to the pending proposal. choice: 'approve', 'decline' or 'cancel' (cancel undoes the last paper move).
    Call only after the user said so in their own words. Approve runs in paper mode only."""
    if choice not in ("approve", "decline", "cancel"):
        return {"error": "choice must be approve, decline or cancel"}
    res = answer(STATE, choice, today or date.today().isoformat())
    STATE.save()
    record("crypto_answer", {"choice": choice}, res)
    return {**res, "message": render(res)}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def list_venues(asset: str | None = None) -> dict:
    """All kinds of places idle money can go (KRW, USD_STABLE, ETH, SOL), with how the yield is made,
    withdrawal time, lockup, eligibility, risk factors and sources."""
    v = load_data("venues.json")
    items = [x for x in v["venues"] if asset is None or x["asset"] == asset]
    return {"as_of": v["as_of"], "note": v["note"], "venues": items}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def recommend_venues(asset: str = "USD_STABLE", amount: float = 2000, risk_level: int | None = None,
                     target_return_pct: float | None = None, hold_days: int = 30,
                     chain: str | None = None) -> dict:
    """Recommend where to put idle money from the user's risk level (1 안정 .. 5 공격) and target return.
    Expected return = APY - costs - expected loss (assumptions in data/risk_model.json).
    Picks the lowest-risk option that meets the target; if none does, says the gap and what risk it would take."""
    prefs = PROFILE["preferences"]
    lvl = risk_level or prefs.get("risk_level", 3)
    tgt = target_return_pct if target_return_pct is not None else prefs.get("target_return_pct")
    r = recommend(asset, amount, lvl, tgt, hold_days, prefs, chain=chain)
    return {"message": render_ko(r), **r}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def check_idle_krw(today: str | None = None) -> dict:
    """Check idle KRW cash (예수금) in the securities account and return propose_krw or silent.
    Compares the broker's deposit rate with CMA, parking accounts and rate ETFs over the days until the money is needed."""
    res = krw_check(STATE, load_account(), PROFILE, today or date.today().isoformat())
    STATE.save()
    record("krw_check", {"today": today}, res, res.get("details", {}).get("evidence"))
    return {"decision": res["decision"], "message": render_krw(res), "details": res["details"]}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def compare_krw_options(hold_days: int | None = None, amount_krw: int | None = None, broker: str | None = None,
                        today: str | None = None) -> dict:
    """Read-only table of every KRW option for the account (or a what-if amount, days, broker), best first,
    with what was left out and why."""
    acc = dict(load_account())
    if amount_krw is not None:
        acc["cash_krw"] = amount_krw + PROFILE["preferences"]["krw"]["keep_cash_krw"]
    if broker:
        acc["broker"] = broker
    prefs = PROFILE["preferences"]
    if hold_days:
        prefs = {**prefs, "krw": {**prefs["krw"], "default_hold_days": hold_days}}
        acc["planned_uses"] = []
    return plan_krw(acc, prefs, today or date.today().isoformat())


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def answer_krw_proposal(choice: str, today: str | None = None) -> dict:
    """Record the user's answer to the KRW proposal: 'approve', 'decline' or 'cancel'. Paper mode only.
    Call only after the user said so in their own words."""
    if choice not in ("approve", "decline", "cancel"):
        return {"error": "choice must be approve, decline or cancel"}
    res = krw_answer(STATE, choice, today or date.today().isoformat())
    STATE.save()
    record("krw_answer", {"choice": choice}, res)
    return {**res, "message": render_krw(res)}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def get_evidence(option_id: str, snapshot: str | None = None, today: str | None = None) -> dict:
    """Where a rate came from: source, date, age, grade and warnings. option_id: venue id, pool id or 'deposit'."""
    t = today or date.today().isoformat()
    if option_id == "deposit":
        return deposit_evidence(load_account()["broker"], t)
    pool = next((p for p in _pools(snapshot) if p["pool"] == option_id), None)
    if pool:
        return pool_evidence(pool, t, PROFILE["preferences"].get("max_data_age_days", 3))
    return venue_evidence(option_id, t)


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def explain_why_not(option_id: str, kind: str = "krw", snapshot: str | None = None, amount: float = 2000,
                    asset: str = "USDC", today: str | None = None) -> dict:
    """Answer 'why not X?' from the engine's own comparison. kind: 'krw' or 'crypto'."""
    if kind == "krw":
        return why_not(option_id, plan_krw(load_account(), PROFILE["preferences"], today or date.today().isoformat()))
    passed, rejected = rank_pools(_pools(snapshot), amount, asset, PROFILE["preferences"])
    return why_not(option_id, {"ranked": passed, "rejected": rejected})


if __name__ == "__main__":
    if "--http" in sys.argv:
        server.run(transport="streamable-http")
    else:
        server.run()
