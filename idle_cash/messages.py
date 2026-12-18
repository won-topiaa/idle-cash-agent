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


def render_coin(r: dict) -> str | None:
    """Korean message for idle-coin results (SOL, ETH). Numbers come from coins.py."""
    d = r["decision"]
    if d == "propose":
        p = r["pick"]
        amt = f"{r['amount']:,.4g}"
        lines = [f"{r['coin']} {amt}개가 {r['idle_days']}일째 지갑에서 놀고 있어 "
                 f"(바로 쓸 {r['kept_in_wallet']:g}개는 남겨둘게). {p['name']}에 넣으면 "
                 f"연 {p['apy']}% ({p['apy_as_of']} 기준), 비용 빼고 한 달 약 ${p['net_usd_per_month']}야. "
                 f"뺄 때는 {p['exit']}."]
        if p.get("il"):
            lines.append(p["il"]["explain"])
        if r.get("others"):
            o = r["others"][0]
            lines.append(f"다음은 {o['name']}인데 한 달 ${o['net_usd_per_month']}로 덜 벌어.")
        loss = [x for x in r.get("rejected", []) if any("손해" in y for y in x["reasons"])]
        if loss:
            from .evidence import josa
            lines.append(f"{josa(loss[0]['name'])} 안 골랐어: {[y for y in loss[0]['reasons'] if '손해' in y][0]}.")
        if r.get("also_idle"):
            a = r["also_idle"][0]
            lines.append(f"{a['coin']}도 놀고 있는데, 이거 정하고 나서 볼게.")
        if p.get("assumed"):
            lines.append("가정한 것: " + "; ".join(p["assumed"]) + ".")
        lines.append("코인은 그대로 갖고 있는 방식이야. 모의 실행할까?" if p.get("exposure_kept", 1.0) >= 1.0
                     else "이건 코인 절반이 USDC로 바뀌는 방식이야. 모의 실행할까?")
        return " ".join(lines)
    if d == "reject":
        x = r["rejected"][0]
        return f"{x['name']}: 연 {x['apy']}%로 높아 보이는데 안 넣었어. {'; '.join(x['reasons'])}."
    if d == "stale":
        return f"{r['coin']} 쪽 금리 데이터가 다 오래돼서, 새 데이터가 들어오기 전까지 제안 안 할게."
    if d == "paper_executed":
        return f"모의 실행 기록했어: {r['coin']} {r['amount']:,.4g}개를 {r.get('to_name', r['to'])}에. 실제 거래는 없어."
    if d == "paper_cancelled":
        return f"모의 실행 취소했어: {r.get('undone_name', r['undone'])}에 넣었던 {r['coin']} 다시 지갑으로 돌렸어. 실제 거래는 없어."
    if d == "hold":
        return "알겠어, 그대로 둘게. 확실히 나아지기 전엔 같은 제안 다시 안 할게."
    return None


