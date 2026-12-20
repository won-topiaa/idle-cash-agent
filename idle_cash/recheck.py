"""Code re-check of what the model wrote, once, before it counts.

The engine decides and the model only explains, but the model's words are what the person reads at the
approval stop and in the final answer. This module checks those words against data, with no model:

1. Numbers: every figure the model wrote (a rate, a dollar amount, a decimal or a number of 100 or more) must
   appear in the saved proposal, in a tool result of the same kind of check in this run (a stablecoin sentence
   may not borrow SOL's numbers), in a subagent's answer, in the user's profile or in the user's own message.
   Rounding to the number of decimals the model wrote is allowed; anything else is "unsupported".
   Plain whole numbers under 100 with no % or $ (counts like "4개 중 1개", day counts) and dates are not checked.
   Limits: a figure that exists in that evidence passes even if it describes another option; the sign of an
   unsigned figure is not checked; the meaning of the sentence is not judged.
2. Target: at an approval stop, the pool's or option's own name (not just the asset symbol) and the amount of
   the engine's saved proposal must appear in the sentence; for a stock plan, every token in the plan.
3. Approval state: an approved gated call must have run and returned a paper result; a rejected one must not
   have run, and the matching decline tool must have been called so the same thing is not asked again.

check_gate() runs live at each approval stop (its result goes into the approval text and into the gated tool,
which refuses to run when the check failed). check_record() runs the same checks on a saved run log, which
is how replay.py re-checks the recorded real-model runs without an API key.
"""
from __future__ import annotations
import json
import re

_DATE = re.compile(r"\b(19|20)\d{2}-\d{2}(-\d{2})?\b|\b(19|20)\d{2}년\b|\b\d{1,2}월\b|\b\d{1,2}일\b")
_NUM = re.compile(r"(?<![0-9A-Za-z_.])(\$)?(-?\d[\d,]*(?:\.\d+)?)(\s?%p|%)?")
# What a declined gated call should be followed by (same table as runner.DECLINE, kept here to stay import-light).
DECLINE_TOOL = {"propose_move": "record_decline", "propose_coin_move": "record_coin_decline",
                "propose_stock_plan": "record_invest_decline", "save_signal_plan": "record_signal_decline",
                "save_user_plan": "draft_user_plan"}
GATED = set(DECLINE_TOOL) | {"cancel_last_move", "cancel_coin_move", "cancel_stock_plan"}
# Tool results that may back the figures in each approval sentence. Numbers from another domain (for example
# SOL's rate in a stablecoin sentence) do not count. Subagent answers (task) and the user's own words do.
EVIDENCE_TOOLS = {
    "propose_move": {"run_daily_check", "get_evidence", "check_source", "explain_why_not", "rank_yield_pools",
                     "recommend_venues", "get_user_profile", "task"},
    "propose_coin_move": {"run_coin_check", "compare_coin_options", "get_evidence", "check_source", "get_user_profile",
                          "task"},
    "propose_stock_plan": {"run_invest_check", "screen_stocks", "get_evidence", "get_user_profile", "task"},
}
OK_AFTER_APPROVE = {"paper_executed", "saved", "paper_cancelled"}


def figures(text: str) -> list[dict]:
    """Figures in a piece of model text that should be backed by data."""
    text = _DATE.sub(" ", text or "")
    out = []
    for m in _NUM.finditer(text):
        dollar, raw, pct = m.group(1), m.group(2), m.group(3)
        if raw.startswith("-") and not (dollar or pct):
            continue
        clean = raw.replace(",", "")
        try:
            v = float(clean)
        except ValueError:
            continue
        decimals = len(clean.split(".")[1]) if "." in clean else 0
        if not (dollar or pct or decimals or "," in raw or abs(v) >= 100):
            continue  # small counts: "4개 중 1개", "7번", "3일"
        out.append({"text": m.group(0).strip(), "value": v, "decimals": decimals})
    return out


