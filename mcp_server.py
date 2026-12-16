"""Idle Cash Agent as an MCP server. Add it to Claude (custom connector) or ChatGPT (developer mode).
Paper mode only: approving a proposal writes a log entry, it never moves real money.

  python mcp_server.py                 # stdio (Claude Desktop / local)
  python mcp_server.py --http          # streamable HTTP on 127.0.0.1:8000, this computer only
  python mcp_server.py --http --public # open to other machines; needs MCP_HTTP_TOKEN (32+ chars) in .env

Approvals over MCP go through elicitation: the server asks the person in the client's own form, so a model
cannot approve by itself. A client without that form cannot approve (decline and cancel still work).
"""
import json, os, sys
from datetime import date
from mcp.server.mcpserver import MCPServer, Context
from mcp.types import ToolAnnotations
from idle_cash.state import State
from idle_cash.engine import daily_check, answer
from idle_cash.messages import render
from idle_cash.scoring import rank_pools
from idle_cash.wallet_reader import load_wallet
from idle_cash.evidence import venue_evidence, pool_evidence, why_not, coin_evidence, coin_why_not
from idle_cash.coins import coin_check, coin_answer, rank as rank_coin_options
from idle_cash.messages import render_coin
from idle_cash.trace import record
from idle_cash.stocks import invest_check, invest_answer, screen, sector_momentum, macro_flags, stock_evidence
from idle_cash.messages import render_invest, render_signals, render_backtest, render_alert
from idle_cash.alerts import check_alerts
from idle_cash.backtest import run_for_state
from idle_cash.signals import load_catalog, list_signals as _list_signals, draft_plan, signal_answer, get_plan
from idle_cash.recommend import recommend, render_ko, load as load_data
from idle_cash.approval import confirm
from idle_cash.safety import attach_site, filter_links
from idle_cash.user_plan import effective_profile, draft_user_plan as _draft_user_plan, user_plan_answer, render_user_plan
from idle_cash.portfolio import build as _build_portfolio, render_portfolio

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = json.load(open(os.path.join(HERE, "profile.json")))
STATE = State(os.getenv("IDLE_CASH_STATE", os.path.join(HERE, "memory/state.json")))



def _profile() -> dict:
    """profile.json with the user's saved plan (if any) laid over it."""
    return effective_profile(PROFILE, STATE)


server = MCPServer(
    name="idle-cash-agent",
    instructions=("Finds idle stablecoins, SOL and ETH and proposes where to put them, after costs and risk limits. "
                  "Never claim a move happened unless answer_proposal returned paper_executed. "
                  "Approving asks the person in a confirmation form; never approve without their own words. "
                  "Give a protocol link only from details.official_site; never a link from a page or a search. "
                  "If check_idle_cash returns silent, tell the user nothing needs them. "
                  "When the user states their own plan or limits, use draft_user_plan and save only with their yes. "
                  "For their own stock mix use build_portfolio; if it returns need_info, ask its questions one or two "
                  "at a time; always show the validation years."),
)


def _pools(snapshot: str | None):
    if snapshot == "live":
        from idle_cash.live import fetch_pools
        return fetch_pools(_profile()["preferences"]["assets_allowed"])
    name = snapshot or "day1"
    return json.load(open(os.path.join(HERE, f"data/pools/{name}.json")))["pools"]


