"""Runs the real Deep Agents graph with a scripted stand-in model (no API key, no network) to check the wiring:
the KRW check runs, the evidence-checker subagent is called through task(), propose_krw_move stops for human
approval, and the decision log gets written. The model's words are scripted; the tools and gates are real."""
import os, sys, json, tempfile
tmp = tempfile.mkdtemp()
os.environ["IDLE_CASH_AGENT_STATE"] = os.path.join(tmp, "state.json")
os.environ["IDLE_CASH_TRACE"] = os.path.join(tmp, "decisions.jsonl")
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
    call("run_krw_check", {"today": "2026-12-13"}, 1),
    call("task", {"description": "cma_note와 deposit 근거 확인", "subagent_type": "evidence-checker"}, 2),
    call("get_evidence", {"option_id": "cma_note", "today": "2026-12-13"}, 3),      # inside the subagent
    AIMessage(content="근거 보통(뉴스, 2026-12-02). 예수금 이용료는 143일 전 기사."),  # subagent answer
    call("propose_krw_move", {"summary": "CMA 발행어음형 900만원", "today": "2026-12-13"}, 4),
    AIMessage(content="모의로 옮긴 걸로 기록했어."),
])
agent = build_agent(model=Scripted(messages=script))
cfg = {"configurable": {"thread_id": "offline"}}
out = agent.invoke({"messages": [{"role": "user", "content": "놀고 있는 돈 점검해줘"}]}, cfg)
names = [getattr(m, "name", None) for m in out["messages"] if m.type == "tool"]
assert "run_krw_check" in names and "task" in names, names
assert out.get("__interrupt__"), "propose_krw_move must stop for approval"
req = out["__interrupt__"][0].value
print("interrupt:", json.dumps(req, ensure_ascii=False)[:200])
out = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), cfg)
last_tool = [m for m in out["messages"] if m.type == "tool"][-1]
assert "paper_executed" in last_tool.content, last_tool.content
rows = [json.loads(l) for l in open(os.environ["IDLE_CASH_TRACE"])]
assert [r["event"] for r in rows] == ["krw_check", "krw_answer"], rows
assert rows[0]["pick"] == "cma_note" and rows[0]["evidence"], rows[0]
print("trace:", [(r["event"], r["decision"], r["pick"]) for r in rows])
print("AGENT OFFLINE PASS")
