"""The user's own plan in plain words: the model fills a request, the engine checks it, nothing changes until the
human approves, and the saved plan drives the next checks. profile.json itself is never edited."""
import asyncio, copy, hashlib, json, os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from idle_cash.state import State, DEFAULT
from idle_cash.user_plan import draft_user_plan, user_plan_answer, effective_profile, render_user_plan
from idle_cash.stocks import invest_check
from idle_cash.messages import render_invest
from idle_cash.approval import pending_summary, confirm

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
    st = State(os.path.join(HERE, "memory/_user_plan_unused.json"))
    st.data = json.loads(json.dumps(DEFAULT))
    return st


# "2년은 안 쓸 돈이고 위험은 중간, S&P500이랑 애플·엔비디아·코카콜라만, 한 번에 100달러 넘게는 사지 마"
st = fresh()
req = {"money_horizon_days": 730, "risk_level": 3, "allowed_tokens": ["S&P 500", "애플", "Nvidia", "$KO"], "max_buy_usd": 100}
r = draft_user_plan(st, prof, req, snap, T)
fields = {c["field"]: c for c in r["changes"]}
check("draft lists before and after", r["decision"] == "draft" and fields["max_buy_usd"]["before"] is None
      and fields["max_buy_usd"]["after"] == 100)
check("names and tickers become tokens", fields["allowed_tokens"]["after"] == ["SPYx", "AAPLx", "NVDAx", "KOx"])
check("values the same as now are not listed as changes", "money_horizon_days" not in fields and "risk_level" not in fields)
check("nothing changes before approval", effective_profile(prof, st)["invest_preferences"].get("max_buy_usd") is None)
check("approval form text comes from saved state", "한 번에 살 최대 금액" in (pending_summary(st, "user_plan") or ""))
r = user_plan_answer(st, "approve", T)
eff = effective_profile(prof, st)
check("approve saves the plan", r["decision"] == "saved" and eff["invest_preferences"]["max_buy_usd"] == 100)
check("base profile object is untouched", prof["invest_preferences"].get("max_buy_usd") is None)

r = invest_check(st, wallet, snap, eff, T)
msg = render_invest(r) or ""
check("next check uses the saved plan: picks only from the list",
      r["decision"] == "propose" and all(x["token"] in ("SPYx", "AAPLx", "NVDAx", "KOx") for x in r["plan"]))
check("next check uses the saved plan: one buy capped at $100",
      r["amount_usd"] == 100 and abs(sum(x["amount_usd"] for x in r["plan"]) - 100) < 0.05 and "최대 금액" in msg)

# out of range, unknown words, things it could not map
st = fresh()
r = draft_user_plan(st, prof, {"risk_level": 9, "style": "가치", "allowed_tokens": ["삼성전자"],
                               "unparsed": ["배당 많이 주는 걸로"], "leverage": 3}, snap, T)
asked = {a.get("field") for a in r["ask_again"]}
check("out-of-range risk is asked again, not saved", "risk_level" in asked and "risk_level" not in {c["field"] for c in r["changes"]})
check("Korean style word maps to the style", [c["after"] for c in r["changes"] if c["field"] == "style"] == ["value"])
check("a name it can't turn into a ticker is asked again", "allowed_tokens" in asked)
check("a phrase the model couldn't map is asked again", None in asked)
check("a field that doesn't exist is asked again", "leverage" in asked)
check("message tells the user what wasn't saved", "다시 물어볼게" in render_user_plan(r))

r = draft_user_plan(st, prof, {"add_tokens": ["FAKE"]}, snap, T)
check("an unknown ticker is kept but marked as no data", r["decision"] == "draft" and any("자료 없음: FAKEx" in n for n in r["notes"]))

r = draft_user_plan(st, prof, {"max_buy_usd": 20}, snap, T)
check("a max buy under the minimum order is asked again", r["decision"] == "needs_answer"
      and r["ask_again"][0]["field"] == "max_buy_usd")
check("a draft with no change leaves nothing pending", st.data["user_plan"]["pending"] is None)

r = draft_user_plan(st, prof, {"money_horizon_days": 180}, snap, T)
check("a short horizon warns that stocks won't be bought", any("이자만" in n for n in r["notes"]))

# no / discard / reset
r = user_plan_answer(st, "decline", T)
check("decline keeps the old plan", r["decision"] == "kept_old" and effective_profile(prof, st) is prof)
draft_user_plan(st, prof, {"risk_level": 2}, snap, T)
r = draft_user_plan(st, prof, {"discard": True}, snap, T)
check("discard drops the draft", r["decision"] == "discarded" and st.data["user_plan"]["pending"] is None)
draft_user_plan(st, prof, {"risk_level": 2}, snap, T); user_plan_answer(st, "approve", T)
check("saved risk level applies", effective_profile(prof, st)["preferences"]["risk_level"] == 2)
r = draft_user_plan(st, prof, {"reset": True}, snap, T)
check("reset drafts a return to profile.json", r["decision"] == "draft" and r["changes"][0]["after"] == 3)
r = user_plan_answer(st, "approve", T)
check("reset approved: back to profile.json", r["decision"] == "reset" and effective_profile(prof, st) is prof)


# over MCP an approval needs the person's own form; a client without one can't approve
class NoForm:
    client_capabilities = None


st = fresh(); draft_user_plan(st, prof, {"risk_level": 2}, snap, T)
stop = asyncio.run(confirm(NoForm(), st, "user_plan"))
check("MCP client without a confirmation form cannot approve", stop and stop["decision"] == "needs_human")

import idle_cash.agent as agent
import mcp_server
names = {t.name for t in asyncio.run(mcp_server.server.list_tools())}
check("agent: save_user_plan waits for a human", agent.GATED.get("save_user_plan") is True
      and "draft_user_plan" not in agent.GATED)
check("tool counts: agent 26, MCP 22", len(agent.TOOLS) == 26 and len(names) == 22
      and {"draft_user_plan", "answer_user_plan"} <= names)
check("profile.json file is never edited", hashlib.sha256(open(PROFILE_PATH, "rb").read()).hexdigest() == before_hash)

print("USER PLAN CHECK PASS" if not fails else f"USER PLAN CHECK FAIL {fails}")
sys.exit(1 if fails else 0)
