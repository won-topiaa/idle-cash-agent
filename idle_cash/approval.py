"""Human confirmation for approvals that come in over MCP.

The model can call any tool, so a model that was tricked (for example by text on a web page) could call
answer_proposal('approve') by itself. Over MCP an approval therefore goes through elicitation: the server asks
the person directly in the client's own form, and the text in that form is built here from the server's saved
state, never from words the model wrote. A client that cannot show such a form cannot approve at all; the
person approves in the terminal agent (run_agent.py) instead, where LangGraph stops and asks them.
"""
from pydantic import BaseModel, Field


class Confirm(BaseModel):
    approve: bool = Field(default=False, description="체크하면 이 모의 실행을 승인합니다 (실제 거래 아님)")


def _usd(x) -> str:
    try:
        return f"${float(x):,.2f}"
    except (TypeError, ValueError):
        return str(x)


def pending_summary(state, kind: str) -> str | None:
    """What the person is approving, from saved state only. None when nothing waits for an answer."""
    d = state.data
    if kind == "crypto":
        p = d.get("pending")
        if not p:
            return None
        to = p.get("to") or {}
        return (f"스테이블코인 {_usd(p.get('amount'))} ({p.get('asset')}, {p.get('from_chain') or '-'})를 "
                f"{to.get('project')} {to.get('symbol')} ({to.get('chain')})로 옮기는 모의 실행")
    if kind == "coin":
        p = (d.get("coins") or {}).get("pending")
        if not p:
            return None
        return f"{p.get('coin')} {p.get('amount')}개를 {p.get('name')}에 두는 모의 실행"
    if kind == "invest":
        p = (d.get("stocks") or {}).get("pending")
        if not p:
            return None
        parts = ", ".join(f"{x['token']} {_usd(x['amount_usd'])}" for x in p.get("plan", []))
        return f"토큰화 주식 모의 매수 {_usd(p.get('amount_usd'))}: {parts}"
    if kind == "signal":
        p = (d.get("signals") or {}).get("pending")
        if not p:
            return None
        items = p.get("items") or []
        names = ", ".join(str(i.get("name", i.get("id"))) for i in items[:6])
        return f"경고·진입 신호 계획 저장 ({len(items)}개 지표: {names})"
    if kind == "user_plan":
        p = (d.get("user_plan") or {}).get("pending")
        if not p:
            return None
        from .user_plan import _fmt
        parts = "; ".join(f"{c['label']} {_fmt(c['field'], c['before'])} → {_fmt(c['field'], c['after'])}"
                          for c in p.get("changes", [])[:8])
        return f"내 투자 계획 저장 ({parts}). 저장하면 다음 점검부터 이 기준으로 판단"
    raise ValueError(kind)


def can_elicit(ctx) -> bool:
    caps = getattr(ctx, "client_capabilities", None)
    return bool(caps and getattr(caps, "elicitation", None))


NO_FORM = {"decision": "needs_human",
           "message": ("이 앱은 사람에게 직접 묻는 확인창(MCP elicitation)을 지원하지 않아서 승인을 막았어요. "
                       "승인은 확인창을 지원하는 앱이나 터미널 에이전트(python run_agent.py)에서 해 주세요. "
                       "거절과 취소는 여기서도 됩니다.")}


async def confirm(ctx, state, kind: str) -> dict | None:
    """Ask the person. Returns None when they approved, otherwise a result dict that says why not."""
    summary = pending_summary(state, kind)
    if summary is None:
        return {"decision": "nothing_pending", "message": "답을 기다리는 제안이 없어요."}
    if not can_elicit(ctx):
        return dict(NO_FORM)
    res = await ctx.elicit(f"승인할까요? {summary}. 실제 돈은 움직이지 않습니다.", Confirm)
    if res.action == "accept" and getattr(res.data, "approve", False):
        return None
    why = {"accept": "확인창에서 승인 체크를 하지 않음", "decline": "확인창에서 거절함", "cancel": "확인창을 닫음"}
    return {"decision": "not_approved", "message": f"승인되지 않았어요 ({why.get(res.action, res.action)}). 제안은 그대로 남아 있어요."}
