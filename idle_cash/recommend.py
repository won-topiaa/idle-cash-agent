"""Recommend where idle money can go, from the user's risk level (1-5) and target expected return.

expected_return = APY - annualized costs - expected loss
expected loss and the 1-5 risk score come from data/risk_model.json (stated assumptions, editable).
"""
from __future__ import annotations
import json, os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name):
    return json.load(open(os.path.join(HERE, "data", name)))


def risk_score(v: dict, model: dict) -> dict:
    w = model["risk_weights"]
    s = sum(w[k] * v["risk"][k] for k in w)
    level = 1 if s == 0 else 2 if s <= 2.5 else 3 if s <= 4 else 4 if s <= 7 else 5
    if max(v["risk"].values()) >= 3:
        level = max(level, 4)  # any factor at its worst means at least "적극"
    return {"weighted": round(s, 2), "level": level}


def expected_loss(v: dict, model: dict) -> float:
    t = model["expected_loss_pct"]
    return round(sum(t[k][v["risk"][k]] for k in t), 2)


def evaluate(v: dict, model: dict, amount: float, hold_days: int, apy: float | None = None,
             cost_usd: float = 0.0) -> dict:
    apy = v.get("apy") if apy is None else apy
    cost_pct = cost_usd / amount * 365 / max(hold_days, 1) * 100 if amount else 0
    loss = expected_loss(v, model)
    r = risk_score(v, model)
    exp = round(apy - cost_pct - loss, 2)
    return {"id": v["id"], "name": v["name"], "chain": v.get("chain"), "apy": apy,
            "apy_as_of": v.get("apy_as_of"), "apy_status": v.get("apy_status"), "apy_source": v["apy_source"],
            "expected_loss_pct": loss, "cost_apy_pct": round(cost_pct, 2), "expected_return_pct": exp,
            "risk_level": r["level"], "risk_weighted": r["weighted"], "withdraw_days": v["withdraw_days"],
            "lockup_days": v["lockup_days"], "why": v["why"], "refs": v.get("refs", []),
            "yearly_gain": round(amount * exp / 100, 2)}


def blockers(v: dict, prefs: dict, amount: float, hold_days: int) -> list[str]:
    out = []
    if v.get("blocked_kr") and prefs.get("region") == "KR":
        out.append("국내 거주자 이용 불가·위법 소지")
    if v.get("kyc_required") and not prefs.get("risk", {}).get("kyc_ok", False):
        out.append("KYC·자격요건 필요")
    if amount < v.get("min_amount_usd", 0):
        out.append(f"최소 금액 {v['min_amount_usd']:,}")
    if v["lockup_days"] > hold_days:
        out.append(f"{v['lockup_days']}일 묶임 (맡길 기간 {hold_days}일)")
    if v["withdraw_days"] > prefs.get("need_cash_within_days", 99):
        out.append(f"출금에 {v['withdraw_days']}일 걸림 (필요 {prefs['need_cash_within_days']}일 이내)")
    return out


def recommend(asset: str, amount: float, risk_level: int, target_return_pct: float | None,
              hold_days: int, prefs: dict, live_apy: dict | None = None, chain: str | None = None) -> dict:
    model, venues = load("risk_model.json"), load("venues.json")["venues"]
    live_apy = live_apy or {}
    ok, too_risky, blocked, no_data = [], [], [], []
    for v in venues:
        if v["asset"] != asset or (chain and v.get("chain") not in (chain, None)):
            continue
        if v.get("apy") is None and v["id"] not in live_apy:
            # no current, sourced rate: never recommend on a guess
            no_data.append({"id": v["id"], "name": v["name"], "why_no_rate": v["apy_source"]})
            continue
        e = evaluate(v, model, amount, hold_days, live_apy.get(v["id"]))
        b = blockers(v, prefs, amount, hold_days)
        if b:
            blocked.append({**e, "blocked_by": b})
        elif e["risk_level"] > risk_level:
            too_risky.append(e)
        else:
            ok.append(e)
    ok.sort(key=lambda x: (-x["expected_return_pct"], x["risk_level"]))
    too_risky.sort(key=lambda x: (x["risk_level"], -x["expected_return_pct"]))

    pick, meets = None, False
    if target_return_pct is not None:
        hit = [e for e in ok if e["expected_return_pct"] >= target_return_pct]
        if hit:
            pick, meets = min(hit, key=lambda x: (x["risk_level"], -x["expected_return_pct"])), True
    if pick is None and ok:
        pick = ok[0]

    need = None  # lowest risk level that would reach the target
    if target_return_pct is not None and not meets:
        c = [e for e in too_risky if e["expected_return_pct"] >= target_return_pct]
        if c:
            need = min(c, key=lambda x: (x["risk_level"], -x["expected_return_pct"]))
    return {"asset": asset, "amount": amount, "risk_level": risk_level,
            "risk_level_label": model["levels"][str(risk_level)], "target_return_pct": target_return_pct,
            "hold_days": hold_days, "pick": pick, "meets_target": meets,
            "gap_pct": None if meets or not pick or target_return_pct is None
                       else round(target_return_pct - pick["expected_return_pct"], 2),
            "to_reach_target": need, "alternatives": [e for e in ok if pick and e["id"] != pick["id"]][:3],
            "too_risky": too_risky, "not_available": blocked, "no_current_rate": no_data,
            "note": "금리는 각 항목의 apy_as_of 날짜와 apy_source 출처 기준(실시간 아님). "
                    "기대손실은 data/risk_model.json의 가정값. 현재 금리를 못 찾은 곳은 추천에서 뺌."}


def render_ko(r: dict) -> str:
    p, lvl = r["pick"], r["risk_level"]
    unit = {"KRW": "원", "ETH": "ETH", "SOL": "SOL"}.get(r["asset"], "달러")
    if not p:
        s = f"위험 {lvl}단계 안에서는 넣을 곳이 없어."
        n = r["to_reach_target"] or (r["too_risky"][0] if r["too_risky"] else None)
        if n:
            s += f" 가장 가까운 건 위험 {n['risk_level']}단계 {n['name']}(기대 연 {n['expected_return_pct']}%)야."
        elif r["not_available"]:
            b = r["not_available"][0]
            s += f" {b['name']}는 {b['blocked_by'][0]} 때문에 뺐어."
        return s
    s = (f"위험 {lvl}단계({r['risk_level_label']}) 추천은 {p['name']}. "
         f"금리 {p['apy']}%({p['apy_as_of']} 기준)에서 예상손실 {p['expected_loss_pct']}%p 빼면 기대수익 연 {p['expected_return_pct']}%")
    s += ("" if unit in ("ETH", "SOL") else f", 1년에 약 {p['yearly_gain']:,.0f}{unit}") + "."
    if r["target_return_pct"] is not None and not r["meets_target"]:
        s += f" 목표 {r['target_return_pct']}%엔 {r['gap_pct']}%p 모자라."
        n = r["to_reach_target"]
        if n:
            s += f" 목표를 채우려면 위험 {n['risk_level']}단계 {n['name']}(기대 연 {n['expected_return_pct']}%)까지 가야 해."
    return s
