"""A stand-in model for practice mode (web_app.py --demo): no API key, no network. It always does one flow, the
idle-USDC check: plan → daily check → evidence-checker subagent → gated propose_move → answer. The tools, the
subagent call and the approval gate are the real ones; only the model's choices and words are fixed. The screen
labels this mode clearly, and its runs are never saved as real-model runs."""
import json, re
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

MAIN_MARK = "write_todos with the steps below"  # a line of the main agent's system prompt (idle_cash/agent.py)


class DemoModel(BaseChatModel):
    n: int = 0
    draft: str = ""

    @property
    def _llm_type(self) -> str:
        return "idle-cash-demo"

    def bind_tools(self, tools, **kw):
        return self

    def _call(self, name, args):
        self.n += 1
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"demo{self.n}", "type": "tool_call"}])

    def _pick(self, messages):
        system = next((m.content for m in messages if m.type == "system"), "")
        system = system if isinstance(system, str) else json.dumps(system, ensure_ascii=False)
        last = messages[-1]
        human = next((m.content for m in reversed(messages) if m.type == "human"), "")
        day = re.search(r"20\d\d-\d\d-\d\d", str(human))
        today = day.group(0) if day else "2026-12-12"
        if MAIN_MARK not in system:  # inside the evidence-checker subagent
            if last.type == "human":
                return self._call("get_evidence", {"option_id": "jupiter-lend-sol-usdc", "today": today})
            ev = json.loads(last.content) if str(last.content).startswith("{") else {}
            return AIMessage(content=f"근거 {ev.get('grade', '?')} ({ev.get('as_of', '?')}). 출처: {ev.get('source', '?')}"[:300])
        if last.type == "human":
            return self._call("write_todos", {"todos": [
                {"content": "지갑에서 놀고 있는 달러 코인 찾기", "status": "in_progress"},
                {"content": "제안할 곳의 근거 확인하기", "status": "pending"},
                {"content": "사용자에게 승인 묻기", "status": "pending"}]})
        name = getattr(last, "name", "")
        if name == "write_todos":
            return self._call("run_daily_check", {"today": today})
        if name == "run_daily_check":
            res = json.loads(last.content)
            if res.get("decision") != "propose":
                return AIMessage(content=res.get("draft_message") or "오늘은 새로 할 일이 없어.")
            self.draft = res.get("draft_message", "")
            return self._call("task", {"description": "jupiter-lend-sol-usdc 근거 확인", "subagent_type": "evidence-checker"})
        if name == "task":
            return self._call("propose_move", {"summary": self.draft or "USDC 모의 실행", "today": today})
        if name == "propose_move":
            if "paper_executed" in str(last.content):
                d = (json.loads(last.content) if isinstance(last.content, str) else {}).get("devnet") or {}
                if d.get("ok"):
                    return AIMessage(content=f"승인대로 테스트넷에서 tUSDC {d['amount']:,.2f}개를 실제로 보냈어. 테스트 토큰이라 실제 돈은 아니야.")
                return AIMessage(content="모의 실행으로 기록했어. 실제 거래는 없어. 실제로 옮기려면 네 지갑에서 직접 하면 돼.")
            return self._call("record_decline", {"today": today})
        if name == "record_decline":
            return AIMessage(content="알겠어, 아무것도 옮기지 않았어. 같은 제안은 다시 묻지 않을게.")
        return AIMessage(content="연습 모드에서는 달러 코인 점검 한 가지만 돼. 실제 모델로 열면 다른 질문도 할 수 있어.")

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        return ChatResult(generations=[ChatGeneration(message=self._pick(messages))])