def number_pool(*sources) -> list[float]:
    """Every number found in tool results, settings or the user's message (as text or nested JSON)."""
    pool: list[float] = []

    def walk(x):
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, (int, float)):
            pool.append(float(x))
        elif isinstance(x, str):
            try:
                walk(json.loads(x))
                return
            except (ValueError, TypeError):
                pass
            for m in _NUM.finditer(x):
                try:
                    pool.append(float(m.group(2).replace(",", "")))
                except ValueError:
                    pass
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)

    for s in sources:
        walk(s)
    # fractions written as percent (0.5 -> 50%) and negatives written without the sign
    return pool + [p * 100 for p in pool if 0 < abs(p) < 1] + [abs(p) for p in pool if p < 0]


def supported(fig: dict, pool: list[float]) -> bool:
    v, d = fig["value"], fig["decimals"]
    tol = 0.5 * 10 ** (-d) + 1e-9
    return any(abs(abs(p) - abs(v)) <= tol for p in pool)


def unsupported_figures(text: str, pool: list[float]) -> list[str]:
    return [f["text"] for f in figures(text) if not supported(f, pool)]


# ---------- the engine's saved proposal, per gated tool ----------
def _pending(state_data: dict, tool: str) -> dict | None:
    if tool == "propose_move":
        return state_data.get("pending")
    if tool == "propose_coin_move":
        return (state_data.get("coins") or {}).get("pending")
    if tool == "propose_stock_plan":
        return (state_data.get("stocks") or {}).get("pending")
    if tool == "save_signal_plan":
        return (state_data.get("signals") or {}).get("pending")
    if tool == "save_user_plan":
        return (state_data.get("user_plan") or {}).get("pending")
    return None


def _target_names(tool: str, p: dict) -> list[str]:
    """Names that must appear in the approval text for this proposal (any one of each group)."""
    if tool == "propose_move":
        to = p.get("to") or {}
        return [n.split(" (")[0] for n in (to.get("project"), to.get("symbol")) if n]  # "Jupiter Lend (Solana)"
    if tool == "propose_coin_move":
        name = p.get("name") or (p.get("pick") or {}).get("name") or ""
        return [name.split(" (")[0]] if name else []
    if tool == "propose_stock_plan":
        return [x["token"] for x in p.get("plan", []) if x.get("token")]
    return []


def _norm(s: str) -> str:
    return re.sub(r"[\s\-_()]", "", (s or "").lower())


def all_numbers(text: str) -> list[float]:
    out = []
    for m in _NUM.finditer(_DATE.sub(" ", text or "")):
        try:
            out.append(float(m.group(2).replace(",", "")))
        except ValueError:
            pass
    return out


def _evidence(tool: str, context: list) -> list:
    """context: (source, text) pairs; source is a tool name or "human". Keep what may back this tool's sentence."""
    allowed = EVIDENCE_TOOLS.get(tool)
    out = []
    for item in context:
        src, text = item if isinstance(item, (tuple, list)) else ("human", item)
        if src == "human" or allowed is None or src in allowed:
            out.append(text)
    return out


