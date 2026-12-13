"""Builds data/signals/catalog.json (v2). Every source page below was opened on 2026-12-13.
Rules are machine-readable so the agent can explain, change and backtest them."""
import json, os
F = "https://fred.stlouisfed.org/series/"
SHILLER = "https://datahub.io/core/s-and-p-500"
REF = {
 "estrella": {"title": "Estrella & Mishkin (1998), Predicting U.S. Recessions: Financial Variables as Leading Indicators, Review of Economics and Statistics 80(1) 45-61",
              "url": "https://ideas.repec.org/a/tpr/restat/v80y1998i1p45-61.html"},
 "gz": {"title": "Gilchrist & Zakrajsek (2012), Credit Spreads and Business Cycle Fluctuations, American Economic Review 102(4) 1692-1720",
        "url": "https://ideas.repec.org/a/aea/aecrev/v102y2012i4p1692-1720.html"},
 "tsmom": {"title": "Moskowitz, Ooi & Pedersen (2012), Time Series Momentum, Journal of Financial Economics 104(2) 228-250",
           "url": "https://econpapers.repec.org/RePEc:eee:jfinec:v:104:y:2012:i:2:p:228-250"},
 "faber": {"title": "Faber (2007), A Quantitative Approach to Tactical Asset Allocation (SSRN 962461), 10개월 이동평균 규칙",
           "url": "https://ritholtz.com/2012/01/revisiting-quant-approach-to-tactical-asset-allocation"},
 "cs": {"title": "Campbell & Shiller (1998/2001), Valuation Ratios and the Long-Run Stock Market Outlook (NBER w8221 갱신판)",
        "url": "https://www.nber.org/papers/w8221"},
 "sahm": {"title": "Sahm (2019), Direct Stimulus Payments to Individuals, Hamilton Project",
          "url": "https://www.hamiltonproject.org/papers/direct_stimulus_payments_to_individuals"},
 "nfci": {"title": "Brave & Butters (2011), Monitoring financial stability: A financial conditions index approach, Chicago Fed Economic Perspectives",
          "url": "https://chicagofed.org/publications/economic-perspectives/2011/1q-brave-butters"},
 "goyal": {"title": "Goyal & Welch (2008) RFS 21(4); 2024 갱신 RFS 37(11): 매크로 변수의 주식 수익 예측은 표본 밖에서 대부분 실패",
           "url": "https://econpapers.repec.org/RePEc:oup:rfinst:v:21:y:2008:i:4:p:1455-1508"},
}
def fred(sid): return {"series": [sid], "source": F + sid}
def R(op, value=None, **k):
    d = {"op": op}
    if value is not None: d["value"] = value
    d.update(k); return d
def rev(arm, fire, days): return {"op": "reversal", "arm": arm, "fire": fire, "within_days": days}

I = []
def add(id, group, family, name, why, grade, refs, src, start, freq, lag, revised, transform, unit, warn, entry,
        latest=None, note=None, backtest=True, backtest_from=None):
    d = dict(id=id, group=group, family=family, name=name, why=why,
             evidence={"grade": grade, "refs": [REF[r] for r in refs]}, **src, start=start, freq=freq,
             release_lag_days=lag, revised=revised, transform=transform, unit=unit, warn=warn, entry=entry,
             backtest=backtest, backtest_from=backtest_from or start, checked="2026-12-13")
    if latest: d["latest"] = latest
    if note: d["note"] = note
    I.append(d)

SPX_SRC = {"series": ["SP500", "Shiller SP500"], "source": F + "SP500 ; " + SHILLER}
SPX_NOTE = "FRED SP500은 최근 10년만(라이선스). 그 이전은 Shiller 월간 자료로 이어 붙임. 월간 구간은 일 단위 규칙을 월 단위로 바꿔 계산"
# 추세
add("spx_200dma","추세","spx_price","S&P 500이 200일 평균 위인가","가격이 장기 평균 아래로 내려가면 하락 추세가 길어지는 경향",
    "A",["faber","tsmom"],SPX_SRC,"1871-01 (월간) / 2016-12-12 (일간)","일간",1,False,
    {"kind":"ma_gap","window":200},"평균 대비 %",R("cross_below",0),R("cross_above",0),
    latest={"value":round((705.29/733.24-1)*100,2),"date":"2026-12-11","detail":"SPY 705.29, 200일 평균 733.24 (기존 스냅샷)"},note=SPX_NOTE)
