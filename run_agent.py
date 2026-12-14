"""Run the Deep Agent once with a human approval prompt, and save what happened.
Keys come from a local .env file only (copy .env.example). Never paste keys into chat or commit them.
  IDLE_CASH_SNAPSHOT=day1 python run_agent.py 2026-12-10
  python run_agent.py 2026-12-12 --ask "SOL이랑 ETH 놀고 있는 거 점검해줘" --label coin
Each run is saved to logs/real_run/<time>-<label>.json (messages, tool calls, approvals). The same run is in
LangSmith under LANGSMITH_PROJECT when LANGSMITH_TRACING=true.
"""
import argparse, json, os, sys, uuid
from datetime import datetime
from dotenv import load_dotenv
load_dotenv()  # reads keys from .env on your own machine
from langgraph.types import Command
from idle_cash.agent import build_agent
from idle_cash.safety import filter_links

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("today", nargs="?")
ap.add_argument("--ask", help="what to ask the agent (default: check idle stablecoins)")
ap.add_argument("--label", default="crypto", help="short name for the saved log file")
a = ap.parse_args()

today = a.today
msg = a.ask or f"오늘({today or 'today'}) 코인 지갑에 놀고 있는 돈 점검해줘. 제안이 있으면 근거 확인하고 모의 실행까지 진행해."
if today and a.ask:
    msg = f"(오늘 날짜: {today}) {msg}"
agent = build_agent()
thread = str(uuid.uuid4())
cfg = {"configurable": {"thread_id": thread}}
approvals = []
out = agent.invoke({"messages": [{"role": "user", "content": msg}]}, cfg)
while out.get("__interrupt__"):
    print("\n[승인 필요]", out["__interrupt__"][0].value)
    yes = input("모의 실행할까? (y/n) ").strip().lower() == "y"
    approvals.append({"asked": str(out["__interrupt__"][0].value)[:2000], "human": "approve" if yes else "reject"})
    decision = {"type": "approve"} if yes else {"type": "reject", "message": "사용자가 거절함. record_decline 호출할 것."}
    out = agent.invoke(Command(resume={"decisions": [decision]}), cfg)
final = filter_links(out["messages"][-1].content if isinstance(out["messages"][-1].content, str)
                     else json.dumps(out["messages"][-1].content, ensure_ascii=False))
print("\n" + final)  # only verified addresses reach the user


def _msg(m):
    d = {"type": m.type, "content": m.content if isinstance(m.content, str) else json.dumps(m.content, ensure_ascii=False)}
    d["content"] = d["content"][:6000]
    if getattr(m, "tool_calls", None):
        d["tool_calls"] = [{"name": t["name"], "args": t["args"]} for t in m.tool_calls]
    if m.type == "tool":
        d["tool"] = getattr(m, "name", None)
    return d


os.makedirs(os.path.join(HERE, "logs/real_run"), exist_ok=True)
path = os.path.join(HERE, "logs/real_run", f"{datetime.now():%Y%m%d-%H%M%S}-{a.label}.json")
json.dump({"kind": "real_llm_run", "ran_at": datetime.now().isoformat(timespec="seconds"), "today": today,
           "snapshot": os.environ.get("IDLE_CASH_SNAPSHOT", "day1"), "langsmith_project": os.environ.get("LANGSMITH_PROJECT"),
           "langgraph_thread": thread, "user_message": msg, "approvals": approvals,
           "tool_calls": [t["name"] for m in out["messages"] for t in (getattr(m, "tool_calls", None) or [])],
           "final_answer": final, "messages": [_msg(m) for m in out["messages"]]},
          open(path, "w"), ensure_ascii=False, indent=1)
print(f"\n기록 저장: {os.path.relpath(path, HERE)}")