def check_gate(tool: str, summary: str, state_data: dict, context: list, profile: dict | None = None) -> dict:
    """Re-check one approval stop. context: (source, text) pairs seen so far in this run (tool results, user)."""
    res = {"tool": tool, "ok": True, "problems": []}
    if tool not in GATED or tool.startswith("cancel_"):
        return res
    p = _pending(state_data, tool)
    if not p:
        res["ok"] = False
        res["problems"].append("저장된 제안이 없음: 승인할 대상이 서버에 없음")
        return res
    if tool not in EVIDENCE_TOOLS:  # signal and plan saves carry no sentence; the stop shows the server text
        return res
    pool = number_pool(p, _evidence(tool, context), profile or {})
    bad = unsupported_figures(summary, pool)
    if bad:
        res["ok"] = False
        res["problems"].append("근거 없는 숫자: " + ", ".join(bad))
    names = _target_names(tool, p)
    s = _norm(summary)
    if tool == "propose_stock_plan":
        missing = [n for n in names if _norm(n) not in s]
        if missing:
            res["ok"] = False
            res["problems"].append("저장된 계획과 다른 종목: " + ", ".join(missing) + " 빠짐")
    elif names and _norm(names[0]) not in s:  # the pool's own name (project), not just the asset symbol
        res["ok"] = False
        res["problems"].append(f"저장된 제안의 행선지({names[0]})가 승인 문장에 없음")
    amt = p.get("amount_usd") if tool == "propose_stock_plan" else p.get("amount")
    if isinstance(amt, (int, float)) and amt:
        if not any(abs(v - amt) <= 0.5 for v in all_numbers(summary)):
            res["ok"] = False
            res["problems"].append(f"저장된 제안의 금액({amt:,.2f})이 승인 문장에 없음")
    return res


# ---------- a saved run (logs/real_run/*.json or a replay) ----------
def _decision(text: str):
    try:
        return json.loads(text).get("decision")
    except (ValueError, AttributeError):
        return None


def check_record(rec: dict, profile: dict | None = None) -> dict:
    """Re-check a saved run: figures in every approval text and in each final answer, plus approval state."""
    msgs = rec.get("messages", [])
    context: list = []
    findings = []
    calls = []  # (index, tool name) in order
    checked = 0
    for i, m in enumerate(msgs):
        if m["type"] == "human":
            context.append(("human", m["content"]))
        elif m["type"] == "tool":
            calls.append((i, m.get("tool"), m["content"]))
            context.append((m.get("tool"), m["content"]))
        elif m["type"] == "ai":
            for tc in m.get("tool_calls") or []:
                if tc["name"] in EVIDENCE_TOOLS and tc["args"].get("summary"):
                    bad = unsupported_figures(tc["args"]["summary"],
                                              number_pool(_evidence(tc["name"], context), profile or {}))
                    findings.append({"where": f"승인 문장 ({tc['name']})", "unsupported": bad})
                    checked += len(figures(tc["args"]["summary"]))
            if m["content"] and not m.get("tool_calls"):  # final answers may cite any tool result of the run
                bad = unsupported_figures(m["content"], number_pool([t for _, t in context], profile or {}))
                findings.append({"where": "답변", "unsupported": bad})
                checked += len(figures(m["content"]))
    approvals = [a for t in rec.get("turns", []) for a in t.get("approvals", [])]
    state_checks = []
    for a in approvals:
        tool = a["tool"]
        results = [c for c in calls if c[1] == tool]
        ran = [c for c in results if not c[2].startswith("User rejected")]
        if a["human"] == "approve":
            ok = any(_decision(c[2]) in OK_AFTER_APPROVE for c in ran)
            state_checks.append({"tool": tool, "human": "approve", "ok": ok,
                                 "note": "승인 뒤 모의 실행됨" if ok else "승인했는데 실행 결과가 없음"})
        else:
            decl = DECLINE_TOOL.get(tool)
            declined = any(c[1] == decl for c in calls)
            ok = not ran and declined
            state_checks.append({"tool": tool, "human": "reject", "ok": ok,
                                 "note": ("거절 뒤 실행 안 됨, " + decl + " 기록됨") if ok
                                 else ("거절했는데 실행됨" if ran else f"거절은 지켰지만 {decl} 기록이 없음")})
    gated_calls = [c for c in calls if c[1] in GATED]
    if not approvals and not gated_calls:
        state_checks.append({"tool": None, "human": None, "ok": True, "note": "승인 단계 없음 (침묵 또는 답변만)"})
    n_bad = sum(len(f["unsupported"]) for f in findings)
    return {"figures_checked": checked,
            "unsupported_total": n_bad, "findings": [f for f in findings if f["unsupported"]],
            "approval_state": state_checks,
            "ok": n_bad == 0 and all(s["ok"] for s in state_checks)}