def render_invest(r: dict) -> str | None:
    """Korean message for invest-or-park results (stocks.py). Numbers come from the engine."""
    d = r["decision"]
    if d == "propose":
        m = r["macro"]
        flags = ", ".join(m["flags"][k]["value"] for k in m["on"]) or "없음"
        plan = ", ".join(f"{p['token']} ${p['amount_usd']:,.0f}" for p in r["plan"])
        caution = [f"{p['token']}: {p['caution']}" for p in r["plan"] if p.get("caution")]
        style = r["screen"].get("style_ko", "지수 ETF")
        bl = r["screen"].get("buy_list") or {}
        scope = ""
        if r["screen"].get("style") == "portfolio":
            scope = " 저장한 내 포트폴리오 비중대로 나눴어."
            if r["screen"].get("dropped"):
                scope += (" " + ", ".join(f"{x['token']}({x['reason']})" for x in r["screen"]["dropped"])
                          + "는 빼고 남은 비중을 다시 100%로 맞췄어.")
        elif bl.get("set"):
            n = len([t for t in bl["tokens"] if t != "SPYx"])
            scope = f" 네가 정한 매수 가능 목록 {n}종목 안에서만 골랐어."
            if bl.get("no_data"):
                scope += f" 목록 중 {', '.join(bl['no_data'])}는 자료가 없어서 못 봤어."
        return (f"이 돈은 {r['money_horizon_days']}일 동안 안 쓴다고 했고, 목표 주식 비중 {r['target_stock_pct']}%까지 "
                f"${r['gap_usd']:,.0f}가 비어 있어. 시장 경고 신호가 {m['count']}개({flags})라서 이번엔 {m['speed_text']}인 "
                + (f"${r['uncapped_usd']:,.0f}인데, 네가 정한 한 번 최대 금액에 맞춰 " if r.get("max_buy_usd") else "")
                + f"${r['amount_usd']:,.0f}만 토큰화 주식으로 옮기는 걸 생각해볼 만해. 나머지 ${r['left_parked_usd']:,.0f}는 "
                f"계속 이자 받는 데 둘게.{scope} {style} 기준 후보: {plan}."
                + (f" 주의: {'; '.join(caution)}." if caution else "")
                + f" {r['disclaimer']} 모의 매수로 기록할까?")
    if d == "park":
        return f"이번엔 주식 말고 계속 이자 받는 쪽이 맞아: {r['reason']}."
    if d == "stale":
        return (f"주가·시장 자료가 {r['oldest']} 기준이라 {r['max_age_days']}일을 넘었어. 새 자료가 들어오기 전엔 "
                f"주식 쪽 제안 안 할게.")
    if d == "paper_executed":
        return (f"모의 매수 기록했어: " + ", ".join(f"{p['token']} ${p['amount_usd']:,.0f}" for p in r["plan"])
                + ". 실제 거래는 없어.")
    if d == "hold":
        return "알겠어, 계속 이자 받는 데 둘게. 금액이 크게 늘거나 후보가 바뀌기 전엔 같은 제안 다시 안 할게."
    if d == "paper_cancelled":
        return f"모의 매수 ${r['amount_usd']:,.0f} 취소했어. 실제 거래는 없어."
    return None


def _now(s: dict | None, unit: str = "") -> str:
    if not s:
        return ""
    v = s["value"]
    if s.get("on") is True:
        return f" (지금 {v}, 켜짐)"
    if s.get("on") is False:
        return f" (지금 {v}, 꺼짐)"
    if s.get("side"):
        return f" (지금 평균보다 {abs(v)}% {s['side']})"
    return ""


def render_signals(r: dict) -> str | None:
    d = r["decision"]
    if d == "invalid":
        return "이대로는 저장할 수 없어. " + " ".join(r["errors"])
    if d == "draft":
        p = r["plan"]
        warn = [s for s in r["status"] if s["warn"]]
        entry = [s for s in r["status"] if s["entry"]]
        lines = [f"'{p['name']}' 기준을 이렇게 정해봤어. 저장하기 전에 확인해줘.", ""]
        if warn:
            lines.append(f"경고 ({len(warn)}개 중 {p['warn_k']}개 이상 켜지면 알림)")
            lines += [f"- {s['name']}: {s['warn']}{_now(s['warn_now'])}" for s in warn]
        lines.append(f"진입 ({len(entry)}개 중 {p['entry_k']}개 이상 켜지면 알림"
                     + (", 경고가 켜져 있으면 진입 알림은 미룸)" if p["block_entry_on_warn"] and warn else ")"))
        lines += [f"- {s['name']}: {s['entry']}{_now(s['entry_now'])}" for s in entry]
        if r["notes"]:
            lines += ["", "참고할 점"] + [f"- {n}" for n in r["notes"]]
        if p.get("backtest_from"):
            lines += ["", f"과거 성적은 {p['backtest_from']}년부터 시험할 수 있어."]
        lines.append("이건 알림 기준일 뿐이고, 사고팔지는 알림을 받은 뒤 네가 정해. 이 기준으로 저장할까?")
        return "\n".join(lines)
    if d == "saved":
        p = r["plan"]
        rep = f" 전에 쓰던 '{r['replaced']}' 기준은 바꿨어." if r.get("replaced") else ""
        return (f"'{p['name']}' 기준을 저장했어(지표 {len(p['items'])}개).{rep} "
                f"이 기준으로 과거 성적을 돌려보고, 비슷한 때가 오면 알려줄게. 사고파는 건 그때 네가 정해.")
    if d == "kept_old":
        return "저장 안 했어." + (f" 지금까지 쓰던 '{r['plan']['name']}' 기준을 그대로 써." if r.get("plan") else " 아직 저장된 기준은 없어.")
    if d == "nothing_pending":
        return "저장할 초안이 없어. 먼저 지표를 골라줘."
    return None