add("spx_10m","추세","spx_price","S&P 500이 10개월 평균 위인가(월말 기준)","Faber 규칙. 월말에 한 번만 보니 신호가 덜 흔들림",
    "A",["faber"],SPX_SRC,"1871-01","월간",1,False,{"kind":"ma_gap","window":10,"step":"month"},"평균 대비 %",
    R("cross_below",0),R("cross_above",0),note=SPX_NOTE)
add("spx_cross","추세","spx_price","50일·200일 평균 교차","단기 평균이 장기 평균을 넘는지로 추세 전환을 봄",
    "C",[],SPX_SRC,"2016-12-12","일간",1,False,{"kind":"ma_cross","fast":50,"slow":200},"평균 차이 %",
    R("cross_below",0),R("cross_above",0),
    latest={"value":round((748.94/733.24-1)*100,2),"date":"2026-12-11","detail":"50일 748.94, 200일 733.24"},note=SPX_NOTE)
add("spx_drawdown","추세","spx_price","1년 고점 대비 하락폭","크게 빠진 뒤에 사면 평균 매수 단가가 낮아짐(대신 더 빠질 수 있음)",
    "C",[],SPX_SRC,"1871-01","일간",1,False,{"kind":"drawdown","lookback":252},"%",None,R("<=",-15),note=SPX_NOTE)
add("spx_rsi","추세","spx_price","RSI(14일)","단기 과열·과매도를 봄",
    "C",[],SPX_SRC,"2016-12-12","일간",1,False,{"kind":"rsi","window":14},"0~100",R(">=",70),R("<=",30),
    latest={"value":36.71,"date":"2026-12-11","detail":"SPY RSI(14), 기존 스냅샷"},note=SPX_NOTE)
add("spx_mom12_1","추세","spx_price","12-1개월 모멘텀","지난 1년 수익이 플러스면 다음 달도 플러스일 확률이 높았음(시계열 모멘텀)",
    "A",["tsmom"],SPX_SRC,"1871-01","월간",1,False,{"kind":"mom_12_1"},"%",R("cross_below",0),R("cross_above",0),note=SPX_NOTE)
# 변동성·심리
add("vix","변동성·심리","vix","VIX 공포지수","옵션 시장이 보는 앞으로 30일 변동성. 높으면 공포",
    "B",[],fred("VIXCLS"),"1990-01-02","일간",1,False,{"kind":"level"},"지수",R(">",25),rev(R(">",30),R("<",25),120),
    latest={"value":26.23,"date":"2026-12-10"})
add("vix_term","변동성·심리","vix","VIX ÷ 3개월 VIX","1을 넘으면 당장의 공포가 3개월 뒤 걱정보다 큼(급한 매도 국면)",
    "B",[],{"series":["VIXCLS","VXVCLS"],"source":F+"VIXCLS ; "+F+"VXVCLS"},"2007-12-04","일간",1,False,
    {"kind":"ratio","num":"VIXCLS","den":"VXVCLS"},"배",R(">",1.0),rev(R(">",1.0),R("<",0.95),60),
    latest={"value":round(26.23/25.83,3),"date":"2026-12-10","detail":"VIX 26.23 / VIX3M 25.83"})
add("umich","변동성·심리","sentiment","미시간대 소비자심리","극단적으로 비관적일 때 이후 주식 수익이 좋았던 경우가 많음(역발상)",
    "B",[],fred("UMCSENT"),"1952-11","월간",35,True,{"kind":"level"},"지수",None,R("<",60),
    latest={"value":48,"date":"2026-10"},note="출처 요청으로 FRED에 1개월 늦게 올라옴. 1978년 이전은 UMCSENT1")
add("aaii","변동성·심리","sentiment","AAII 강세-약세 차이","개인투자자가 너무 낙관이면 경고, 너무 비관이면 역발상 진입",
    "C",[],{"series":["AAII"],"source":"https://www.aaii.com/sentimentsurvey"},"1987","주간",1,False,
    {"kind":"level"},"%p",R(">=",20),R("<=",-20),latest={"value":5.7,"date":"2026-12-09","detail":"강세 41.5%, 약세 35.8%"},
    backtest=False,note="전체 과거 자료는 AAII 회원 전용. 지금 값만 보여주고 백테스트에서 빠짐")
# 신용
add("hy_oas","신용","credit","하이일드 스프레드","위험한 회사채 금리가 국채보다 얼마나 높은지. 벌어지면 돈줄이 마름",
    "A",["gz"],fred("BAMLH0A0HYM2"),"2023-12-12 (3년 한도)","일간",1,False,{"kind":"level"},"%",R(">",5.0),
    rev(R(">",5.0),R("<",4.0),180),latest={"value":3.76,"date":"2026-12-10"},backtest=False,
    note="FRED가 2026년 4월부터 최근 3년만 제공. 백테스트는 baa10y로 대신함")