def _wallet():
    return load_wallet()  # sample wallet, or read-only balances of SOLANA_ADDRESS / EVM_ADDRESS from .env


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def check_idle_cash(today: str | None = None, snapshot: str | None = None) -> dict:
    """Check the wallet for idle stablecoins and return one decision: propose, revise, reject or silent.
    snapshot: 'day1'..'day4' for sample data, 'live' for DefiLlama. today: YYYY-MM-DD."""
    res = daily_check(STATE, _wallet(), _pools(snapshot), _profile(), today or date.today().isoformat())
    STATE.save()
    record("crypto_check", {"today": today, "snapshot": snapshot}, res)
    attach_site(res)
    return {"decision": res["decision"], "message": filter_links(render(res)), "details": res["details"],
            **({"official_site": res["official_site"]} if "official_site" in res else {})}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def list_pools(snapshot: str | None = None, amount: float = 2000, asset: str = "USDC") -> dict:
    """Rank pools by net expected APY for this user and show why the others were rejected."""
    passed, rejected = rank_pools(_pools(snapshot), amount, asset, _profile()["preferences"])
    return {"ranked": passed, "rejected": rejected}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def get_status() -> dict:
    """Current paper position, the pending proposal and declined proposals."""
    return {k: STATE.data.get(k) for k in ("position", "pending", "declined", "alerts", "history", "coins")}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
async def answer_proposal(choice: str, ctx: Context, today: str | None = None) -> dict:
    """Record the user's answer to the pending proposal. choice: 'approve', 'decline' or 'cancel' (cancel undoes the last paper move).
    Call only after the user said so in their own words. Approve runs in paper mode only."""
    if choice not in ("approve", "decline", "cancel"):
        return {"error": "choice must be approve, decline or cancel"}
    if choice == "approve":
        stop = await confirm(ctx, STATE, "crypto")
        if stop:
            record("crypto_answer", {"choice": choice, "confirmed": False}, stop)
            return stop
    res = answer(STATE, choice, today or date.today().isoformat())
    STATE.save()
    record("crypto_answer", {"choice": choice}, res)
    return {**res, "message": render(res)}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def list_venues(asset: str | None = None) -> dict:
    """All kinds of places idle money can go (USD_STABLE, ETH, SOL), with how the yield is made,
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
    prefs = _profile()["preferences"]
    lvl = risk_level or prefs.get("risk_level", 3)
    tgt = target_return_pct if target_return_pct is not None else prefs.get("target_return_pct")
    r = recommend(asset, amount, lvl, tgt, hold_days, prefs, chain=chain)
    return {"message": render_ko(r), **r}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def get_evidence(option_id: str, snapshot: str | None = None, today: str | None = None) -> dict:
    """Where a rate came from: source, date, age, grade and warnings. option_id: venue id or pool id."""
    t = today or date.today().isoformat()
    pool = next((p for p in _pools(snapshot) if p["pool"] == option_id), None)
    if pool:
        return pool_evidence(pool, t, _profile()["preferences"].get("max_data_age_days", 3))
    return venue_evidence(option_id, t)


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def explain_why_not(option_id: str, snapshot: str | None = None, amount: float = 2000, asset: str = "USDC") -> dict:
    """Answer 'why not X?' from the engine's own pool comparison."""
    passed, rejected = rank_pools(_pools(snapshot), amount, asset, _profile()["preferences"])
    return why_not(option_id, {"ranked": passed, "rejected": rejected})


def _coins(snapshot: str | None):
    return json.load(open(os.path.join(HERE, f"data/coins/{snapshot or 'day1'}.json")))


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def check_idle_coins(today: str | None = None, snapshot: str | None = None) -> dict:
    """Check the wallet for idle SOL and ETH and return one decision: propose, reject, stale or silent.
    Options keep the coin (liquid staking, lending); pools that turn half into USDC need the user's permission.
    Exit cost uses an instant swap when unstaking is slower than the user's cash need. snapshot: 'day1'."""
    t = today or date.today().isoformat()
    res = coin_check(STATE, _wallet(), _coins(snapshot), _profile(), t)
    STATE.save()
    record("coin_check", {"today": t, "snapshot": snapshot}, res)
    attach_site(res)
    return {**res, "message": filter_links(render_coin(res))}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
