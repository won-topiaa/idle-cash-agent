"""Plain Korean message templates. The LLM agent may reword them, but the numbers come from here."""


def render(decision: dict) -> str | None:
    d, x = decision["decision"], decision.get("details", {})
    if d == "propose":
        t = x["to"]
        src = f" ({t['as_of']} 기준 금리 {t['apy_base']}%)" if t.get("as_of") else ""
        rew = f" 보상토큰 {t['apy_reward_not_counted']}%는 계산에서 뺐어." if t.get("apy_reward_not_counted") else ""
        more = ""
        if x.get("other_idle"):
            o = x["other_idle"][0]
            more = f" {o['asset']} {o['amount']:,.0f}개도 놀고 있는데, 이것부터 정하고 다음에 볼게."
        return (f"{x['asset']} {x['amount']:,.0f}개가 며칠째 놀고 있어. {t['project']}에 넣으면{src} "
                f"비용 빼고 연 {t['net_apy']}% 예상, 한 달에 약 ${t['monthly_gain_usd']}야.{rew}{more} 모의 실행할까?")
    if d == "revise":
        t = x["to"]
        again = (f" 전에 거절했던 제안인데, 그때보다 {round(x['improvement_pct'] - x['declined_gain'], 2)}%p 더 "
                 f"벌어져서 다시 물어봐." if x.get("asked_again") and x.get("declined_gain") is not None else "")
        return (f"지금 풀 이율이 연 {x['from_apy_base']}%로 떨어졌어. {t['project']}로 옮기면 "
                f"옮기는 비용까지 빼고 연 {x['alt_net_after_switch']}%라서 {x['improvement_pct']}%p 나아.{again} 옮길까?")
    if d == "alert":
        if x.get("data_missing"):
            return (f"지금 {x['asset']} {x['amount']:,.0f}개가 들어 있는 {x['project']}: {x['reasons'][0]}. "
                    f"직접 앱에서 한번 봐줘. 확인되기 전엔 옮기자는 제안 안 할게.")
        return (f"주의: 지금 {x['asset']} {x['amount']:,.0f}개가 들어 있는 {x['project']}가 네 기준을 벗어났어 "
                f"({'; '.join(x['reasons'])}). 빼서 지갑으로 옮기는 걸 생각해봐. 네가 승인하기 전엔 아무것도 안 옮겨.")
    if d == "stale":
        return (f"금리 데이터가 {x.get('oldest')} 기준이라 너무 오래됐어. 지금 상태를 확인할 수 없어서 "
                f"새 데이터가 들어오기 전까지 제안 안 할게.")
    if d == "paper_cancelled":
        return f"모의 실행 취소했어: {decision['undone']}에서 {decision['back_to']}로 되돌렸어. 실제 거래는 없어."
    if d == "reject":
        r = x["rejected"][0]
        return (f"연 {r['headline_apy']}%짜리 새 풀이 보였는데 안 들어갔어: {'; '.join(r['reasons'])}.")
    if d == "paper_executed":
        return f"모의 실행 기록했어: {decision['to']}에 {decision['amount']:,.0f}. 실제 거래는 없어."
    if d == "hold":
        return "알겠어, 그대로 둘게. 지금보다 확실히 나아지기 전엔 같은 제안 다시 안 할게."
    return None  # silent
