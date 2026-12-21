"""One chat with the Deep Agent for the local web screen (web_app.py): send a message, stop at an approval,
answer it with buttons, and keep a log in the same shape as run_agent.py. No keys here.

The approval works exactly like the terminal runner: each gated call waits for the person's answer, a no is sent
as a reject that tells the agent which decline tool to call (runner.reject_message), and only verified links reach
the screen (safety.filter_links)."""
import json, os, uuid
from datetime import datetime
from langgraph.types import Command
from .runner import requests_of, reject_message, text_of, message_log, devnet_results
from .safety import filter_links

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Plain words for what the agent did, shown beside the chat. Unknown tools show their own name.
LABELS = {
    "write_todos": "할 일 목록 세움", "task": "도움 AI에게 맡김", "get_wallet_balances": "지갑 잔액 읽음",
    "get_user_profile": "사용자 설정 읽음", "run_daily_check": "달러 코인 점검", "run_coin_check": "SOL·ETH 점검",
    "recommend_venues": "맡길 곳 추천", "compare_coin_options": "코인 맡길 곳 비교", "get_evidence": "근거 확인",
    "check_source": "출처 페이지 다시 읽음", "propose_move": "모의 실행 (승인 후)", "record_decline": "거절 기록",
    "propose_coin_move": "코인 모의 실행 (승인 후)", "record_coin_decline": "거절 기록",
    "run_invest_check": "주식 투자 점검", "screen_stocks": "주식 후보 고름", "propose_stock_plan": "모의 매수 (승인 후)",
    "record_invest_decline": "거절 기록", "list_signal_menu": "신호 지표 목록", "draft_signal_plan": "신호 기준 초안",
    "save_signal_plan": "신호 기준 저장 (승인 후)", "record_signal_decline": "거절 기록",
    "backtest_signal_plan": "과거 자료로 시험", "check_signal_alerts": "알림 점검", "draft_user_plan": "내 계획 초안",
    "save_user_plan": "내 계획 저장 (승인 후)", "build_portfolio": "나만의 ETF 구성",
    "cancel_last_move": "모의 실행 취소 (승인 후)", "cancel_coin_move": "코인 모의 실행 취소 (승인 후)",
    "cancel_stock_plan": "모의 매수 취소 (승인 후)",
}


def _step(m) -> list[dict]:
    if m.type == "ai" and getattr(m, "tool_calls", None):
        out = []
        for c in m.tool_calls:
            detail = ""
            if c["name"] == "task":
                detail = f'{c["args"].get("subagent_type", "")}: {c["args"].get("description", "")}'[:160]
            out.append({"tool": c["name"], "label": LABELS.get(c["name"], c["name"]), "detail": detail})
        return out
    return []


class Session:
    def __init__(self, agent, save_logs: bool, model_name: str, today: str | None = None):
        self.agent, self.save_logs, self.model_name, self.today = agent, save_logs, model_name, today
        self.new_thread()

    def new_thread(self):
        self.thread = str(uuid.uuid4())
        self.cfg = {"configurable": {"thread_id": self.thread}}
        self.turns, self.turn, self.pending, self.seen = [], None, [], 0
        self.started = datetime.now()
        self.last_out = None

    def _messages(self):
        return self.agent.get_state(self.cfg).values.get("messages", [])

    def send(self, text: str) -> dict:
        if self.pending:
            return {"status": "error", "error": "승인 질문에 먼저 답해 줘."}
        self.seen = len(self._messages())
        self.turn = {"user": text, "approvals": [], "final_answer": ""}
        out = self.agent.invoke({"messages": [{"role": "user", "content": text}]}, self.cfg)
        return self._after(out)

    def decide(self, answers: list[bool]) -> dict:
        if not self.pending or len(answers) != len(self.pending):
            return {"status": "error", "error": "답할 승인 질문이 없거나 답의 개수가 맞지 않아."}
        decisions = []
        for req, yes in zip(self.pending, answers):
            self.turn["approvals"].append({"tool": req["name"], "asked": json.dumps(req["args"], ensure_ascii=False)[:2000],
                                           "server_check": req.get("description", "")[:1000],
                                           "human": "approve" if yes else "reject"})
            decisions.append({"type": "approve"} if yes else {"type": "reject", "message": reject_message(req["name"])})
        self.pending = []
        out = self.agent.invoke(Command(resume={"decisions": decisions}), self.cfg)
        return self._after(out)

    def _after(self, out) -> dict:
        self.last_out = out
        new = out["messages"][self.seen:]
        self.seen = len(out["messages"])  # next time, only what happened after this
        steps = [s for m in new for s in _step(m)]
        todos = [{"content": t.get("content", ""), "status": t.get("status", "")} for t in (out.get("todos") or [])]
        if out.get("__interrupt__"):
            self.pending = requests_of(out["__interrupt__"][0])
            asks = [{"tool": r["name"], "label": LABELS.get(r["name"], r["name"]),
                     "summary": filter_links(r["args"].get("summary") or json.dumps(r["args"], ensure_ascii=False)),
                     "check": r.get("description", "")}
                    for r in self.pending]
            return {"status": "approval", "steps": steps, "todos": todos, "asks": asks}
        final = filter_links(text_of(out["messages"][-1].content))
        self.turn["final_answer"] = final
        sent = devnet_results({"messages": new})
        if sent:
            self.turn["devnet"] = sent
        self.turns.append(self.turn)
        path = self._save()
        return {"status": "done", "steps": steps, "todos": todos, "answer": final, "devnet": sent,
                "log": os.path.relpath(path, HERE) if path else None}

    def _save(self):
        """Same shape as run_agent.py, so tools/make_run_log_bundle.py can read it. Only real-model runs are saved."""
        if not self.save_logs or not self.turns:
            return None
        os.makedirs(os.path.join(HERE, "logs/real_run"), exist_ok=True)
        path = os.path.join(HERE, "logs/real_run", f"{self.started:%Y%m%d-%H%M%S}-web.json")
        msgs = self._messages()
        json.dump({"kind": "real_llm_run", "via": "web_app.py", "ran_at": datetime.now().isoformat(timespec="seconds"),
                   "today": self.today, "snapshot": os.environ.get("IDLE_CASH_SNAPSHOT", "day1"), "fresh_state": None,
                   "model": self.model_name, "langsmith_project": os.environ.get("LANGSMITH_PROJECT"),
                   "langgraph_thread": self.thread, "user_message": self.turns[0]["user"], "turns": self.turns,
                   "approvals": [x for t in self.turns for x in t["approvals"]],
                   "tool_calls": [t["name"] for m in msgs for t in (getattr(m, "tool_calls", None) or [])],
                   "final_answer": self.turns[-1]["final_answer"], "messages": [message_log(m) for m in msgs]},
                  open(path, "w"), ensure_ascii=False, indent=1)
        return path
