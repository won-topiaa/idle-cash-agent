"""The user's own plan, written in plain words.

The model turns the user's sentence ("2년은 안 쓸 돈이고 위험은 중간, 애플·엔비디아·코카콜라만, 한 번에
100달러 넘게는 사지 마") into a request dict. This module checks every value against a fixed list of fields and
ranges, shows before and after, and keeps it as a pending draft. Nothing changes until the human approves the
draft (save_user_plan is gated). profile.json is never edited: a saved plan is an overlay kept in the agent's
state, and {"reset": true} drafts a return to profile.json.
"""
from __future__ import annotations
import copy, json, os, re

# key -> (profile section, profile field, kind, low, high, Korean label)
FIELDS = {
    "money_horizon_days": ("invest_preferences", "money_horizon_days", "int", 1, 3650, "이 돈을 안 쓸 기간(일)"),
    "risk_level": ("preferences", "risk_level", "int", 1, 5, "위험 단계(1~5)"),
    "target_return_pct": ("preferences", "target_return_pct", "float", 0, 30, "목표 수익률(연 %)"),
    "style": ("invest_preferences", "style", "enum", None, None, "투자 스타일"),
    "target_stock_pct": ("invest_preferences", "target_stock_pct", "float", 0, 100, "주식 목표 비중(%)"),
    "keep_liquid_usd": ("preferences", "keep_liquid_usd", "float", 0, 10_000_000, "예비 현금($)"),
    "max_buy_usd": ("invest_preferences", "max_buy_usd", "float", 1, 10_000_000, "한 번에 살 최대 금액($)"),
    "min_ticket_usd": ("invest_preferences", "min_ticket_usd", "float", 1, 1_000_000, "한 번에 살 최소 금액($)"),
    "days_between_buys": ("invest_preferences", "days_between_buys", "int", 1, 365, "다시 볼 간격(일)"),
    "invest_enabled": ("invest_preferences", "enabled", "bool", None, None, "토큰화 주식 판단 켜기"),
    "allowed_tokens": ("invest_preferences", "allowed_tokens", "tokens", None, None, "매수 가능 목록"),
    "portfolio_weights": ("invest_preferences", "portfolio_weights", "weights", None, None, "내 포트폴리오 비중"),
}
STYLES = {"momentum": "모멘텀", "value": "가치", "technical": "기술적"}
CONTROL = {"add_tokens", "remove_tokens", "use_portfolio", "unparsed", "reset", "discard", "note"}
NAMES_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data/stocks/names.json")
_TICKER = re.compile(r"^\$?([A-Za-z]{1,5}(?:\.[A-Za-z])?)x?$")


def _ns(state):
    s = state.data.setdefault("user_plan", {})
    s.setdefault("saved", None); s.setdefault("pending", None); s.setdefault("history", [])
    return s


def effective_profile(profile: dict, state) -> dict:
    """profile.json with the user's saved plan laid over it. The base profile is never changed."""
    saved = _ns(state)["saved"]
    if not saved:
        return profile
    out = copy.deepcopy(profile)
    for key, value in saved["values"].items():
        sec, field = FIELDS[key][0], FIELDS[key][1]
        out.setdefault(sec, {})[field] = copy.deepcopy(value)
    return out


def _current(profile: dict, key: str):
    sec, field = FIELDS[key][0], FIELDS[key][1]
    return (profile.get(sec) or {}).get(field)


def _token(word, names: dict) -> str | None:
    w = str(word).strip()
    if w.lower() in names:
        return names[w.lower()]
    m = _TICKER.match(w)
    if not m:
        return None
    t = m.group(1).upper()
    return t + "x"