def _pct(x, sign=True):
    return "자료 없음" if x is None else (f"{x:+.1f}%" if sign else f"{x:.1f}%")


def _combo(c):
    s = f"경고 {c['warn_k']}개·진입 {c['entry_k']}개 이상"
    return s + (", 경고 중엔 진입 미룸" if c["block_entry_on_warn"] else ", 경고 중에도 진입 알림")


def render_backtest(r: dict) -> str | None:
    d = r["decision"]
    if d == "no_plan":
        return "돌려볼 기준이 없어. 먼저 경고·진입 지표를 골라줘."
    if d == "invalid":
        return "이 기준은 과거 자료로 시험할 수 없어. " + " ".join(r["errors"])
    if d != "done":
        return None
    h = r["horizons"][-1]
    hl = f"{h}{r['unit']}"
    per = r["period"]
    m, b = r["mine"], r["best"]
    a, v = m["all"], m["valid"]
    lines = [f"'{r['plan_name']}' 기준을 {per['from']}~{per['to']} 자료로 돌려봤어. "
             f"{per['split']}까지로 조합을 고르고, 그 뒤 기간으로 확인했어.", ""]
    lines.append(f"- 진입 알림: {a['n_entry']}번. 알림 뒤 {hl} 평균 {_pct(a['entry_after'][str(h)])}"
                 f" (아무 때나 샀을 때 평균 {_pct(a['all_after'][str(h)])}), 오른 비율 {a['entry_hit_12'] or 0}%,"
                 f" 산 값보다 가장 많이 내려간 폭 평균 {_pct(a['entry_worst_12'])}")
    if r["n_warn_items"]:
        lines.append(f"- 경고 알림: {a['n_warn']}번. 경고 뒤 {hl} 평균 {_pct(a['warn_after'][str(h)])}")
    lines.append(f"- 경고 땐 현금, 진입 땐 다시 들어가는 규칙(검증 기간): 연 {_pct(v['strategy']['cagr'], False)},"
                 f" 최대 낙폭 {_pct(v['strategy']['mdd'], False)}. 그냥 들고 있었으면 연 {_pct(v['buy_hold']['cagr'], False)},"
                 f" 최대 낙폭 {_pct(v['buy_hold']['mdd'], False)}")
    t = m["train"]
    lines.append(f"  (학습 기간에는 연 {_pct(t['strategy']['cagr'], False)}, 최대 낙폭 {_pct(t['strategy']['mdd'], False)}."
                 f" 들고 있었으면 연 {_pct(t['buy_hold']['cagr'], False)}, 최대 낙폭 {_pct(t['buy_hold']['mdd'], False)})")
    lines.append(f"  (전체 기간에는 연 {_pct(a['strategy']['cagr'], False)}, 최대 낙폭 {_pct(a['strategy']['mdd'], False)}."
                 f" 들고 있었으면 연 {_pct(a['buy_hold']['cagr'], False)}, 최대 낙폭 {_pct(a['buy_hold']['mdd'], False)})")
    if r["best_is_mine"]:
        lines.append(f"- 학습 기간에서 가장 나은 조합도 지금 설정({_combo(m)})과 같았어.")
    else:
        bv = b["valid"]
        lines.append(f"- 학습 기간에서 가장 나은 조합은 {_combo(b)}. 검증 기간에 연 {_pct(bv['strategy']['cagr'], False)},"
                     f" 최대 낙폭 {_pct(bv['strategy']['mdd'], False)}")
    lines += ["", "지금"]
    now = r["now"]
    lines.append(f"- {now['date']} 기준 경고 켜진 것: {', '.join(now['warn_on']) or '없음'}")
    lines.append(f"- 진입 켜진 것: {', '.join(now['entry_on']) or '없음'}")
    if now["warn"] or now["entry"]:
        lines.append(f"- 네가 정한 개수로 보면 지금 {'경고' if now['warn'] else ''}{'·' if now['warn'] and now['entry'] else ''}{'진입' if now['entry'] else ''} 상태야.")
    if r["notes"]:
        lines += ["", "참고할 점"] + [f"- {n}" for n in r["notes"]]
    lines += ["", "가격만 본 결과(배당 빠짐, 현금 이자 0%)이고, 과거에 네 기준이 어떻게 움직였는지 보여줄 뿐이야. 사고팔지는 네가 정해."]
    return "\n".join(lines)


