"""Idle KRW cash in a securities account (예수금). Finds the best place for it given how long it can sit,
the user's risk level and where the money must be when it's needed. Pure logic, no LLM, no network.

gain over the idle period (KRW) = amount x (venue rate - costs - expected loss - current deposit rate) x days / 365
"""
from __future__ import annotations
import json, os
from datetime import date
from .recommend import load, evaluate, blockers
from .evidence import venue_evidence, deposit_evidence

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def deposit_rate(broker: str) -> dict:
    d = load("broker_rates.json")
    r = d["rates"].get(broker)
    return {"broker": broker, "rate": r, "as_of": d["as_of"], "source": d["source"], "ref": d["ref"],
            "note": d.get("rate_notes", {}).get(broker), "conflict_note": d.get("conflict_note")}


def plan_krw(account: dict, prefs: dict, today: str) -> dict:
    """Rank every KRW venue for this account's idle cash. Returns the full table, best first."""
    k = prefs["krw"]
    model, venues = load("risk_model.json"), [v for v in load("venues.json")["venues"] if v["asset"] == "KRW"]
    dep = deposit_rate(account["broker"])
    base = dep["rate"] or 0.0
    uses = sorted((u for u in account.get("planned_uses", []) if u["date"] >= today), key=lambda u: u["date"])
    hold = _days(today, uses[0]["date"]) if uses else k["default_hold_days"]
    must_withdraw = bool(uses and uses[0].get("type") == "withdraw")
    need_by = hold if must_withdraw else 99
    amount = account["cash_krw"] - k["keep_cash_krw"] - sum(u["amount"] for u in uses if _days(today, u["date"]) <= 1)
    rows, skipped = [], []
    for v in venues:
        if v.get("apy") is None:
            skipped.append({"id": v["id"], "name": v["name"], "why": "현재 금리 확인 안 됨"})
            continue
        cost_pct = v.get("trade_cost_pct", 0.0)  # round trip, % of amount
        e = evaluate(v, model, max(amount, 1), max(hold, 1))
        cost_ann = cost_pct * 365 / max(hold, 1)
        exp = round(e["apy"] - cost_ann - e["expected_loss_pct"], 2)
        b = blockers(v, {**prefs, "need_cash_within_days": need_by}, amount, hold)
        if e["risk_level"] > k["risk_level"]:
            b.append(f"위험 {e['risk_level']}단계 (설정 {k['risk_level']}단계)")
        extra = round(amount * (exp - base) / 100 * hold / 365) if amount > 0 else 0
        row = {**e, "expected_return_pct": exp, "trade_cost_ann_pct": round(cost_ann, 2), "extra_krw": extra,
               "blocked_by": b, "how": v.get("how")}
        (skipped if b else rows).append(row if not b else {"id": v["id"], "name": v["name"], "why": "; ".join(b)})
    rows.sort(key=lambda r: (-r["extra_krw"], r["risk_level"]))
    return {"broker": account["broker"], "amount": amount, "hold_days": hold, "deposit": dep,
            "next_use": uses[0] if uses else None, "options": rows, "skipped": skipped}


def krw_check(state, account: dict, profile: dict, today: str) -> dict:
    prefs = profile["preferences"]
    k = prefs["krw"]
    st = state.data.setdefault("krw", {"pending": None, "declined": {}, "position": None})
    out = {"today": today, "decision": "silent", "details": {}}
    if st["pending"] and account["cash_krw"] < st["pending"]["amount"]:
        out["details"]["resolved"] = f"예수금이 {account['cash_krw']:,}원으로 줄어서(직접 썼거나 옮김) 제안을 지웠어"
        st["pending"] = None
        return out
    if st["position"]:
        out["details"]["reason"] = "already moved (paper)"
        return out
    if _days(account["idle_since"], today) < k["idle_days_trigger"]:
        out["details"]["reason"] = "cash not idle long enough"
        return out
    plan = plan_krw(account, prefs, today)
    out["details"]["plan"] = plan
    if plan["amount"] <= 0 or not plan["options"]:
        out["details"]["reason"] = "nothing above the cash to keep, or no option fits"
        return out
    best = plan["options"][0]
    monthly = best["extra_krw"] * 30 / max(plan["hold_days"], 1)
    if best["extra_krw"] < k["min_gain_krw"]:
        out["details"]["reason"] = (f"best option adds only {best['extra_krw']:,} KRW over {plan['hold_days']} days "
                                    f"(bar {k['min_gain_krw']:,})")
        return out
    key = f"krw:{best['id']}"
    d = st["declined"].get(key)
    if (st["pending"] and st["pending"]["key"] == key) or (d and best["expected_return_pct"] < d["exp"] + prefs.get("reask_extra_pct", 0.5)):
        out["details"]["reason"] = "same KRW proposal already asked or declined"
        return out
    ev = [venue_evidence(best["id"], today), deposit_evidence(account["broker"], today)]
    prop = {"key": key, "amount": plan["amount"], "to": best, "plan": plan, "exp": best["expected_return_pct"],
            "monthly_krw": round(monthly), "evidence": ev}
    st["pending"] = prop
    out.update(decision="propose_krw", details=prop)
    return out