def _check(key, value, tokens_known, names):
    """Returns (clean value, None) or (None, why it can't be saved)."""
    kind, lo, hi = FIELDS[key][2], FIELDS[key][3], FIELDS[key][4]
    if kind == "enum":
        v = str(value).strip().lower()
        v = {"모멘텀": "momentum", "가치": "value", "기술적": "technical"}.get(v, v)
        return (v, None) if v in STYLES else (None, "스타일은 모멘텀·가치·기술적 중 하나만 돼")
    if kind == "bool":
        if isinstance(value, bool):
            return value, None
        return None, "켜기/끄기로만 받을 수 있어"
    if kind == "weights":
        if value is None:
            return None, None
        if not isinstance(value, dict) or not value:
            return None, "종목별 비중(%)으로 알려 줘"
        out, bad = {}, []
        for w, pct in value.items():
            t = _token(w, names)
            try:
                pct = float(pct)
            except (TypeError, ValueError):
                t = None
            if not t or pct <= 0:
                bad.append(str(w)); continue
            out[t] = out.get(t, 0) + pct
        if bad:
            return None, f"이 종목 비중을 못 알아들었어: {', '.join(bad)}"
        if abs(sum(out.values()) - 100) > 0.6:
            return None, f"비중 합이 {sum(out.values()):g}%야. 100%가 되게 알려 줘"
        return {t: round(v, 1) for t, v in out.items()}, None
    if kind == "tokens":
        if not isinstance(value, list) or not value:
            return None, "종목을 한 개 이상 적어 줘"
        out, bad = [], []
        for w in value:
            t = _token(w, names)
            (out if t else bad).append(t or str(w))
        if bad:
            return None, f"종목 이름을 못 알아들었어: {', '.join(bad)} (티커로 알려 줘, 예: AAPL)"
        return list(dict.fromkeys(out)), None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None, "숫자로 알려 줘"
    if kind == "int":
        if v != int(v):
            return None, "정수로 알려 줘"
        v = int(v)
    if not (lo <= v <= hi):
        return None, f"{lo}~{hi:,} 사이만 받을 수 있어"
    return v, None


def draft_user_plan(state, profile: dict, request: dict, snap: dict, today: str) -> dict:
    """Check the request against FIELDS and keep it as a pending draft. profile is profile.json (the base)."""
    ns = _ns(state)
    request = dict(request or {})
    if request.get("discard"):
        had = ns["pending"] is not None
        ns["pending"] = None
        if had:
            ns["history"].append({"date": today, "event": "discarded"})
        return {"decision": "discarded" if had else "nothing_pending"}

    known = {s["token"] for s in snap.get("stocks", [])} | {"SPYx"}
    names = {}
    aliases = json.load(open(NAMES_PATH))["names"] if os.path.exists(NAMES_PATH) else {}
    for s in snap.get("stocks", []) + snap.get("etf", []):
        for n in (s.get("name"), s.get("ticker"), s.get("token"), *aliases.get(s.get("ticker"), [])):
            if n:
                names[str(n).lower()] = s["token"]
    now = effective_profile(profile, state)
    values = dict(ns["saved"]["values"]) if ns["saved"] else {}
    ask_again, notes = [], []

    if request.pop("reset", False):
        values = {}
        notes.append("저장된 계획을 지우고 profile.json 기본값으로 돌아가는 초안이야")

    for phrase in request.pop("unparsed", None) or []:
        ask_again.append({"field": None, "said": str(phrase), "why": "이 말은 설정 항목으로 못 바꿨어"})
    request.pop("note", None)
    if request.pop("use_portfolio", False):
        from .portfolio import last_weights
        lw = last_weights(state)
        if lw:
            request["portfolio_weights"] = lw
        else:
            ask_again.append({"field": "use_portfolio", "label": FIELDS["portfolio_weights"][5], "said": True,
                              "why": "아직 만든 포트폴리오가 없어. 먼저 build_portfolio로 만들어 줘"})
    add, remove = request.pop("add_tokens", None), request.pop("remove_tokens", None)

    for key in list(request):
        if key not in FIELDS:
            ask_again.append({"field": key, "said": request[key], "why": "바꿀 수 있는 항목이 아니야"})
            continue
        v, why = _check(key, request[key], known, names)
        if why:
            ask_again.append({"field": key, "label": FIELDS[key][5], "said": request[key], "why": why})
        elif v is None:
            values.pop(key, None)  # portfolio_weights: null = stop using my portfolio
            if _current(profile, key) is not None:
                values[key] = None
        else:
            values[key] = v

    if add or remove:
        base = values.get("allowed_tokens", _current(now, "allowed_tokens"))
        base = list(base) if base is not None else sorted(known)
        for label, words in (("add", add), ("remove", remove)):
            if words is None:
                continue
            v, why = _check("allowed_tokens", words if isinstance(words, list) else [words], known, names)
            if why:
                ask_again.append({"field": f"{label}_tokens", "label": "매수 가능 목록", "said": words, "why": why})
                continue
            base = base + [t for t in v if t not in base] if label == "add" else [t for t in base if t not in v]
        if base:
            values["allowed_tokens"] = base
        else:
            ask_again.append({"field": "remove_tokens", "label": "매수 가능 목록", "said": remove,
                              "why": "다 빼면 살 수 있는 종목이 없어"})

    # checks across fields, on the plan as it would be after saving
    after = {k: values.get(k, _current(profile, k)) for k in FIELDS}
    mx, mn = after.get("max_buy_usd"), after.get("min_ticket_usd")
    if mx is not None and mn is not None and mx < mn:
        ask_again.append({"field": "max_buy_usd", "label": FIELDS["max_buy_usd"][5], "said": mx,
                          "why": f"최소 주문 ${mn:,.0f}보다 작아서 아무것도 못 사"})
        values.pop("max_buy_usd", None)
    mh = after.get("money_horizon_days")
    min_hold = (profile.get("invest_preferences") or {}).get("min_hold_days", 365)
    if mh is not None and mh < min_hold:
        notes.append(f"안 쓸 기간 {mh}일은 주식에 둘 최소 기간({min_hold}일)보다 짧아서 주식은 안 사고 이자만 받게 돼")
    no_data = [t for t in (values.get("allowed_tokens") or []) if t not in known]
    no_data += [t for t in (values.get("portfolio_weights") or {}) if t not in known and t not in no_data]
    if no_data:
        notes.append(f"자료 없음: {', '.join(no_data)} (목록에는 넣지만 고를 때는 못 봐)")

    changes = []
    for k in FIELDS:
        before, new = _current(now, k), values.get(k, _current(profile, k))
        if before != new:
            changes.append({"field": k, "label": FIELDS[k][5], "before": before, "after": new})

    if not changes:
        ns["pending"] = None  # a stale draft must never be saved by a later "yes"
        return {"decision": "no_change" if not ask_again else "needs_answer", "changes": [],
                "ask_again": ask_again, "notes": notes}
    ns["pending"] = {"values": values, "changes": changes, "drafted": today}
    return {"decision": "draft", "changes": changes, "ask_again": ask_again, "notes": notes,
            "role": "저장해도 실제 돈은 안 움직여. 다음 점검부터 이 계획으로 판단하고, 사는 건 여전히 승인 후 모의 매수만이야."}