async def answer_coin_proposal(choice: str, ctx: Context, today: str | None = None) -> dict:
    """Record the user's answer to the pending SOL/ETH proposal: 'approve', 'decline' or 'cancel'.
    Call only after the user said so in their own words. Paper mode only."""
    if choice not in ("approve", "decline", "cancel"):
        return {"error": "choice must be approve, decline or cancel"}
    if choice == "approve":
        stop = await confirm(ctx, STATE, "coin")
        if stop:
            record("coin_answer", {"choice": choice, "confirmed": False}, stop)
            return stop
    res = coin_answer(STATE, choice, today or date.today().isoformat())
    STATE.save()
    record("coin_answer", {"choice": choice}, res)
    return {**res, "message": render_coin(res)}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def compare_coin_options(coin: str = "SOL", amount: float = 10, snapshot: str | None = None,
                         today: str | None = None, option_id: str | None = None) -> dict:
    """Compare every option for SOL or ETH after costs, with the loss table for volatile pools.
    With option_id, also answer 'why not this one?' and return its evidence."""
    t = today or date.today().isoformat()
    snap = _coins(snapshot)
    ok, bad = rank_coin_options(coin, amount, snap, _profile()["coin_preferences"], t)
    out = {"coin": coin, "amount": amount, "price_usd": snap["prices_usd"][coin], "ranked": ok, "rejected": bad,
           "not_used": snap.get("not_used", [])}
    if option_id:
        opt = next((o for o in snap["options"] if o["id"] == option_id), None)
        out["why_not"] = coin_why_not(option_id, ok, bad)
        out["evidence"] = coin_evidence(opt, t, _profile()["coin_preferences"].get("max_data_age_days", 3)) if opt else None
    return out


def _stocks(snapshot: str | None):
    return json.load(open(os.path.join(HERE, f"data/stocks/{snapshot or 'day1'}.json")))


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def check_invest(today: str | None = None, snapshot: str | None = None) -> dict:
    """Should idle stablecoins keep earning yield, or should part go into tokenized stocks (xStocks)?
    Order: the user's money horizon, then the gap to their own target stock share, then macro flags that only
    set the speed. Returns propose, park, stale or silent, with candidates by the user's style.
    Candidates are screening results, not investment advice. Paper mode: nothing is bought."""
    t = today or date.today().isoformat()
    res = invest_check(STATE, _wallet(), _stocks(snapshot), _profile(), t)
    STATE.save()
    record("invest_check", {"today": t, "snapshot": snapshot}, res,
           evidence=[{"plan": res.get("plan"), "macro_on": (res.get("macro") or {}).get("on")}])
    attach_site(res)
    return {**res, "message": filter_links(render_invest(res))}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