add("baa10y","신용","credit","Baa 회사채 - 10년 국채 금리차","신용 위험의 긴 역사 버전(1986~). 3개월 새 급하게 벌어지면 경고",
    "A",["gz"],fred("BAA10Y"),"1986-01-02","일간",1,False,{"kind":"change_diff","window":63},"%p(3개월 변화)",
    R(">=",0.5),rev(R(">=",0.5),R("<=",-0.5),180),latest={"value":1.56,"date":"2026-12-10","detail":"수준값. 3개월 변화는 과거 자료로 계산"})
# 금리
add("t10y2y","금리","curve","10년-2년 금리차","역전(0 아래)은 1~2년 뒤 경기침체를 여러 번 앞섰음",
    "A",["estrella"],fred("T10Y2Y"),"1976-06-01","일간",1,False,{"kind":"level"},"%p",R("<",0),None,
    latest={"value":0.14,"date":"2026-12-11"})
add("t10y3m","금리","curve","10년-3개월 금리차","Estrella·Mishkin이 침체 예측에 가장 좋다고 본 금리차",
    "A",["estrella"],fred("T10Y3M"),"1982-01-04","일간",1,False,{"kind":"level"},"%p",R("<",0),None,
    latest={"value":0.51,"date":"2026-12-11"})
add("fedfunds","금리","policy","기준금리 6개월 변화","빠르게 올리면 부담, 올린 뒤 내리기 시작하면 완화",
    "B",[],fred("FEDFUNDS"),"1954-07","월간",1,False,{"kind":"change_diff","window":6,"step":"month"},"%p",
    R(">=",0.5),R("<=",-0.25),latest={"value":3.88,"date":"2026-11","detail":"수준값"})
add("breakeven","금리","inflation","10년 기대인플레이션","시장이 보는 앞으로 10년 물가. 높아지면 금리 인상 압력",
    "B",[],fred("T10YIE"),"2003-01-02","일간",1,False,{"kind":"level"},"%",R(">",2.5),None,latest={"value":2.09,"date":"2026-12-11"})
add("real_rate","금리","real_rate","10년 실질금리","물가를 뺀 금리. 높을수록 주식 가치 평가에 부담",
    "B",[],fred("DFII10"),"2003-01-02","일간",1,False,{"kind":"level"},"%",R(">",2.5),None,latest={"value":2.80,"date":"2026-12-10"})
# 유동성
add("fed_bs","유동성","fed_liquidity","연준 자산 4주 변화","연준이 시장에 돈을 넣는지 빼는지",
    "C",[],fred("WALCL"),"2002-12-18","주간",1,False,{"kind":"change_pct","window":4},"%",R("<",-0.5),R(">",0.5),
    latest={"value":6743107,"unit":"백만 달러","date":"2026-12-09","detail":"수준값"})
add("net_liq","유동성","fed_liquidity","순유동성 4주 변화","연준 자산에서 재무부 계좌와 역레포를 빼 시장에 실제 풀린 돈을 봄(실무 지표)",
    "C",[],{"series":["WALCL","WTREGEN","RRPONTSYD"],"source":F+"WALCL ; "+F+"WTREGEN ; "+F+"RRPONTSYD"},"2003-02-07","주간",1,False,
    {"kind":"net_liquidity","window":4},"%",R("<",-2),R(">",2),
    latest={"date":"2026-12-09","detail":"WALCL 6,743,107, TGA 867,519 (백만 달러), RRP 0.376 (십억 달러)"})
add("m2_yoy","유동성","money","M2 통화량 1년 증가율","통화량이 줄면 위험자산에 부담",
    "B",[],fred("M2SL"),"1959-01","월간",28,True,{"kind":"yoy_pct"},"%",R("<",0),R("cross_above",0),
    latest={"value":23532.8,"unit":"십억 달러","date":"2026-10","detail":"수준값"})
add("nfci","유동성","stress_index","시카고 연은 금융여건지수","105개 금융 지표를 묶은 지수. 0 위면 평균보다 빡빡",
    "B",["nfci"],fred("NFCI"),"1971-01-08","주간",5,True,{"kind":"level"},"표준편차",R(">",0),rev(R(">",0),R("<",0),180))
add("stlfsi","유동성","stress_index","세인트루이스 연은 금융스트레스지수","0이 평소. 1 넘으면 스트레스 큼",
    "B",[],fred("STLFSI4"),"1993-12-31","주간",6,True,{"kind":"level"},"표준편차",R(">",0),rev(R(">",1),R("<",0),180),
    latest={"value":-0.4519,"date":"2026-12-04"})
