"""Runs the real Deep Agents graph with a scripted stand-in model (no API key, no network) to check the wiring:
the daily check runs, the evidence-checker subagent is called through task(), propose_move stops for human
approval, and the decision log gets written. The model's words are scripted; the tools and gates are real."""
import os, sys, json, tempfile
tmp = tempfile.mkdtemp()
os.environ["IDLE_CASH_AGENT_STATE"] = os.path.join(tmp, "state.json")
os.environ["IDLE_CASH_TRACE"] = os.path.join(tmp, "decisions.jsonl")
os.environ["IDLE_CASH_SNAPSHOT"] = "day1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.types import Command
from idle_cash.agent import build_agent


class Scripted(GenericFakeChatModel):
    def bind_tools(self, tools, **kw):
        return self


def call(name, args, i):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"c{i}", "type": "tool_call"}])


script = iter([
    call("run_daily_check", {"today": "2026-12-10"}, 1),
    call("task", {"description": "jupiter-lend-sol-usdc 근거 확인", "subagent_type": "evidence-checker"}, 2),
    call("get_evidence", {"option_id": "jupiter-lend-sol-usdc", "today": "2026-12-10"}, 3),  # inside the subagent
    AIMessage(content="근거 강함(2026-12-11). 수수료·페그는 가정."),                        # subagent answer
    call("propose_move", {"summary": "USDC 2,000개 Jupiter Lend", "today": "2026-12-10"}, 4),
    AIMessage(content="모의로 옮긴 걸로 기록했어."),
    # second turn: idle SOL
    call("run_coin_check", {"today": "2026-12-12"}, 5),
    call("task", {"description": "jitosol 근거 확인", "subagent_type": "evidence-checker"}, 6),
    call("get_evidence", {"option_id": "jitosol", "today": "2026-12-12"}, 7),
    AIMessage(content="근거 강함(2026-12-12, solanacompass)."),
    call("propose_coin_move", {"summary": "SOL 39.5개 JitoSOL", "today": "2026-12-12"}, 8),
    AIMessage(content="SOL도 모의로 JitoSOL에 넣었어."),
    # third turn: invest or keep parking
    call("run_invest_check", {"today": "2026-12-13"}, 9),
    call("task", {"description": "모멘텀 후보 전망", "subagent_type": "market-analyst"}, 10),
    call("get_evidence", {"option_id": "macro", "today": "2026-12-13"}, 11),
    call("screen_stocks", {"style": "momentum", "today": "2026-12-13"}, 12),
    AIMessage(content="경고 2개(200일선 아래, VIX 26.23)라 속도만 절반. 강한 섹터 에너지·헬스케어. SPY가 200일선 위로 오면 전부."),
    call("propose_stock_plan", {"summary": "$460: SPYx $230, MRKx $77, LLYx $77, KOx $77", "today": "2026-12-13"}, 13),
    AIMessage(content="모의 매수로 기록했어."),
    # fourth turn: set warning/entry signals ahead of time
    call("list_signal_menu", {}, 14),
    call("draft_signal_plan", {"request": {"preset": "trend", "remove": ["spx_mom12_1"], "add": ["sahm"],
                                           "overrides": {"vix": {"warn": {"op": ">", "value": 30}}}},
                               "today": "2026-12-13"}, 15),
    call("save_signal_plan", {"today": "2026-12-13"}, 16),
    AIMessage(content="'추세 추종형' 기준을 저장했어."),
    # fifth turn: how would the saved plan have done in the past
    call("backtest_signal_plan", {"which": "saved", "today": "2026-12-13"}, 17),
    AIMessage(content="1990년부터 돌려봤어. 검증 기간 결과도 같이 볼게."),
    # sixth turn: would an alert have come at the end of 2007-11?
    call("check_signal_alerts", {"as_of": "2007-11-30", "today": "2026-12-13"}, 18),
    AIMessage(content="그때였다면 경고 알림이 갔을 거야. 사고팔지는 네가 정해."),
    # seventh turn: the user rejects at the gate, so nothing is saved
    call("draft_signal_plan", {"request": {"preset": "trend", "overrides": {"vix": {"warn": {"op": ">", "value": 35}}}},
                               "today": "2026-12-13"}, 19),
    call("save_signal_plan", {"today": "2026-12-13"}, 20),
    AIMessage(content="알겠어, 저장 안 했어. 전에 저장한 기준 그대로 쓸게."),
    # eighth turn: the user's own plan in plain words
    call("draft_user_plan", {"request": {"money_horizon_days": 730, "risk_level": 3,
                                         "allowed_tokens": ["SPY", "AAPL", "NVDA", "KO"], "max_buy_usd": 100},
                             "today": "2026-12-13"}, 21),
    call("save_user_plan", {"today": "2026-12-13"}, 22),
    AIMessage(content="네 계획 저장했어. 다음 점검부터 이 기준으로 볼게."),
    # ninth turn: "my own ETF" with too little said: the agent asks before building
    call("build_portfolio", {"request": {"sectors": ["Technology"]}, "today": "2026-12-13"}, 23),
    AIMessage(content="짜기 전에 두 가지만 알려 줘. 과거에 가장 크게 떨어졌을 때 몇 %까지 버틸 수 있어? 제일 중요한 게 뭐야?"),
])
agent = build_agent(model=Scripted(messages=script))
cfg = {"configurable": {"thread_id": "offline"}}
TURNS = []  # what each call did, written to traces/agent_offline.json for the run-log bundle
_invoke = agent.invoke