def _on_line(x):
    v = "" if x["value"] is None else f" (값 {x['value']}{x.get('unit', '')})"
    return f"- {x['name']}: {x['rule']}{v}"


def render_alert(r: dict) -> str | None:
    d = r["decision"]
    if d == "no_plan":
        return "저장된 신호 기준이 없어. 먼저 경고·진입 지표를 골라서 저장해줘."
    if d == "no_data":
        return "그 날짜에는 고른 지표 자료가 다 모이지 않아서 볼 수 없어."
    if d == "silent":
        return None
    when = r["at"] + (" 말" if r["freq"] == "month" else "") + " 기준"
    if d == "warn_off":
        return f"'{r['plan_name']}' 경고가 꺼졌어({when}). 진입 조건은 아직이야. 알려만 주는 거고, 할 일은 없어."
    kind = "경고" if d == "warn" else "진입"
    items = r["warn_on"] if d == "warn" else r["entry_on"]
    k = r["warn_k"] if d == "warn" else r["entry_k"]
    n = r["n_warn_items"] if d == "warn" else r["n_entry_items"]
    head = (f"미리 정해둔 '{r['plan_name']}' {kind} 타이밍이 왔어({when}). "
            f"{kind} 지표 {n}개 중 {len(items)}개가 켜졌어(정한 기준 {k}개).")
    if r.get("since") and r["since"] != r["at"]:
        head += f" {r['since']}부터 켜져 있었어."
    lines = [head, ""] + [_on_line(x) for x in items]
    if r.get("similar"):
        h = "12개월" if r["freq"] == "month" else "52주"
        lines += ["", f"지금과 지표가 가장 비슷했던 때와 그 뒤 {h} S&P 500"]
        for s in r["similar"]:
            worst = ("" if s["worst_12"] is None else ", 산 값 아래로는 안 내려감" if s["worst_12"] >= 0
                     else f", 중간에 산 값보다 최대 {s['worst_12']:.1f}%")
            after = "자료 없음" if s["after_12"] is None else f"{s['after_12']:+.1f}%"
            lines.append(f"- {s['date']}: {after}{worst}")
    p = r.get("past_same") or {}
    if p.get("n"):
        lines += ["", f"과거 같은 {kind} 알림 {p['n']}번: 그 뒤 평균 {p['avg_12']:+.1f}%, 오른 비율 {p['up_pct']}%"
                      f" (아무 때나 샀을 때 평균 {p['base_12']:+.1f}%)"]
    if r["notes"]:
        lines += ["", "참고할 점"] + [f"- {x}" for x in r["notes"]]
    lines.append("")
    if d == "entry":
        lines.append("사고팔지는 네가 정해. 원하면 남는 돈으로 살 후보를 점검해볼게. 네가 승인하기 전엔 아무것도 안 해.")
    else:
        lines.append("사고팔지는 네가 정해. 과거에 비슷했던 때도 결과가 엇갈렸어. 알림은 미리 정한 조건이 맞았다는 뜻이지 가격 예측이 아니야.")
    return "\n".join(lines)