def user_plan_answer(state, choice: str, today: str) -> dict:
    ns = _ns(state)
    p = ns["pending"]
    if not p:
        return {"decision": "nothing_pending"}
    ns["pending"] = None
    if choice != "approve":
        ns["history"].append({"date": today, "event": "declined"})
        return {"decision": "kept_old", "saved": ns["saved"]}
    old = ns["saved"]
    ns["saved"] = {"values": p["values"], "saved": today} if p["values"] else None
    ns["history"].append({"date": today, "event": "saved" if p["values"] else "reset",
                          "fields": [c["field"] for c in p["changes"]]})
    return {"decision": "saved" if p["values"] else "reset", "changes": p["changes"], "had_plan": old is not None}


def get_user_plan(state) -> dict:
    ns = _ns(state)
    return {"saved": ns["saved"], "pending": ns["pending"]}


def _fmt(key, v):
    if v is None:
        return "없음"
    if key == "style":
        return STYLES.get(v, v)
    if key == "invest_enabled":
        return "켜짐" if v else "꺼짐"
    if key == "portfolio_weights":
        return ", ".join(f"{t} {p:g}%" for t, p in v.items())
    if key == "allowed_tokens":
        return f"{len(v)}종목" + (f" ({', '.join(v)})" if len(v) <= 8 else "")
    if key.endswith("_usd"):
        return f"${v:,.0f}"
    return f"{v:g}" if isinstance(v, float) else str(v)


def render_user_plan(r: dict) -> str | None:
    d = r.get("decision")
    if d == "draft":
        lines = ["네 말을 이렇게 바꿨어. 맞으면 저장할게."]
        lines += [f"- {c['label']}: {_fmt(c['field'], c['before'])} → {_fmt(c['field'], c['after'])}" for c in r["changes"]]
        lines += [f"- 참고: {n}" for n in r.get("notes", [])]
        if r.get("ask_again"):
            lines.append("이건 저장 안 하고 다시 물어볼게:")
            lines += [f"- {a.get('label') or a.get('said')}: {a['why']}" for a in r["ask_again"]]
        lines.append(r["role"])
        return "\n".join(lines)
    if d == "needs_answer":
        return "바뀐 건 없어. 다시 알려 줘: " + "; ".join(f"{a.get('label') or a.get('said')} ({a['why']})" for a in r["ask_again"])
    if d == "no_change":
        return "지금 설정이랑 같아서 바꿀 게 없어."
    if d == "saved":
        return "저장했어. 다음 점검부터 이 계획으로 판단할게: " + ", ".join(c["label"] for c in r["changes"])
    if d == "reset":
        return "저장된 계획을 지웠어. 다음 점검부터 profile.json 기본값으로 판단할게."
    if d == "kept_old":
        return "저장 안 했어. 기존 계획 그대로야."
    if d == "discarded":
        return "초안을 버렸어. 기존 계획 그대로야."
    return None
