"""Run the Deep Agent with a real model, with human approval prompts, and save what happened.
Keys come from a local .env file only (copy .env.example). Never paste keys into chat or commit them.
  IDLE_CASH_SNAPSHOT=day1 python run_agent.py 2026-12-12 --fresh --label act
  python run_agent.py 2026-12-12 --fresh --ask "SOL이랑 ETH 놀고 있는 거 점검해줘" --answers n --label coin-reject
  python run_agent.py 2026-12-13 --fresh --ask "경기침체 경고 신호 기준 같이 정하자" \
      --then "경기침체 경계형 묶음 그대로 저장해줘" --answers n --label signal-reject
Approval prompts: --answers "y,n" answers them in order; without it you type y/n.
Follow-up turns: each --then is sent as your next message; with --chat you keep typing after that (empty line
ends). If --answers runs out, any further approval stop is answered no. --fresh starts from an empty state file, so earlier runs don't leave proposals waiting.
Each run is saved to logs/real_run/<time>-<label>.json. The same run is in LangSmith under LANGSMITH_PROJECT
when LANGSMITH_TRACING=true.
"""
import argparse, json, os, sys, uuid
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("today", nargs="?")
ap.add_argument("--ask", help="what to ask the agent (default: check idle coins and act on a proposal)")
ap.add_argument("--then", action="append", default=[], help="your next message after the answer (repeatable)")
ap.add_argument("--answers", default="", help='approval answers in order, e.g. "y" or "y,n"')
ap.add_argument("--fresh", action="store_true", help="start from an empty state file")
ap.add_argument("--chat", action="store_true", help="after the last answer, keep typing more messages (empty line ends)")
ap.add_argument("--label", default="crypto", help="short name for the saved log file")
a = ap.parse_args()

from dotenv import load_dotenv
load_dotenv()  # reads keys from .env on your own machine
state_path = os.environ.get("IDLE_CASH_AGENT_STATE", os.path.join(HERE, "memory/agent_state.json"))
if a.fresh and os.path.exists(state_path):
    os.remove(state_path)  # before the agent module loads the state
from idle_cash.agent import build_agent
from idle_cash.runner import run_turn, message_log

today = a.today
msg = a.ask or f"오늘({today or 'today'}) 코인 지갑에 놀고 있는 돈 점검해줘. 제안이 있으면 근거 확인하고 모의 실행까지 진행해."
if today and a.ask:
    msg = f"(오늘 날짜: {today}) {msg}"
answers = [x.strip().lower() for x in a.answers.split(",") if x.strip()]
scripted = bool(answers)


def decide(req):
    if answers:
        ans = answers.pop(0)
        print(f"모의 실행할까? (y/n) {ans}   (--answers)")
        return ans == "y"
    if scripted:  # more approval stops than answers given: say no rather than wait for a keyboard
        print("모의 실행할까? (y/n) n   (--answers를 다 써서 거절로 처리)")
        return False
    try:
        return input("모의 실행할까? (y/n) ").strip().lower() == "y"
    except EOFError:
        print("(입력 없음: 거절로 처리)")
        return False


agent = build_agent()
thread = str(uuid.uuid4())
cfg = {"configurable": {"thread_id": thread}}
turns, out = [], None
queue = [msg] + a.then
while queue:
    text = queue.pop(0)
    print(f"\n> {text}")
    out, turn = run_turn(agent, cfg, text, decide)
    turns.append(turn)
    print("\n" + turn["final_answer"])  # only verified addresses reach the user
    if not queue and a.chat:
        nxt = input("\n이어서 할 말 (엔터 = 끝) ").strip()
        if nxt:
            queue.append(nxt)

os.makedirs(os.path.join(HERE, "logs/real_run"), exist_ok=True)
path = os.path.join(HERE, "logs/real_run", f"{datetime.now():%Y%m%d-%H%M%S}-{a.label}.json")
json.dump({"kind": "real_llm_run", "ran_at": datetime.now().isoformat(timespec="seconds"), "today": today,
           "snapshot": os.environ.get("IDLE_CASH_SNAPSHOT", "day1"), "fresh_state": a.fresh,
           "model": os.environ.get("IDLE_CASH_MODEL", "default"),
           "langsmith_project": os.environ.get("LANGSMITH_PROJECT"), "langgraph_thread": thread,
           "user_message": msg, "turns": turns,
           "approvals": [x for t in turns for x in t["approvals"]],
           "tool_calls": [t["name"] for m in out["messages"] for t in (getattr(m, "tool_calls", None) or [])],
           "final_answer": turns[-1]["final_answer"], "messages": [message_log(m) for m in out["messages"]]},
          open(path, "w"), ensure_ascii=False, indent=1)
print(f"\n기록 저장: {os.path.relpath(path, HERE)}")