def logged_invoke(inp, cfg):
    seen = len(_invoke.__self__.get_state(cfg).values.get("messages", [])) if TURNS else 0
    out = _invoke(inp, cfg)
    new = out["messages"][seen:]
    turn = {"input": ("resume: " + json.dumps(inp.resume, ensure_ascii=False)) if isinstance(inp, Command)
            else inp["messages"][0]["content"], "steps": []}
    for m in new:
        if m.type == "ai" and m.tool_calls:
            turn["steps"] += [{"call": c["name"], "args": c["args"]} for c in m.tool_calls]
        elif m.type == "tool":
            try:
                dec = json.loads(m.content).get("decision")
            except (ValueError, AttributeError):
                dec = None
            turn["steps"].append({"result_of": m.name, "decision": dec, "content": str(m.content)[:240]})
        elif m.type == "ai" and m.content:
            turn["steps"].append({"agent_says": m.content})
    if out.get("__interrupt__"):
        reqs = out["__interrupt__"][0].value["action_requests"]
        turn["stopped_for_approval"] = [{"tool": r["name"], "args": r["args"]} for r in reqs]
    TURNS.append(turn)
    return out


agent.invoke = logged_invoke
out = agent.invoke({"messages": [{"role": "user", "content": "놀고 있는 돈 점검해줘"}]}, cfg)
names = [getattr(m, "name", None) for m in out["messages"] if m.type == "tool"]
assert "run_daily_check" in names and "task" in names, names
assert out.get("__interrupt__"), "propose_move must stop for approval"
req = out["__interrupt__"][0].value
print("interrupt:", json.dumps(req, ensure_ascii=False)[:200])
out = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), cfg)
last_tool = [m for m in out["messages"] if m.type == "tool"][-1]
assert "paper_executed" in last_tool.content, last_tool.content
out = agent.invoke({"messages": [{"role": "user", "content": "SOL이랑 ETH도 봐줘"}]}, cfg)
assert out.get("__interrupt__"), "propose_coin_move must stop for approval"
assert [m for m in out["messages"] if m.type == "tool" and m.name == "task"][-1], "evidence-checker not called"
from idle_cash.agent import get_evidence  # the same tool the subagent called, checked directly
ev = get_evidence.invoke({"option_id": "jitosol", "today": "2026-12-12"})
assert "solanacompass" in ev["source"] and ev["grade"] == "강함", ev
out = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), cfg)
last_tool = [m for m in out["messages"] if m.type == "tool"][-1]
assert "paper_executed" in last_tool.content and "jitosol" in last_tool.content, last_tool.content
out = agent.invoke({"messages": [{"role": "user", "content": "남는 현금 주식으로 돌릴 때야?"}]}, cfg)
assert out.get("__interrupt__"), "propose_stock_plan must stop for approval"
tools_run = [m.name for m in out["messages"] if m.type == "tool"]
assert "run_invest_check" in tools_run and tools_run[-1] == "task", tools_run
out = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), cfg)
last_tool = [m for m in out["messages"] if m.type == "tool"][-1]
assert "paper_executed" in last_tool.content and "MRKx" in last_tool.content, last_tool.content
out = agent.invoke({"messages": [{"role": "user", "content": "들어갈 타이밍 신호를 미리 정하자. VIX 경고는 30으로"}]}, cfg)
assert out.get("__interrupt__"), "save_signal_plan must stop for approval"
draft = [m for m in out["messages"] if m.type == "tool" and m.name == "draft_signal_plan"][-1]
assert '"decision": "draft"' in draft.content and "삼의 법칙" in draft.content, draft.content[:300]
out = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), cfg)
last_tool = [m for m in out["messages"] if m.type == "tool"][-1]
assert '"decision": "saved"' in last_tool.content, last_tool.content[:300]
out = agent.invoke({"messages": [{"role": "user", "content": "저장한 기준으로 과거에 어땠는지 돌려줘"}]}, cfg)
assert not out.get("__interrupt__"), "a backtest changes nothing and needs no approval"
bt = [m for m in out["messages"] if m.type == "tool" and m.name == "backtest_signal_plan"][-1]
assert '"decision": "done"' in bt.content and "검증 기간" in bt.content and '"which": "saved"' in bt.content, bt.content[:300]
out = agent.invoke({"messages": [{"role": "user", "content": "2007년 11월 말이었으면 알림 왔어?"}]}, cfg)
assert not out.get("__interrupt__"), "an alert changes nothing and needs no approval"
al = [m for m in out["messages"] if m.type == "tool" and m.name == "check_signal_alerts"][-1]
assert '"decision": "warn"' in al.content and "네가 정해" in al.content, al.content[:300]
out = agent.invoke({"messages": [{"role": "user", "content": "VIX 경고를 35로 바꾼 안도 보여줘"}]}, cfg)
assert out.get("__interrupt__"), "save_signal_plan must stop for approval"
out = agent.invoke(Command(resume={"decisions": [{"type": "reject", "message": "아니, 저장하지 마"}]}), cfg)
assert not [m for m in out["messages"] if m.type == "tool" and m.name == "save_signal_plan"
            and '"decision": "saved"' in m.content and "35" in m.content], "a rejected save must not run"
