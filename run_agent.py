"""Run the Deep Agent once with a human approval prompt.
Keys come from a local .env file only (copy .env.example). Never paste keys into chat or commit them.
  IDLE_CASH_SNAPSHOT=day1 python run_agent.py 2026-12-10
"""
import sys, uuid
from dotenv import load_dotenv
load_dotenv()  # reads keys from .env on your own machine
from langgraph.types import Command
from idle_cash.agent import build_agent

today = sys.argv[1] if len(sys.argv) > 1 else None
agent = build_agent()
cfg = {"configurable": {"thread_id": str(uuid.uuid4())}}
msg = f"오늘({today or 'today'}) 코인 지갑이랑 증권계좌 예수금에 놀고 있는 돈 점검해줘. 제안이 있으면 근거 확인하고 모의 실행까지 진행해."
out = agent.invoke({"messages": [{"role": "user", "content": msg}]}, cfg)
while out.get("__interrupt__"):
    print("\n[승인 필요]", out["__interrupt__"][0].value)
    yes = input("모의 실행할까? (y/n) ").strip().lower() == "y"
    decision = {"type": "approve"} if yes else {"type": "reject", "message": "사용자가 거절함. 거절한 제안의 종류(crypto 또는 krw)로 record_decline 호출할 것."}
    out = agent.invoke(Command(resume={"decisions": [decision]}), cfg)
print("\n" + out["messages"][-1].content)