# 경기
add("sahm","경기","labor","삼의 법칙","실업률 3개월 평균이 1년 최저보다 0.5%p 오르면 침체가 시작된 경우가 많았음",
    "A",["sahm"],fred("SAHMREALTIME"),"1959-12","월간",7,False,{"kind":"level"},"%p",R(">=",0.5),None,
    latest={"value":-0.03,"date":"2026-11"},note="실시간 값(그때 알 수 있던 값)이라 백테스트 누출이 적음")
add("unrate","경기","labor","실업률 1년 최저 대비","실업률이 바닥에서 올라오기 시작하는지",
    "B",[],fred("UNRATE"),"1948-01","월간",7,True,{"kind":"from_min_diff","window":12,"step":"month"},"%p",R(">=",0.5),None,
    latest={"value":4.0,"date":"2026-11","detail":"수준값"})
add("claims","경기","labor","신규 실업수당 청구(4주 평균)","해고가 늘기 시작하는 걸 가장 빨리 보여주는 주간 지표",
    "B",[],fred("ICSA"),"1967-01-07","주간",5,True,{"kind":"from_min_pct","window":52,"smooth":4},"%",R(">=",20),
    rev(R(">=",20),R("<=",10),180),latest={"value":193000,"date":"2026-12-05","detail":"수준값"})
add("cpi_yoy","경기","inflation","소비자물가 1년 상승률","물가가 높으면 금리 인하가 늦어짐",
    "B",[],fred("CPIAUCSL"),"1947-01","월간",15,True,{"kind":"yoy_pct"},"%",R(">",4),rev(R(">",4),R("<",3),365),
    latest={"value":337.196,"unit":"지수","date":"2026-11","detail":"수준값"})
add("earnings_yoy","경기","earnings","S&P 500 이익 1년 증가율","기업 이익이 줄기 시작하면 경고, 다시 늘면 진입",
    "B",[],{"series":["Shiller Earnings"],"source":SHILLER},"1871-01","월간",95,True,{"kind":"yoy_pct"},"%",
    R("cross_below",0),R("cross_above",0),note="이익은 분기 뒤 늦게 나와서 3개월 넘게 늦춰서 씀")
# 밸류에이션
add("cape","밸류에이션","valuation","Shiller CAPE","10년 평균 이익 대비 주가. 높으면 이후 10년 수익이 낮았음(타이밍 지표로는 약함)",
    "A",["cs"],{"series":["Shiller PE10"],"source":SHILLER},"1881-01","월간",95,True,{"kind":"level"},"배",R(">",30),R("<",20),
    note="장기(10년) 수익 설명력이 있고 1년 이내 타이밍 근거는 약함")
add("erp","밸류에이션","valuation","이익수익률 - 10년 국채","주식이 채권보다 싼지. 0 아래면 주식이 상대적으로 비쌈",
    "A",["cs"],{"series":["Shiller PE10","Shiller Long Interest Rate"],"source":SHILLER},"1881-01","월간",95,True,
    {"kind":"earnings_yield_gap"},"%p",R("<",0),R(">",3))
# 달러·원자재·코인
add("dollar","달러·원자재","dollar","달러지수 6개월 변화","달러가 급하게 오르면 세계 유동성이 빠듯해짐",
    "B",[],fred("DTWEXBGS"),"2006-01-02","일간",1,False,{"kind":"change_pct","window":126},"%",R(">",5),None,
    latest={"value":124.5892,"date":"2026-12-04","detail":"수준값"})
add("oil","달러·원자재","commodity","WTI 유가 6개월 변화","유가가 급등하면 물가와 소비에 부담",
    "B",[],fred("DCOILWTICO"),"1986-01-02","일간",1,False,{"kind":"change_pct","window":126},"%",R(">",50),None,
    latest={"value":84.21,"date":"2026-12-08","detail":"수준값"})
add("krw","달러·원자재","fx_krw","원/달러 환율 1년 평균 대비","한국에서 원화로 사는 사람에게만 의미. 원화가 약할 때 사면 환율 손해 위험",
    "C",[],fred("DEXKOUS"),"1981-04-13","일간",1,False,{"kind":"ma_gap","window":252},"%",R(">",5),R("<",0),
    latest={"value":1317.46,"date":"2026-12-04","detail":"수준값"})