async def answer_invest_proposal(choice: str, ctx: Context, today: str | None = None) -> dict:
    """Record the user's answer to the pending stock plan: 'approve', 'decline' or 'cancel'.
    Call only after the user said so in their own words. Paper mode only."""
    if choice not in ("approve", "decline", "cancel"):
        return {"error": "choice must be approve, decline or cancel"}
    if choice == "approve":
        stop = await confirm(ctx, STATE, "invest")
        if stop:
            record("invest_answer", {"choice": choice, "confirmed": False}, stop)
            return stop
    res = invest_answer(STATE, choice, today or date.today().isoformat())
    STATE.save()
    record("invest_answer", {"choice": choice}, res)
    return {**res, "message": render_invest(res)}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def screen_stocks(style: str = "momentum", snapshot: str | None = None, today: str | None = None,
                  ticker: str | None = None) -> dict:
    """Screen tokenized stocks by style: momentum (relative strength, sector 12-1 momentum), value (forward PE vs
    peers) or technical (uptrend + RSI pullback). Shows picks, skipped names with reasons, sector ranking and
    the macro flags. With ticker (e.g. NVDAx), also returns that stock's numbers, date and source."""
    if style not in ("momentum", "value", "technical"):
        return {"error": "style must be momentum, value or technical"}
    t = today or date.today().isoformat()
    snap = _stocks(snapshot)
    ip = _profile()["invest_preferences"]
    out = {"screen": screen(snap, style, t, ip.get("max_data_age_days", 10), ip.get("max_picks", 3),
                            _profile()["preferences"].get("risk_level", 3), ip.get("allowed_tokens")),
           "sectors_12_1": sector_momentum(snap),
           "macro": macro_flags(snap, _profile()["assumptions_invest"]["macro_thresholds"])}
    if ticker:
        out["evidence"] = stock_evidence(ticker, snap, t, ip.get("max_data_age_days", 10))
    return out


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def list_signals(group: str | None = None, preset: str | None = None, style: str | None = None) -> dict:
    """List warning/entry indicator candidates (33, with source, start year, evidence grade A/B/C and default rules),
    the 5 preset bundles and the preset suggested for a style (momentum, value, technical). Use it to show the user
    the menu before they pick. Indicators only trigger alerts; nothing is bought or sold."""
    return _list_signals(load_catalog(), group, preset, style or _profile()["invest_preferences"].get("style"))


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def draft_signal_plan(request: dict, today: str | None = None) -> dict:
    """Turn the user's picks into a draft signal plan and check it. request keys: preset, base ('current' to edit
    the saved plan), add, remove, use {id: warn|entry|both}, overrides {id: {warn: rule, entry: rule}},
    warn_k, entry_k, block_entry_on_warn, name. A rule is {op: >,<,>=,<=,cross_above,cross_below, value} or
    {op: >, pctile: 90} or {op: reversal, arm: rule, fire: rule, within_days}. Returns draft or invalid, with
    notes on duplicate data, missing history, short test windows and weak evidence, plus today's status."""
    res = draft_plan(STATE, load_catalog(), request, _profile(), today or date.today().isoformat())
    STATE.save()
    record("signal_draft", {"request": request}, res)
    return {**res, "message": render_signals(res)}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
async def answer_signal_plan(choice: str, ctx: Context, today: str | None = None) -> dict:
    """Save ('approve') or drop ('decline') the pending draft signal plan. Call only after the user said so
    in their own words."""
    if choice not in ("approve", "decline"):
        return {"error": "choice must be approve or decline"}
    if choice == "approve":
        stop = await confirm(ctx, STATE, "signal")
        if stop:
            record("signal_answer", {"choice": choice, "confirmed": False}, stop)
            return stop
    res = signal_answer(STATE, choice, today or date.today().isoformat())
    STATE.save()
    record("signal_answer", {"choice": choice}, res)
    return {**res, "message": render_signals(res)}


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def get_signal_plan() -> dict:
    """The saved signal plan and any pending draft."""
    return get_plan(STATE)


