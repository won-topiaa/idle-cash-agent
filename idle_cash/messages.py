"""Plain Korean message templates. The LLM agent may reword them, but the numbers come from here."""


def render(decision: dict) -> str | None:
    d, x = decision["decision"], decision.get("details", {})
    if d == "propose":
        t = x["to"]
        src = f" ({t['as_of']} 기준 금리 {t['apy_base']}%)" if t.get("as_of") else ""
        rew = f" 보상토큰 {t['apy_reward_not_counted']}%는 계산에서 뺐어." if t.get("apy_reward_not_counted") else ""
        return (f"{x['asset']} {x['amount']:,.0f}개가 며칠째 놀고 있어. {t['project']}에 넣으면{src} "
                f"비용 빼고 연 {t['net_apy']}% 예상, 한 달에 약 ${t['monthly_gain_usd']}야.{rew} 모의 실행할까?")
    if d == "revise":
        t = x["to"]
        return (f"지금 풀 이율이 연 {x['from_apy_base']}%로 떨어졌어. {t['project']}로 옮기면 "
                f"옮기는 비용까지 빼고 연 {x['alt_net_after_switch']}%라서 {x['improvement_pct']}%p 나아. 옮길까?")
    if d == "reject":
        r = x["rejected"][0]
        return (f"연 {r['headline_apy']}%짜리 새 풀이 보였는데 안 들어갔어: {'; '.join(r['reasons'])}.")
    if d == "paper_executed":
        return f"모의 실행 기록했어: {decision['to']}에 {decision['amount']:,.0f}. 실제 거래는 없어."
    if d == "hold":
        return "알겠어, 그대로 둘게. 조건이 바뀌기 전엔 같은 제안 다시 안 할게."
    return None  # silent