out = agent.invoke({"messages": [{"role": "user", "content": "2년은 안 쓸 돈이고 위험은 중간, S&P500이랑 애플·엔비디아·코카콜라만, 한 번에 100달러 넘게는 사지 마"}]}, cfg)
assert out.get("__interrupt__"), "save_user_plan must stop for approval"
up = [m for m in out["messages"] if m.type == "tool" and m.name == "draft_user_plan"][-1]
assert '"decision": "draft"' in up.content and "한 번에 살 최대 금액" in up.content, up.content[:300]
from idle_cash.agent import _profile
assert _profile()["invest_preferences"].get("max_buy_usd") is None, "nothing changes before approval"
out = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), cfg)
last_tool = [m for m in out["messages"] if m.type == "tool"][-1]
assert '"decision": "saved"' in last_tool.content, last_tool.content[:300]
ip = _profile()["invest_preferences"]
assert ip["max_buy_usd"] == 100 and ip["allowed_tokens"] == ["SPYx", "AAPLx", "NVDAx", "KOx"], ip
out = agent.invoke({"messages": [{"role": "user", "content": "기술주 위주로 나만의 ETF 만들어 줘"}]}, cfg)
assert not out.get("__interrupt__"), "building a portfolio saves nothing and needs no approval"
pb = [m for m in out["messages"] if m.type == "tool" and m.name == "build_portfolio"][-1]
assert '"decision": "need_info"' in pb.content and "버틸 수 있어" in pb.content, pb.content[:300]
from idle_cash.state import State
saved = State(os.environ["IDLE_CASH_AGENT_STATE"]).data["signals"]["plan"]
vix = [i for i in saved["items"] if i["id"] == "vix"][0]
assert vix["warn"]["value"] == 30, vix  # still the plan the user approved earlier
all_rows = [json.loads(l) for l in open(os.environ["IDLE_CASH_TRACE"])]
gates = [r for r in all_rows if r["event"] == "gate_recheck"]
rows = [r for r in all_rows if r["event"] != "gate_recheck"]
# every approval stop got one code re-check, built from the server's saved proposal, and all passed
assert [g["inputs"]["tool"] for g in gates] == ["propose_move", "propose_coin_move", "propose_stock_plan",
                                                 "save_signal_plan", "save_signal_plan", "save_user_plan"], gates
assert all(g["decision"] == "pass" and g["evidence"][0]["server_text"] for g in gates), gates
assert [r["event"] for r in rows] == ["crypto_check", "crypto_answer", "coin_check", "coin_answer",
                                      "invest_check", "invest_answer", "signal_draft", "signal_answer", "signal_backtest", "signal_alert", "signal_draft",
                                      "user_plan_draft", "user_plan_answer", "portfolio_build"], rows
assert rows[4]["decision"] == "propose" and rows[4]["evidence"][0]["macro_on"] == ["trend", "vix"], rows[4]
assert rows[2]["decision"] == "propose" and rows[2]["pick"] == "jitosol" and rows[2]["evidence"], rows[2]
assert rows[0]["decision"] == "propose" and rows[0]["pick"], rows[0]
print("trace:", [(r["event"], r["decision"], r["pick"]) for r in rows])
os.makedirs(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "traces"), exist_ok=True)
json.dump({"note": "Real Deep Agents graph, real tools and approval gates; the model's words are scripted (no API key).",
           "turns": TURNS, "decision_log": all_rows},
          open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "traces", "agent_offline.json"), "w"),
          indent=2, ensure_ascii=False)
print("AGENT OFFLINE PASS")
