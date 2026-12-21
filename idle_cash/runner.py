"""One conversation with the Deep Agent from a terminal: user turns, approval prompts, and a clean log.
Used by run_agent.py (real model) and tests/run_agent_check.py (scripted model). No keys here."""
import json
from langgraph.types import Command
from .safety import filter_links

# What the agent should call when the human says no at the gate, so the same thing isn't asked again.
DECLINE = {"propose_move": "record_decline", "propose_coin_move": "record_coin_decline",
           "propose_stock_plan": "record_invest_decline", "save_signal_plan": "record_signal_decline",
           "save_user_plan": 'draft_user_plan {"discard": true}'}


def text_of(content) -> str:
    """The words of a message only: thinking blocks and their signatures are left out."""
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text").strip()


def requests_of(interrupt) -> list[dict]:
    """Every gated tool call held in one approval stop (there can be more than one)."""
    v = interrupt.value if hasattr(interrupt, "value") else interrupt
    return [{"name": r["name"], "args": r.get("args", {}), "description": r.get("description", "")}
            for r in (v or {}).get("action_requests", [])]


def reject_message(name: str) -> str:
    then = DECLINE.get(name)
    return "사용자가 승인 화면에서 거절함. 실행하지 말 것." + (f" 같은 걸 다시 묻지 않게 {then} 를 호출할 것." if then else "")


def run_turn(agent, cfg, user_msg: str, decide, show=print) -> tuple[dict, dict]:
    """Send one user message; at each approval stop, ask decide(request) -> True/False per gated call."""
    out = agent.invoke({"messages": [{"role": "user", "content": user_msg}]}, cfg)
    approvals = []
    while out.get("__interrupt__"):
        decisions = []
        for req in requests_of(out["__interrupt__"][0]):
            show(f"\n[승인 필요] {req['name']}\n{req['description']}\n에이전트 설명: "
                 f"{req['args'].get('summary') or json.dumps(req['args'], ensure_ascii=False)}")
            yes = bool(decide(req))
            approvals.append({"tool": req["name"], "asked": json.dumps(req["args"], ensure_ascii=False)[:2000],
                              "server_check": req["description"][:1000], "human": "approve" if yes else "reject"})
            decisions.append({"type": "approve"} if yes else {"type": "reject", "message": reject_message(req["name"])})
        out = agent.invoke(Command(resume={"decisions": decisions}), cfg)
    final = filter_links(text_of(out["messages"][-1].content))
    turn = {"user": user_msg, "approvals": approvals, "final_answer": final}
    sent = devnet_results(out)
    for d in sent:
        show(f"\n[테스트넷 전송] tUSDC {d['amount']:,.2f}개 보냄 → {d['explorer']}" if d.get("ok")
             else f"\n[테스트넷 전송 실패] {d.get('error')} (모의 기록만 남음)")
    if sent:
        turn["devnet"] = sent
    return out, turn


def devnet_results(out) -> list[dict]:
    """Devnet transfers made in this turn (the link comes from the tool result, not from the model's words)."""
    res = []
    for m in out.get("messages", []):
        if getattr(m, "type", "") == "tool" and getattr(m, "name", "") == "propose_move":
            try:
                d = json.loads(text_of(m.content)).get("devnet")
            except (ValueError, AttributeError):
                d = None
            if d:
                res.append(d)
    return res


def message_log(m) -> dict:
    d = {"type": m.type, "content": text_of(m.content)[:20000]}
    if getattr(m, "tool_calls", None):
        d["tool_calls"] = [{"name": t["name"], "args": t["args"]} for t in m.tool_calls]
    if m.type == "tool":
        d["tool"] = getattr(m, "name", None)
    return d