add("btc_200dma","달러·원자재","crypto","비트코인이 200일 평균 위인가","코인 시장의 위험 선호를 봄. 스테이블코인 투자자에게 참고",
    "C",[],fred("CBBTCUSD"),"2014-12-01","일간(7일)",1,False,{"kind":"ma_gap","window":200},"%",R("cross_below",0),R("cross_above",0),
    latest={"value":47242.56,"date":"2026-12-11","detail":"수준값"})

PRESETS = {
 "trend": {"name":"추세 추종형","for_style":"momentum","why":"가격 추세가 꺾이면 줄이고, 다시 서면 들어감. 근거가 가장 탄탄한 편",
           "items":["spx_10m","spx_mom12_1","baa10y","vix"],"warn_k":1,"entry_k":2,"block_entry_on_warn":True},
 "recession": {"name":"경기침체 경계형","for_style":"value","why":"침체 신호가 없을 때만 들어가고, 침체 신호가 켜지면 경고",
           "items":["t10y3m","sahm","claims","baa10y","spx_10m"],"warn_k":2,"entry_k":1,"block_entry_on_warn":True},
 "fear": {"name":"공포 매수형(역발상)","for_style":"value","why":"공포가 정점을 지나 꺾일 때 들어감. 더 빠질 수 있다는 걸 감수",
           "items":["vix","spx_drawdown","stlfsi","umich","sahm"],"warn_k":1,"entry_k":2,"block_entry_on_warn":False},
 "liquidity": {"name":"유동성형","for_style":None,"why":"시장에 풀리는 돈의 방향을 따라감",
           "items":["net_liq","nfci","m2_yoy","dollar"],"warn_k":2,"entry_k":2,"block_entry_on_warn":True},
 "technical": {"name":"기술적 투자형","for_style":"technical","why":"이동평균·RSI·변동성 구조로 들어갈 때를 고름",
           "items":["spx_200dma","spx_cross","spx_rsi","vix_term"],"warn_k":2,"entry_k":2,"block_entry_on_warn":True},
}
NOT_USED = [
 {"name":"ISM 제조업 PMI","why":"FRED에서 빠짐(라이선스). ISM 유료 자료"},
 {"name":"컨퍼런스보드 경기선행지수(LEI)","why":"유료. FRED의 USSLIND는 2020년에 중단"},
 {"name":"AAII 과거 전체 자료","why":"회원 전용(지금 값만 사용)"},
 {"name":"시장 폭(200일선 위 종목 비율)","why":"무료로 긴 과거 자료를 찾지 못함"},
 {"name":"스테이블코인 시가총액","why":"이 작업 환경에서 그 자료 사이트 접속이 막혀 있어 제외"},
]
GUARDS = {
 "role":"알림 전용. 사고팔지 않고, 이용자가 미리 정한 조건이 왔다고 알려줄 뿐",
 "lookahead":"백테스트는 각 지표의 발표 지연(release_lag_days)만큼 늦춰서 그날 알 수 있던 값만 씀. revised=true 지표는 나중에 고쳐진 값이라 실제보다 좋게 나올 수 있음(ALFRED 원본값으로 바꿀 수 있음)",
 "thresholds":"기준값은 출발점. 절대값 대신 그때까지의 과거 백분위(예: 상위 10%)로도 정할 수 있음. 미래 자료는 안 씀",
 "redundancy":"family가 같은 지표는 사실상 같은 정보. 여러 개 고르면 경고",
 "overfit":"지표를 많이 고를수록 과거에만 맞는 조합이 나오기 쉬움. 학습·검증 기간을 나눠 검증 기간 성적으로 판단",
 "caution":REF["goyal"]["title"],
 "licenses":"FRED 자료는 각 출처의 이용 조건을 따름. S&P 500 일간은 10년, ICE 하이일드는 3년만 공개",
}
out = {"version": 2, "checked": "2026-12-13", "note": "경고·진입 후보 지표. 출처 페이지는 2026-12-13에 직접 확인.",
       "guards": GUARDS, "evidence_grades": {"A":"동료심사 논문에 예측력 근거","B":"공식 기관 지수·통계","C":"실무 관행, 학술 근거 약함"},
       "presets": PRESETS, "items": I, "not_used": NOT_USED}
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "signals", "catalog.json")
json.dump(out, open(p, "w"), ensure_ascii=False, indent=1)
if __name__ == "__main__":
    from collections import Counter
    ids = [i["id"] for i in I]; assert len(ids) == len(set(ids))
    for k, v in PRESETS.items(): assert all(x in ids for x in v["items"]), k
    print(len(I), "items,", sum(i["backtest"] for i in I), "backtestable,", Counter(i["evidence"]["grade"] for i in I))