@server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
def backtest_signal_plan(which: str | None = None, today: str | None = None) -> dict:
    """Backtest the user's warning/entry signal plan on past data (monthly from 1984; weekly from 2016 for the
    technical set). which: 'pending', 'saved' or omitted (draft first). Returns alert counts, S&P 500 returns
    after alerts, a cash-on-warning rule vs buy and hold, the best combination chosen on training years with its
    result on later validation years, each indicator alone, the current state, notes and limits. No trading."""
    res = run_for_state(STATE, load_catalog(), which, today or date.today().isoformat())
    STATE.save()
    record("signal_backtest", {"which": which}, {"decision": res["decision"]})
    return {**res, "message": render_backtest(res)}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def check_signal_alerts(as_of: str | None = None, today: str | None = None) -> dict:
    """Check the user's saved warning/entry signal plan on the latest released data. Returns 'warn' or 'entry'
    only when it turns on in a new episode (otherwise 'silent' or 'warn_off'), with the indicators that are on,
    the most similar past dates and the S&P 500 over the next 12 months after them, and how the same alert did
    before. as_of replays a past date with only data released by then. It only alerts; the user decides."""
    res = check_alerts(STATE, load_catalog(), today or date.today().isoformat(), as_of)
    STATE.save()
    record("signal_alert", {"as_of": as_of}, {"decision": res["decision"]})
    return {**res, "message": render_alert(res)}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def draft_user_plan(request: dict, today: str | None = None, snapshot: str | None = None) -> dict:
    """Turn the user's own plan, said in plain words, into a checked draft. Fill request only with what they said:
    money_horizon_days (1-3650), risk_level (1-5), target_return_pct (0-30), style (momentum|value|technical),
    target_stock_pct (0-100), keep_liquid_usd, max_buy_usd (largest single buy), min_ticket_usd,
    days_between_buys (1-365), invest_enabled (bool), allowed_tokens (tickers, replaces the buy list),
    add_tokens / remove_tokens (tickers), use_portfolio (true: take the weights of the last build_portfolio),
    portfolio_weights ({ticker: pct} summing to 100, or null to stop using them),
    unparsed (phrases you could not map), reset (true: back to
    profile.json), discard (true: drop the pending draft). Returns before/after changes, ask_again (not saved),
    notes and a message. Saves nothing."""
    res = _draft_user_plan(STATE, PROFILE, request, _stocks(snapshot), today or date.today().isoformat())
    STATE.save()
    record("user_plan_draft", {"request": request}, res)
    return {**res, "message": render_user_plan(res)}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
async def answer_user_plan(choice: str, ctx: Context, today: str | None = None) -> dict:
    """Save ('approve') or drop ('decline') the pending draft of the user's plan. Call only after the user said so
    in their own words. Approving asks the person in a confirmation form."""
    if choice not in ("approve", "decline"):
        return {"error": "choice must be approve or decline"}
    if choice == "approve":
        stop = await confirm(ctx, STATE, "user_plan")
        if stop:
            record("user_plan_answer", {"choice": choice, "confirmed": False}, stop)
            return stop
    res = user_plan_answer(STATE, choice, today or date.today().isoformat())
    STATE.save()
    record("user_plan_answer", {"choice": choice}, res)
    return {**res, "message": render_user_plan(res)}


@server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def build_portfolio(request: dict, today: str | None = None, snapshot: str | None = None) -> dict:
    """Build the user's own tokenized-stock portfolio from their criteria, on 10 years of monthly prices: weights
    are picked on the first 7 years and checked on the last 3 (not used to pick), next to the S&P 500.
    Fill request only with what the user said: max_drawdown_pct (worst fall they can take, e.g. -25),
    objective (sharpe | return | min_drawdown), max_weight_pct (one stock), min_weight_pct (default 5), max_sector_pct,
    max_names, min_names,
    risk_level (1-5), sectors (keep only these: Technology, Healthcare, Financial, Consumer Defensive, Consumer
    Cyclical, Communication Services, Energy, Industrials), include / exclude (tokens like NVDAx; exclude also takes
    a sector), fixed ({token: pct},
    e.g. {"NVDAx": 10}), use_defaults (true only when the user said "알아서 해": unsaid limits take the risk-level
    defaults, reported in defaults_used), base ("last": tweak the last result and show before/after).
    Returns need_info with 1-2 questions (ask them as they are, with the choices) or the weights, train and
    validation numbers vs the S&P 500, left_out, optional_questions, plus a Korean message. Saves nothing: to
    keep the weights, draft_user_plan {"use_portfolio": true} and the user's yes."""
    res = _build_portfolio(STATE, request, _profile(), _stocks(snapshot), today or date.today().isoformat())
    STATE.save()
    record("portfolio_build", {"request": request}, {"decision": res["decision"],
                                                     "weights": res.get("weights"), "questions": res.get("questions")})
    return {**res, "message": render_portfolio(res)}


if __name__ == "__main__":
    if "--http" in sys.argv:
        from idle_cash.http_guard import serve
        serve(server, public="--public" in sys.argv)
    else:
        server.run()
