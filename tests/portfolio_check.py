"""My own portfolio ("나만의 ETF"): missing criteria become questions, limits hold, weights are picked on the
training years and shown on held-back validation years, tweaks are honored, and saved weights split later buys.

The prices here are MADE UP (seeded random walks), only to test the logic offline. They are not market data
and no number from this file means anything about a real stock. Real prices: tools/fetch_prices.py on the PC."""
import asyncio, hashlib, json, os, random, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import idle_cash.portfolio as pf
from idle_cash.portfolio import build, render_portfolio
from idle_cash.state import State, DEFAULT
from idle_cash.user_plan import draft_user_plan, user_plan_answer, effective_profile
from idle_cash.stocks import invest_check
from idle_cash.messages import render_invest
from idle_cash.approval import pending_summary

PROFILE_PATH = os.path.join(HERE, "profile.json")
before_hash = hashlib.sha256(open(PROFILE_PATH, "rb").read()).hexdigest()
prof = json.load(open(PROFILE_PATH))
snap = json.load(open(os.path.join(HERE, "data/stocks/day1.json")))
wallet = json.load(open(os.path.join(HERE, "data/wallet.json")))
T = "2026-12-13"
fails = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


def fresh():
    st = State(os.path.join(HERE, "memory/_portfolio_unused.json"))
    st.data = json.loads(json.dumps(DEFAULT))
    return st


def synthetic_prices(seed=1):
    """121 month-end prices (2016-12..2026-12) per ticker from a seeded random walk. Test data only."""
    rnd = random.Random(seed)
    months = [f"{2016 + (m + 11) // 12}-{(m + 11) % 12 + 1:02d}" for m in range(121)]
    tickers = ["SPY"] + [s["ticker"] for s in snap["stocks"]]
    series = {}
    for i, t in enumerate(tickers):
        mu, sd = 0.004 + 0.0007 * (i % 9), 0.03 + 0.004 * (i % 7)
        p, out = 100.0, []
        for _ in months:
            out.append(round(p, 4))
            p *= 1 + rnd.gauss(mu, sd)
        series[t] = out
    return {"months": months, "series": series}


P = synthetic_prices()
sector = {s["token"]: s.get("sector") for s in snap["stocks"]}

# 1. no price file yet: a clear pointer to the script, no guessing
pf.PRICES = os.path.join(HERE, "data/prices/_missing.csv")
st = fresh()
r = build(st, {"max_drawdown_pct": -25, "objective": "sharpe"}, prof, snap, T)
check("no price file: says how to get it", r["decision"] == "no_prices" and "fetch_prices.py" in r["message"])

# 2. the user said only "기술주 위주로 나만의 ETF 만들어 줘": the agent asks, one or two at a time, with choices
r = build(st, {"include": ["NVDAx"]}, prof, snap, T, prices=P)
check("missing criteria become 1-2 questions with choices", r["decision"] == "need_info"
      and 1 <= len(r["questions"]) <= 2 and all(q["choices"] for q in r["questions"])
      and r["questions"][0]["field"] == "max_drawdown_pct")
check("asking builds nothing", st.data["portfolio"]["last"] is None)
check("question message lists the choices", "알아서 해" in render_portfolio(r))

# 3. "알아서 해": risk-level defaults, and it says which
r = build(st, {"use_defaults": True}, prof, snap, T, prices=P)
used = {d["field"]: d["value"] for d in r["defaults_used"]}
check("'알아서 해' uses risk-level defaults and reports them", r["decision"] in ("built", "built_over_limit")
      and used.get("max_drawdown_pct") == -25 and used.get("objective") == "sharpe")

# 4. the user's own limits hold
req = {"max_drawdown_pct": -30, "objective": "sharpe", "max_weight_pct": 30, "max_sector_pct": 40, "max_names": 6}
r = build(st, req, prof, snap, T, prices=P)
w = {x["token"]: x["pct"] for x in r["weights"]}
load = {}
for t, p in w.items():
    if sector.get(t):
        load[sector[t]] = load.get(sector[t], 0) + p
check("weights add up to 100%", abs(sum(w.values()) - 100) <= 0.6)
check("no stock over 30%", max(w.values()) <= 30.1)
check("no tiny leftovers under 5%", min(w.values()) >= 4.9)
check("no sector over 40%", max(load.values() or [0]) <= 40.1)
check("at most 6 names", len(w) <= 6)
check("training drawdown within -30%", r["decision"] == "built" and r["train"]["portfolio"]["max_drawdown_pct"] >= -30)
check("validation years come after training and are 3 years", r["train"]["to"] <= r["validation"]["from"]
      and r["validation"]["portfolio"]["months"] == 36 and r["train"]["portfolio"]["months"] == 84)
check("S&P 500 shown for both periods", r["train"]["sp500"]["months"] == 84 and r["validation"]["sp500"]["months"] == 36)
msg = render_portfolio(r)
check("message shows validation and the limits", "검증" in msg and "S&P 500" in msg and "투자 권유가 아님" in msg)
r2 = build(fresh(), req, prof, snap, T, prices=P)
check("same data and criteria give the same weights", [x["pct"] for x in r2["weights"]] == [x["pct"] for x in r["weights"]]
      and [x["token"] for x in r2["weights"]] == [x["token"] for x in r["weights"]])

