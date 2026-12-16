"""Checks the terminal runner used for real-model runs (idle_cash/runner.py, run_agent.py) with a scripted model:
an approval stop is asked once per gated call, y runs the paper step, n sends a reject that tells the agent which
decline tool to call, more than one gated call in one stop gets one answer each, a follow-up turn works, and the
log keeps the words but not thinking blocks. No key, no network."""
import os, sys, json, tempfile, subprocess
tmp = tempfile.mkdtemp()
os.environ["IDLE_CASH_AGENT_STATE"] = os.path.join(tmp, "state.json")
os.environ["IDLE_CASH_TRACE"] = os.path.join(tmp, "decisions.jsonl")
os.environ["IDLE_CASH_SNAPSHOT"] = "day1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from idle_cash.agent import build_agent, SYSTEM_PROMPT
from idle_cash.runner import run_turn, text_of, message_log, DECLINE

fails = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


class Scripted(GenericFakeChatModel):
    def bind_tools(self, tools, **kw):
        return self


def call(*calls, i=0):
    return AIMessage(content="", tool_calls=[{"name": n, "args": a, "id": f"c{i}-{k}", "type": "tool_call"}
                                            for k, (n, a) in enumerate(calls)])


thinking = [{"type": "thinking", "thinking": "", "signature": "SIGNATURE-SHOULD-NOT-BE-LOGGED"},
            {"type": "text", "text": "SOL은 그대로 뒀어. 아무것도 옮기지 않았어."}]
script = iter([
    # turn 1: idle SOL, the agent asks through the gate, the human says no
    call(("run_coin_check", {"today": "2026-12-12"}), i=1),
    call(("propose_coin_move", {"summary": "SOL 39.5개를 JitoSOL로 (모의)", "today": "2026-12-12"}), i=2),
    call(("record_coin_decline", {"today": "2026-12-12"}), i=3),
    AIMessage(content=thinking),
    # turn 2 (follow-up): stablecoins and stocks, two gated calls in one stop: yes to the first, no to the second
    call(("run_daily_check", {"today": "2026-12-12"}), ("run_invest_check", {"today": "2026-12-13"}), i=4),
    call(("propose_move", {"summary": "USDC 2,000개 Jupiter Lend (모의)", "today": "2026-12-12"}),
         ("propose_stock_plan", {"summary": "토큰화 주식 모의 매수", "today": "2026-12-13"}), i=5),
    call(("record_invest_decline", {"today": "2026-12-13"}), i=6),
    AIMessage(content="USDC는 모의로 옮겼고, 주식 계획은 거절해서 기록만 했어."),
])
agent = build_agent(model=Scripted(messages=script))
cfg = {"configurable": {"thread_id": "runner"}}
shown, asked = [], []
answers = iter([False, True, False])


def decide(req):
    asked.append(req["name"])
    return next(answers)


out, t1 = run_turn(agent, cfg, "SOL이랑 ETH 놀고 있는 거 점검해줘", decide, show=shown.append)
check("one approval stop for the coin move", [a["tool"] for a in t1["approvals"]] == ["propose_coin_move"])
check("the screen shows the agent's summary", "JitoSOL" in shown[0])
check("n is logged as reject", t1["approvals"][0]["human"] == "reject")
rej = [m for m in out["messages"] if m.type == "tool" and m.name == "propose_coin_move"][-1]
check("reject tells the agent which decline tool to call", "record_coin_decline" in str(rej.content))
check("nothing moved after no", "paper_executed" not in str(rej.content))
check("the decline was recorded", any(m.type == "tool" and m.name == "record_coin_decline" for m in out["messages"]))
check("final answer keeps words, drops thinking", t1["final_answer"].startswith("SOL은 그대로")
      and "SIGNATURE" not in t1["final_answer"])
check("message log drops thinking signatures",
      "SIGNATURE" not in json.dumps([message_log(m) for m in out["messages"]], ensure_ascii=False))

out, t2 = run_turn(agent, cfg, "스테이블코인이랑 주식도 봐줘", decide, show=shown.append)
check("two gated calls in one stop get one answer each", [a["tool"] for a in t2["approvals"]]
      == ["propose_move", "propose_stock_plan"] and [a["human"] for a in t2["approvals"]] == ["approve", "reject"])
moved = [m for m in out["messages"] if m.type == "tool" and m.name == "propose_move"][-1]
check("y runs the paper step", "paper_executed" in str(moved.content))
stock = [m for m in out["messages"] if m.type == "tool" and m.name == "propose_stock_plan"][-1]
check("n on the second call runs nothing", "paper_executed" not in str(stock.content)
      and "record_invest_decline" in str(stock.content))
check("every gated propose/save tool has a decline mapped", set(DECLINE) == {"propose_move", "propose_coin_move",
      "propose_stock_plan", "save_signal_plan", "save_user_plan"})
check("text_of keeps plain strings", text_of("안녕") == "안녕")
check("prompt: the gated call is the question, not a chat question", "Don't end your turn by" in SYSTEM_PROMPT
      and "approval screen is the question" in SYSTEM_PROMPT)

h = subprocess.run([sys.executable, os.path.join(ROOT, "run_agent.py"), "--help"], capture_output=True, text=True)
check("run_agent.py --help lists --fresh, --answers, --then (no key needed)",
      h.returncode == 0 and all(x in h.stdout for x in ("--fresh", "--answers", "--then")))

todo_agent = build_agent(model=Scripted(messages=iter([
    call(("write_todos", {"todos": [{"content": "지갑 점검", "status": "in_progress"}]}), i=9),
    AIMessage(content="계획 세웠어.")])))
o = todo_agent.invoke({"messages": [{"role": "user", "content": "점검해줘"}]}, {"configurable": {"thread_id": "todo"}})
todo = [m for m in o["messages"] if m.type == "tool" and m.name == "write_todos"]
check("write_todos is a real tool (the first real run got 'not a valid tool')",
      bool(todo) and "not a valid tool" not in str(todo[-1].content))
from idle_cash.evidence import _ssl_context
check("evidence fetch uses a certificate bundle (macOS python.org has none)", _ssl_context() is not None)
from idle_cash.evidence import source_url
from idle_cash.agent import _pools, _coins
_all = _pools() + _coins()["options"]
_coin_refs = {o["id"]: o["refs"][0] for o in _coins()["options"] if o.get("refs")}
check("check_source opens the coin option's own link for jitosol (not the Jito project page)",
      source_url("jitosol", 0, _all) == _coin_refs["jitosol"] and "stake-pools" in _coin_refs["jitosol"])
check("check_source opens the coin option's own link for lido_steth",
      source_url("lido_steth", 0, _all) == _coin_refs["lido_steth"])
check("a venue-only id still uses its venue link", source_url("sky_susds", 0, _all) is not None)
check("an unknown id has no link", source_url("no-such-id", 0, _all) is None)

real = os.path.join(ROOT, "logs/real_run")
before = sorted(os.listdir(real)) if os.path.isdir(real) else []
subprocess.run([sys.executable, os.path.join(ROOT, "run_replay.py")], cwd=ROOT, capture_output=True, text=True)
check("the replay test leaves real-model logs alone", (sorted(os.listdir(real)) if os.path.isdir(real) else []) == before)

print("RUN AGENT CHECK PASS" if not fails else f"RUN AGENT CHECK FAIL {fails}")
sys.exit(1 if fails else 0)