def krw_answer(state, choice: str, today: str) -> dict:
    st = state.data.setdefault("krw", {"pending": None, "declined": {}, "position": None})
    p = st["pending"]
    if choice == "cancel" and st["position"] and not p:
        undone, st["position"] = st["position"], None
        return {"decision": "paper_cancelled", "mode": "paper", "undone": undone["to"], "amount": undone["amount"],
                "back_to": "예수금"}
    if not p:
        return {"decision": "nothing_pending"}
    st["pending"] = None
    if choice == "approve":
        st["position"] = {"to": p["to"]["id"], "amount": p["amount"], "since": today}
        return {"decision": "paper_executed", "mode": "paper", "to": p["to"]["name"], "amount": p["amount"],
                "how": p["to"].get("how"), "note": "paper mode: no real order"}
    st["declined"][p["key"]] = {"exp": p["exp"], "date": today}
    return {"decision": "hold", "declined": p["key"]}


def load_account() -> dict:
    """Sample account, or a file the user points to with BROKERAGE_ACCOUNT_FILE (their own export; never a login)."""
    path = os.environ.get("BROKERAGE_ACCOUNT_FILE") or os.path.join(HERE, "data/brokerage_account.json")
    return json.load(open(path))


def _caveat(evidence: list) -> str:
    out = []
    for e in evidence:
        if e.get("broker") and e.get("age_days") and e["age_days"] > 60:
            out.append(f"다만 예수금 이용료가 {e['age_days']}일 전 기사 숫자라 앱에서 지금 이용료 한번 확인해줘")
        elif e.get("grade") == "약함":
            out.append(f"{e['name']} 금리는 공시가 아니라 추정치야")
    return (" " + ". ".join(out) + ".") if out else ""


def render_krw(res: dict) -> str | None:
    d, x = res["decision"], res.get("details", {})
    if d == "propose_krw":
        t, p = x["to"], x["plan"]
        dep = p["deposit"]
        why_days = (f"{p['next_use']['date']} {p['next_use'].get('what', '쓸 일')}까지 {p['hold_days']}일"
                    if p.get("next_use") else f"쓸 계획이 없어서 {p['hold_days']}일 두는 걸로 치면, 그")
        second = p["options"][1] if len(p["options"]) > 1 else None
        alt = (f" 2등은 {second['name']}(+{second['extra_krw']:,}원)." if second else "")
        return (f"{p['broker']} 예수금 중 {p['amount']:,}원이 놀고 있어. 지금 예수금 이용료는 연 {dep['rate']}%"
                f"({dep['as_of']} 기사 기준)야. {why_days} 동안 {t['name']}에 두면 비용·예상손실 빼고 연 "
                f"{t['expected_return_pct']}%라서 그대로 둘 때보다 약 {t['extra_krw']:,}원 더 받아.{alt} "
                f"방법: {(t.get('how') or '앱에서 직접').rstrip('.')}.{_caveat(x.get('evidence', []))} 모의로 옮겨둘까?")
    if d == "paper_executed":
        return f"모의로 {res['amount']:,}원을 {res['to']}에 옮긴 걸로 기록했어. 실제 주문은 안 나갔어."
    if d == "hold":
        return "알겠어, 예수금 그대로 둘게. 확실히 더 나은 조건이 나오기 전엔 다시 안 물어볼게."
    if d == "paper_cancelled":
        return f"모의로 옮긴 {res['amount']:,}원을 다시 예수금으로 돌려놨어."
    if d == "nothing_pending":
        return "지금 답할 원화 제안이 없어."
    if x.get("resolved"):
        return None
    return None