# 5. tweaks on the last result: "엔비디아 10%로", "코카콜라 빼"
r = build(st, {"base": "last", "fixed": {"NVDAx": 10}, "exclude": ["KOx"]}, prof, snap, T, prices=P)
w2 = {x["token"]: x["pct"] for x in r["weights"]}
check("fixed weight is kept exactly", w2.get("NVDAx") == 10.0)
check("excluded stock is out", "KOx" not in w2 and any(x["token"] == "KOx" for x in r["left_out"]))
check("before/after is shown", "changed_from_last" in r and "바뀐 비중" in render_portfolio(r))
check("earlier limits carry over to the tweak", r["criteria"]["max_names"] == 6 and max(
    p for t, p in w2.items() if t != "NVDAx") <= 30.1)

# "기술주로만": only that sector's stocks
r = build(fresh(), {"max_drawdown_pct": -40, "objective": "return", "sectors": ["Technology"]}, prof, snap, T, prices=P)
check("sector choice keeps only that sector", r["decision"] in ("built", "built_over_limit") and r["weights"]
      and all(sector.get(x["token"]) == "Technology" for x in r["weights"]))

# 6. limits nothing can meet: closest result, clearly marked
r = build(fresh(), {"max_drawdown_pct": -0.5, "objective": "return"}, prof, snap, T, prices=P)
check("impossible drawdown limit is marked, not hidden", r["decision"] == "built_over_limit" and "over_limit" in r)
r = build(fresh(), {"max_drawdown_pct": -25, "objective": "sharpe", "fixed": {"NVDAx": 70, "AAPLx": 40}}, prof, snap, T, prices=P)
check("fixed weights over 100% are refused", r["decision"] == "invalid")

# 7. keep it: same draft and yes as the user's plan, then buys split by the weights
st2 = fresh()
r = draft_user_plan(st2, prof, {"use_portfolio": True}, snap, T)
check("saving before building asks again", r["decision"] == "needs_answer")
built = build(st2, {"max_drawdown_pct": -30, "objective": "sharpe", "max_names": 5}, prof, snap, T, prices=P)
r = draft_user_plan(st2, prof, {"use_portfolio": True, "max_buy_usd": 200}, snap, T)
fields = {c["field"]: c for c in r["changes"]}
check("use_portfolio drafts the built weights", r["decision"] == "draft" and "portfolio_weights" in fields)
check("approval form shows the weights", "내 포트폴리오 비중" in (pending_summary(st2, "user_plan") or ""))
check("nothing changes before the yes", effective_profile(prof, st2) is prof)
user_plan_answer(st2, "approve", T)
eff = effective_profile(prof, st2)
saved_w = eff["invest_preferences"]["portfolio_weights"]
inv = invest_check(st2, wallet, snap, eff, T)
plan = {p["token"]: p["amount_usd"] for p in inv.get("plan", [])}
check("buy is a proposal (still needs approval)", inv["decision"] == "propose" and inv["mode"] == "paper")
check("buy follows the saved weights", set(plan) == set(saved_w) and abs(sum(plan.values()) - inv["amount_usd"]) < 0.02
      and all(abs(plan[t] - inv["amount_usd"] * saved_w[t] / 100) <= 0.05 for t in list(plan)[:-1]))
check("message says it follows my portfolio", "내 포트폴리오 비중대로" in render_invest(inv))

# a token later removed from the buy list is dropped and the rest scaled back to 100%
gone = sorted(saved_w)[0]
eff2 = json.loads(json.dumps(eff)); eff2["invest_preferences"]["allowed_tokens"] = [t for t in saved_w if t != gone]
st3 = fresh(); st3.data["user_plan"] = json.loads(json.dumps(st2.data["user_plan"]))
inv = invest_check(st3, wallet, snap, eff2, T)
check("removed token is dropped and the rest renormalized", inv["decision"] == "propose" and gone not in
      {p["token"] for p in inv["plan"]} and abs(sum(inv["screen"]["weights"].values()) - 100) <= 0.3
      and "다시 100%로" in render_invest(inv))

r = draft_user_plan(st2, prof, {"portfolio_weights": {"AAPL": 50, "NVDA": 30}}, snap, T)
check("weights that don't add to 100 are asked again", any(a["field"] == "portfolio_weights" for a in r["ask_again"]))
r = draft_user_plan(st2, prof, {"portfolio_weights": None}, snap, T); user_plan_answer(st2, "approve", T)
check("null stops using the portfolio", not effective_profile(prof, st2)["invest_preferences"].get("portfolio_weights"))

import idle_cash.agent as agent
import mcp_server
names = {t.name for t in asyncio.run(mcp_server.server.list_tools())}
check("build_portfolio needs no approval (it saves nothing)", "build_portfolio" not in agent.GATED
      and len(agent.GATED) == 8)
check("tool counts: agent 27, MCP 23", len(agent.TOOLS) == 27 and len(names) == 23 and "build_portfolio" in names)
check("profile.json file is never edited", hashlib.sha256(open(PROFILE_PATH, "rb").read()).hexdigest() == before_hash)

for f in ("memory/_portfolio_unused.json",):
    p = os.path.join(HERE, f)
    if os.path.exists(p):
        os.remove(p)
print("PORTFOLIO CHECK PASS" if not fails else f"PORTFOLIO CHECK FAIL {fails}")
sys.exit(1 if fails else 0)
