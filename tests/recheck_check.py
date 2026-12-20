"""Checks the code re-check of the model's words (idle_cash/recheck.py), with no API key:
1. figures: which numbers are checked and when a number counts as backed by data
2. a model that writes a wrong rate at the approval stop: the stop shows the server's own sentence and a failed
   re-check, and even if the person approves, nothing runs (decision hold, reason recheck_failed)
3. the same stop with a correct sentence passes and runs in paper mode"""
import os, sys, json, tempfile
tmp = tempfile.mkdtemp()
os.environ["IDLE_CASH_AGENT_STATE"] = os.path.join(tmp, "state.json")
os.environ["IDLE_CASH_TRACE"] = os.path.join(tmp, "decisions.jsonl")
os.environ["IDLE_CASH_SNAPSHOT"] = "day1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.types import Command
from idle_cash.recheck import figures, number_pool, unsupported_figures, check_gate

fails = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


# 1. figures
f = [x["text"] for x in figures("2026-12-11 기준 연 3.22%, 한 달 약 $5.36. USDC 2,000개, 경고 4개 중 1개, 7일째")]
check("figures: rate, dollars, amount checked; dates and small counts skipped", f == ["3.22%", "$5.36", "2,000"])
pool = number_pool('{"net_apy": 3.2234, "monthly_gain_usd": 5.357, "amount": 2000}')
check("rounded to what the model wrote counts as backed", unsupported_figures("연 3.22%, 한 달 $5.36, 2,000개", pool) == [])
check("a number not in the data is caught", unsupported_figures("연 4.10%", pool) == ["4.10%"])
check("one decimal written: 3.2% matches 3.2234, 3.3% does not",
      unsupported_figures("3.2%", pool) == [] and unsupported_figures("3.3%", pool) == ["3.3%"])

# 2 and 3. the gate in the real graph, scripted model
from idle_cash import agent as A


class Scripted(GenericFakeChatModel):
    def bind_tools(self, tools, **kw):
        return self


def call(name, args, i):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"r{i}", "type": "tool_call"}])


script = iter([
    call("run_daily_check", {"today": "2026-12-10"}, 1),
    call("propose_move", {"summary": "USDC 2,000개를 Jupiter Lend에 넣으면 연 9.75%야", "today": "2026-12-10"}, 2),
    # the model reads the refusal and asks again with the engine's numbers
    call("propose_move", {"summary": "USDC 2,000개를 Jupiter Lend에 넣으면 비용 빼고 연 3.22%, 한 달 약 $5.36야",
                          "today": "2026-12-10"}, 3),
    AIMessage(content="모의로 옮긴 걸로 기록했어."),
])
agent = A.build_agent(model=Scripted(messages=script))
cfg = {"configurable": {"thread_id": "recheck"}}
out = agent.invoke({"messages": [{"role": "user", "content": "놀고 있는 돈 점검해줘"}]}, cfg)
import copy
saved = copy.deepcopy(A.STATE.data)  # the saved proposal at the first stop, for the loophole checks below
ctx = A._context(out)
req = out["__interrupt__"][0].value["action_requests"][0]
check("stop shows the server's own sentence", "승인할 내용(서버 기록 기준): 스테이블코인 $2,000.00" in req["description"])
check("stop shows the failed re-check and the wrong figure",
      "재검증 실패" in req["description"] and "9.75%" in req["description"])
out = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), cfg)
tm = [m for m in out["messages"] if m.type == "tool" and m.name == "propose_move"][-1]
res = json.loads(tm.content)
check("approved anyway: nothing runs (hold, recheck_failed)",
      res["decision"] == "hold" and res["reason"] == "recheck_failed")
check("the proposal is still waiting, not executed", A.STATE.data.get("pending") is not None
      and not A.STATE.data.get("position"))
req = out["__interrupt__"][0].value["action_requests"][0]
check("corrected sentence passes the re-check", "재검증 통과" in req["description"])
out = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), cfg)
tm = [m for m in out["messages"] if m.type == "tool" and m.name == "propose_move"][-1]
check("then it runs in paper mode", json.loads(tm.content).get("decision") == "paper_executed")
rows = [json.loads(l) for l in open(os.environ["IDLE_CASH_TRACE"])]
ev = [(r["event"], r["decision"]) for r in rows]
check("trace: fail, refused, pass, executed in that order",
      [e for e in ev if e[0] in ("gate_recheck", "gate_refused", "crypto_answer")]
      == [("gate_recheck", "fail"), ("gate_refused", "hold"), ("gate_recheck", "pass"),
          ("crypto_answer", "paper_executed")])
check("check_gate with no saved proposal fails", not check_gate("propose_move", "x", {}, [])["ok"])

# loopholes found in review, now closed
coin = json.dumps(A.run_coin_check.invoke({"today": "2026-12-12"}), ensure_ascii=False)
prof = A._profile()
g = lambda text, extra=(): check_gate("propose_move", text, saved, list(ctx) + list(extra), prof)
good = "USDC 2,000개를 Jupiter Lend (Solana)에 넣으면 비용 빼고 연 3.22%, 한 달 약 $5.36야"
check("the correct sentence passes", g(good)["ok"])
check("another pool's name with its real numbers fails (destination is the pool's name, not USDC)",
      not g("USDC 2,000개를 Aave v3에 넣으면 연 3.34%야")["ok"])
check("SOL's numbers in a stablecoin sentence fail even when the SOL check ran",
      not g("USDC 2,000개를 Jupiter Lend에 넣으면 연 5.05%, 한 달 $9.47야", [("run_coin_check", coin)])["ok"])
check("a number glued to Korean text is still checked", not g("USDC 2,000개 Jupiter Lend 연7.9%야")["ok"])
check("a sentence without the amount fails", not g("Jupiter Lend에 넣으면 연 3.22%야")["ok"])
from idle_cash.recheck import check_record
fake = {"messages": [{"type": "human", "content": "점검해줘"},
                     {"type": "ai", "content": "", "tool_calls": [{"name": "propose_move", "args": {"summary": "x"}}]},
                     {"type": "tool", "tool": "propose_move",
                      "content": '{"decision": "hold", "mode": "paper", "reason": "recheck_failed"}'},
                     {"type": "ai", "content": "옮겼어"}],
        "turns": [{"approvals": [{"tool": "propose_move", "human": "approve"}]}]}
check("check_record: approved but held (not executed) is not reported as executed",
      not check_record(fake)["approval_state"][0]["ok"])
print("RECHECK CHECK PASS" if not fails else f"RECHECK CHECK FAILED: {fails}")
sys.exit(1 if fails else 0)
