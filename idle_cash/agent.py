"""LangChain Deep Agents wiring. The LLM plans and explains; numbers and gates come from engine.py.

The main agent runs a daily check. Three subagents each look at one side:
  yield-scout     ranks pools by net expected APY
  risk-checker    explains why pools fail the user's limits
  cost-calculator explains entry, exit and swap costs
propose_move is gated with interrupt_on, so a human must approve before anything runs (paper mode).
"""
from __future__ import annotations
import json, os
from datetime import date
from langchain_core.tools import tool
from .state import State
from .engine import daily_check, answer
from .messages import render
from .scoring import rank_pools
from .wallet_reader import load_wallet
from .recommend import recommend, render_ko
from .krw import krw_check, krw_answer, plan_krw, render_krw, load_account

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE = json.load(open(os.path.join(HERE, "profile.json")))
STATE = State(os.path.join(HERE, "memory/agent_state.json"))
SNAPSHOT = {"name": os.environ.get("IDLE_CASH_SNAPSHOT", "day1")}


def _pools():
    if SNAPSHOT["name"] == "live":
        from .live import fetch_pools
        return fetch_pools(PROFILE["preferences"]["assets_allowed"])
    return json.load(open(os.path.join(HERE, f"data/pools/{SNAPSHOT['name']}.json")))["pools"]


@tool
def get_wallet_balances() -> dict:
    """Read the user's wallet balances (read-only) and how long each has been idle."""
    return load_wallet()


@tool
def get_user_profile() -> dict:
    """Read the user's goal and limits (allowed assets, minimum TVL, lockup, reward share)."""
    return PROFILE


@tool
def rank_yield_pools(amount: float, asset: str = "USDC") -> dict:
    """Rank pools by net expected APY after costs, and list pools rejected by the user's limits."""
    passed, rejected = rank_pools(_pools(), amount, asset, PROFILE["preferences"])
    return {"ranked": passed[:5], "rejected": rejected}


@tool
def run_daily_check(today: str | None = None) -> dict:
    """Run the deterministic daily check. Returns propose, revise, reject or silent with a draft message."""
    res = daily_check(STATE, load_wallet(), _pools(), PROFILE,
                      today or date.today().isoformat())
    STATE.save()
    return {"decision": res["decision"], "draft_message": render(res), "details": res["details"]}


@tool
def recommend_venues(asset: str = "USD_STABLE", amount: float = 2000, risk_level: int | None = None,
                     target_return_pct: float | None = None, hold_days: int = 30,
                     chain: str | None = None) -> dict:
    """Recommend where idle money can go from the user's risk level (1-5) and target expected return."""
    p = PROFILE["preferences"]
    r = recommend(asset, amount, risk_level or p.get("risk_level", 3),
                  target_return_pct if target_return_pct is not None else p.get("target_return_pct"), hold_days, p,
                  chain=chain)
    return {"draft_message": render_ko(r), **r}


@tool
def propose_move(summary: str) -> dict:
    """Execute the pending proposal in PAPER mode after the human approved it. Gated by interrupt_on."""
    res = answer(STATE, "approve", date.today().isoformat())
    STATE.save()
    return res


@tool
def record_decline() -> dict:
    """Record that the user declined the pending proposal, so it is not asked again."""
    res = answer(STATE, "decline", date.today().isoformat())
    STATE.save()
    return res


@tool
def run_krw_check(today: str | None = None) -> dict:
    """Check idle KRW cash (예수금) in the securities account. Returns propose_krw or silent with a draft message."""
    res = krw_check(STATE, load_account(), PROFILE, today or date.today().isoformat())
    STATE.save()
    return {"decision": res["decision"], "draft_message": render_krw(res), "details": res["details"]}


@tool
def compare_krw_options(hold_days: int | None = None, today: str | None = None) -> dict:
    """Read-only: every KRW option for the account's idle cash, best first, with costs and what was left out."""
    prefs = PROFILE["preferences"]
    acc = dict(load_account())
    if hold_days:
        prefs = {**prefs, "krw": {**prefs["krw"], "default_hold_days": hold_days}}
        acc["planned_uses"] = []
    return plan_krw(acc, prefs, today or date.today().isoformat())


@tool
def propose_krw_move(summary: str) -> dict:
    """Execute the pending KRW proposal in PAPER mode after the human approved it. Gated by interrupt_on."""
    res = krw_answer(STATE, "approve", date.today().isoformat())
    STATE.save()
    return res


@tool
def record_krw_decline() -> dict:
    """Record that the user declined the KRW proposal, so it is not asked again."""
    res = krw_answer(STATE, "decline", date.today().isoformat())
    STATE.save()
    return res


SYSTEM_PROMPT = """You watch the user's idle stablecoins and suggest where to put them.
Rules:
- Call run_daily_check first. If it returns silent, say nothing beyond "nothing to do" in the final answer.
- Never invent numbers. Quote net APY, costs and monthly gain only from tool results.
- Reward-token APY is not counted in net APY; say so when it matters.
- To act on a proposal call propose_move. A human must approve it. It is paper mode only.
- If a pool was rejected, give the reasons from the tool result in one sentence.
- When the user asks where to put money or states a risk level / target return, call recommend_venues.
  Explain the pick, the expected loss assumption and the gap to the target. Never recommend a venue listed as not_available.
- For idle KRW in the securities account (예수금), call run_krw_check. Quote the deposit rate with its article date,
  the days until the money is needed and the extra KRW from the tool result. To act, call propose_krw_move (human approval, paper only).
- Reply in Korean, short and plain."""

SUBAGENTS = [
    {"name": "yield-scout", "description": "Ranks pools for a given amount and asset by net expected APY.",
     "system_prompt": "Use rank_yield_pools and report the top 3 with net APY and monthly gain.",
     "tools": [rank_yield_pools]},
    {"name": "risk-checker", "description": "Explains why pools fail the user's risk limits.",
     "system_prompt": "Use rank_yield_pools and get_user_profile. Explain each rejection in plain words.",
     "tools": [rank_yield_pools, get_user_profile]},
    {"name": "cost-calculator", "description": "Explains entry, exit and swap costs for a move.",
     "system_prompt": "Use rank_yield_pools. Explain cost_usd and cost_apy_pct for the top pools.",
     "tools": [rank_yield_pools]},
]


def build_agent(model: str | None = None):
    from deepagents import create_deep_agent
    from langgraph.checkpoint.memory import InMemorySaver
    return create_deep_agent(
        model=model or os.environ.get("IDLE_CASH_MODEL", "anthropic:claude-sonnet-5-5"),
        tools=[get_wallet_balances, get_user_profile, run_daily_check, recommend_venues, propose_move, record_decline,
               run_krw_check, compare_krw_options, propose_krw_move, record_krw_decline],
        system_prompt=SYSTEM_PROMPT,
        subagents=SUBAGENTS,
        interrupt_on={"propose_move": True, "propose_krw_move": True},
        checkpointer=InMemorySaver(),
        name="idle-cash-agent",
    )
