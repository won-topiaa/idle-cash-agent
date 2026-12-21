# Idle Cash Agent

**쉬는 돈 없이, 흔들림 없이.** 놀고 있는 돈은 일하게 하고, 투자는 미리 정한 기준대로 오래 가게 돕는 자산 모으기 에이전트. 놀고 있는 돈을 먼저 알아채고, 다음에 할 일을 근거와 함께 준비해 둔다. 하는 일은 네 가지다.

> 대회 제출물(설명서, 영상, 예제 시나리오, 실제 LLM 실행 기록 9건, 키 없이 돌리는 기록 재생, 점검표)은 [submissions/langchain-personal-agent-2026/](submissions/langchain-personal-agent-2026/)에 있다. 승인 화면 문장은 서버 기록으로 만들고, 모델이 쓴 문장은 코드로 한 번 더 확인한다(`idle_cash/recheck.py`).

1. **놀고 있는 스테이블코인**: 비용과 위험 한도를 따져 이자 받을 곳을 제안한다.
2. **놀고 있는 SOL·ETH**: 팔지 않고 그대로 들고 벌 수 있는 곳을 찾는다.
3. **이자 vs 토큰화 주식**: 오래 안 쓸 돈이면 일부를 토큰화 주식(xStocks)으로 옮길지, 사용자 투자 스타일(모멘텀·가치·기술적)에 맞는 후보와 함께 판단한다.
4. **미리 정한 경고·진입 타이밍 알림**: 사용자와 대화로 고른 지표 묶음을 과거 자료로 시험하고, 그 기준이 다시 맞으면 알려준다. 사고팔지는 사용자가 정한다.

LangChain Deep Agents로 만들었고, 같은 기능을 MCP 서버로도 열어서 Claude(커스텀 커넥터)나 ChatGPT(개발자 모드)에서 바로 쓸 수 있다.

**제안부터 사람 승인, 모의 실행 기록까지 끝까지 돌아간다.** 사용자 PC에서 실제 LLM으로 9번 돌렸고, 승인 질문 7번 중 승인한 3번은 모두 모의 실행 기록까지 마쳤다(`logs/real_run/`). 거절한 4번은 아무것도 실행하지 않았다.

**돈은 사람이 승인해야만 옮긴다.** 돈을 옮기거나 기준을 저장하는 일은 사람이 승인해야 한다. 기본은 모의 실행 기록(paper mode)이고, `IDLE_CASH_EXECUTION=devnet`으로 켜면 승인한 USDC 이동과 같은 금액의 테스트 토큰 tUSDC를 Solana 테스트넷에서 실제로 보낸다(`idle_cash/devnet.py`, 준비는 `python tools/devnet_setup.py`). 실제 돈이 든 지갑의 개인키는 받지 않는다. 새로 알 게 없으면 아무 말도 하지 않는다(silent).

## 바로 돌려보기 (API 키·네트워크 없이)
```
pip install -r requirements.txt
python tests/run_all.py   # 재생 80단계, 지민 시나리오, 테스트까지 16가지를 한 번에, 끝에 실행 기록 묶음을 다시 만든다
python web_app.py --demo  # 화면으로 보기: http://127.0.0.1:8765 (연습 모드, 키 없이)
```

## 화면으로 쓰기 (web_app.py)
브라우저에서 에이전트와 대화하고, 에이전트가 멈추면 **승인·거절 버튼**으로 답한다. 오른쪽에는 할 일 목록(write_todos)과 에이전트가 거친 단계(도구·서브에이전트 호출)가 바로 보인다. 새로 설치할 것은 없다(MCP 서버가 쓰는 starlette·uvicorn 그대로).
- `python web_app.py`: 실제 모델(.env 필요). 대화는 `logs/real_run/<시간>-web.json`에 run_agent.py와 같은 모양으로 저장되고, `LANGSMITH_TRACING=true`면 LangSmith에도 남는다.
- `python web_app.py --demo`: 연습 모드. 키 없이 화면을 확인하는 용도로, 모델 대신 정해진 순서(달러 코인 점검 → 근거 확인 서브에이전트 → 승인 질문)를 따른다. 도구·서브에이전트·승인 단계는 진짜다. 화면에 연습 모드라고 표시되고, 실제 모델 기록으로 저장하지 않는다.
- 이 컴퓨터(127.0.0.1)에서만 열린다. 거절하면 아무것도 실행하지 않고 거절 도구만 부른다(터미널 실행과 같은 `idle_cash/runner.py` 규칙). 링크는 확인된 공식 주소만 보여 준다.

## 제출 자료
- [핵심 실행 기록 묶음](docs/run_logs.md): 맨 앞에 실제 모델 실행 9건(사용자 PC, LangSmith 추적, `logs/real_run/`), 그 뒤에 엔진 기록 12건(실행·침묵·거절·보류·취소·경고·신호 알림)과 승인·거절이 담긴 에이전트 그래프 실행 기록
- [기술 노트](docs/tech_note.md): Deep Agents 구성 단계, 가져다 쓴 것과 직접 만든 것, 한계
- [데모 영상 대본](docs/demo_script.md): 2분 57초, 실사 이야기 + 에이전트 화면, 장면마다 근거 기록 파일
- [신호 백테스트 결과](docs/backtest.md)

## 돈 넣을 곳 (data/venues.json, 16종)
| 자산 | 넣을 곳 |
|---|---|
| 스테이블코인 (이더리움) | Aave USDC, Sky sUSDS, Ethena sUSDe, 토큰화 국채 USDY·BUIDL, Pendle PT 고정금리, 스테이블 LP, 해외 거래소 예치(국내 이용 불가 표시) |
| 스테이블코인 (솔라나, 팬텀) | Jupiter Lend USDC, Save USDC, Kamino USDC |
| ETH | 국내 거래소 스테이킹, Lido stETH, 리스테이킹 |
| SOL (팬텀) | JitoSOL, 국내 거래소 SOL 스테이킹 |

각 항목에 수익이 나오는 구조, 출금 기간, 락업, 자격요건, 위험 요인 점수, 근거 링크가 들어 있다.

### 금리는 실제 자료 (2026년 12월 확인)
모든 금리에 `apy_as_of`(기준일), `apy_source`(출처), `apy_status`(근거 종류)를 붙였다. 실시간은 아니다.

| apy_status | 뜻 | 개수 |
|---|---|---|
| official | 운영사 공식 화면 | 1 |
| data | 독립 데이터 사이트(aavescan, rwa.xyz, aprscope 등) | 7 |
| news | 날짜 있는 기사 | 2 |
| secondary | 공식 수치를 옮긴 정리 글 | 2 |
| estimate | 실제 수치로 계산한 값 | 0 |
| unconfirmed | 최근 수치를 못 찾음 → **추천에서 뺌** | 4 |

수치를 못 찾은 곳: 스테이블 LP, 해외 거래소 예치, 리스테이킹(ether.fi가 2026년 EigenLayer에서 거의 철수), Kamino USDC(사이트 안에서 수치가 엇갈림). 추측한 금리로는 추천하지 않는다.

## 놀고 있는 SOL·ETH (data/coins/day1.json, idle_cash/coins.py)

코인을 팔지 않고 그대로 들고 벌 수 있는 곳을 찾아. 2026년 12월 12일에 확인한 실제 자료야.

| 선택지 | 종류 | 수익률 | 근거 | 나올 때 |
|---|---|---|---|---|
| JitoSOL | 유동성 스테이킹 | 5.05% | solanacompass (10에포크 실현) | 언스테이킹 약 1일, 바로 팔면 0.10% |
| Kamino Lend SOL | 랜딩 | 2.93% | madeonsol (DeFiLlama 집계, 2차 자료) | 바로 |
| Orca SOL-JitoSOL | 같이 움직이는 풀 | 0.97% + JitoSOL 절반 몫 | wealthville (2차) | 바로, TVL $2.7M으로 작음 |
| Orca SOL-USDC | 변동성 풀 | 26.3%로 계산 (오늘 79%, 8월 26.3% 중 낮은 값) | wealthville (2차) | 바로, SOL 절반이 USDC가 됨 |
| Lido stETH | 유동성 스테이킹 | 2.95% | Lido 공식 API 7일 평균 | 1~5일, 바로 팔면 0.05% (가정) |
| Aave v3 ETH | 랜딩 | 1.36% | aavescan | 바로 |
| Uniswap v3 ETH-USDC | 변동성 풀 | 약 6.81% (추정) | dexscreener 하루 거래량으로 계산 | 바로, ETH 절반이 USDC가 됨 |

판단 방법:
- 한 달 기대수익 = 넣은 금액 × 수익률 × 보유일/365 − 들어갈 때·나올 때 비용 − 네트워크 수수료.
- 언스테이킹이 사용자가 정한 "며칠 안에 돈이 필요할 수 있음"(기본 3일)보다 오래 걸리면, 기다리는 대신 바로 팔고 나오는 비용으로 계산해. 그래서 같은 Lido라도 3일 사용자는 한 달 $3.09, 7일 기다릴 수 있는 사용자는 $4.15야.
- 변동성 풀은 비영구적 손실 계산(`idle_cash/il.py`)을 통과해야 해. 사용자가 코인 일부가 바뀌어도 된다고 허용하고, 위험 성향 4 이상이고, 예상 변동폭이 손익분기보다 좁을 때만 추천해. 예: SOL-USDC 풀은 30일 안에 SOL이 4.28% 넘게 오르면 그냥 들고 있는 것보다 손해야.
- 좁은 구간 풀은 실제 손실이 이 계산보다 커. 그래서 이 계산은 가장 좋은 경우로 봐야 해.
- Aave에 stETH를 맡기는 건 예치 이자가 0.00%(사용률 0.18%)라 뺐어. 근거는 `not_used`에 남겨뒀어.

솔라나 언스테이킹은 이제 하루 정도라(에포크 약 26시간), "언스테이킹이 느려서 유동성 스테이킹이 낫다"는 점은 이더리움 쪽에서 더 커.

## 내 계획을 말로 입력하기 (idle_cash/user_plan.py)
"2년은 안 쓸 돈이고 위험은 중간, S&P500이랑 애플·엔비디아·코카콜라만, 한 번에 100달러 넘게는 사지 마"처럼 말하면:
1. 에이전트가 말을 설정 항목으로 바꿔 `draft_user_plan`을 부른다. 항목: 안 쓸 기간, 위험 단계, 목표 수익률, 투자 스타일, 주식 목표 비중, 예비 현금, 한 번 최대·최소 금액, 다시 볼 간격, 주식 판단 켜기, 매수 가능 목록(바꾸기·더하기·빼기).
2. 엔진이 값마다 범위를 확인하고 지금 값과 바뀔 값을 나란히 보여 준다. 범위 밖 값, 없는 항목, 못 바꾼 말, 티커로 못 바꾼 종목 이름은 저장하지 않고 다시 묻는다. 회사 이름은 `data/stocks/names.json`에 있는 것만 티커로 바꾼다.
3. 사람이 승인해야 `save_user_plan`(MCP는 `answer_user_plan` + 확인창)이 저장한다. `profile.json`은 그대로 두고 계획은 에이전트 상태에 따로 저장한다. "원래대로"라고 하면 `reset` 초안을 만든다.
4. 다음 점검부터 저장된 계획으로 판단한다. 계획은 기준만 바꿀 뿐 아무것도 사지 않는다. 점검: `tests/user_plan_check.py`.

## 나만의 토큰화 주식 ETF (idle_cash/portfolio.py)
"기술주 위주로, 한 종목 30% 넘지 않게, 크게 떨어져도 -25% 안쪽"처럼 말하면 그 기준에 맞는 구성을 과거 가격으로 찾는다.
1. 처음부터 다 말하기는 어렵다. 빠진 기준이 있으면 `build_portfolio`가 짜기 전에 가장 중요한 것부터 한두 개씩, 보기를 붙여 묻는다(버틸 수 있는 최대 하락, 목표). "알아서 해"라고 하면 위험 단계 기본값(`profile.json`의 `assumptions_invest.portfolio`)을 쓰고 어떤 값을 썼는지 말한다.
2. 기준: 후보(매수 가능 목록 안, 업종 지정, 넣기·빼기), 한 종목·한 업종 최대 비중, 종목 수, 최대 하락 한도, 목표(위험 대비 수익 최대, 수익 최대, 하락 최소).
3. 10년 월말 가격 중 앞 7년으로 비중을 고르고, 고를 때 안 본 뒤 3년으로 검증한다. 두 기간 모두 S&P 500과 나란히 수익률, 변동성, 최대 하락, 샤프를 보여 준다. 매달 비중 맞추기, 비용·세금 0, 무위험 수익률 0 가정. 같은 자료와 기준이면 항상 같은 답(시드 고정 무작위 탐색 + 1%p씩 옮기는 국소 탐색, numpy 없이 순수 파이썬).
4. 세부 조정: "엔비디아 10%로", "코카콜라 빼"는 지난 결과에서 종목은 그대로 두고 비중만 다시 맞추고, 전후를 보여 준다.
5. 저장은 내 계획과 같은 길: `draft_user_plan {"use_portfolio": true}` → 사람 승인 → 다음 매수부터 이 비중대로 나눈다(여전히 승인 후 모의 매수). 목록에서 빠진 종목은 빼고 나머지를 100%로 다시 맞춘다.
6. 가격 자료: `python tools/fetch_prices.py`를 내 PC에서 돌려 `data/prices/monthly.csv`를 만든다(yfinance가 있으면 배당 포함 수정주가, 없으면 Stooq, 또는 `--from-dir`로 직접 받은 CSV). 자료가 없으면 이 방법을 안내하고 계산하지 않는다. 지금 저장소에는 2015-12~2026-11 월말 종가(yfinance, 배당 포함, 28종목 모두 성공)가 들어 있다. 점검: `tests/portfolio_check.py`(테스트용으로 만든 가짜 가격 사용).
7. 실제 가격 실행 예시: `docs/portfolio_example.md` (`python tools/run_portfolio_example.py`). 후보가 지금 남아 있는 대형주라서 과거 성과가 좋게 나오는 쪽으로 치우친다(생존 편향). 그래서 검증 기간과 이 한계를 항상 같이 보여 준다.

## 이자 받기 vs 토큰화 주식 (idle_cash/stocks.py, data/stocks/day1.json)
판단 순서. 매크로는 마지막이고, 방향이 아니라 속도만 정한다.
1. **기간**: 사용자가 이 돈을 `money_horizon_days` 동안 안 쓴다고 했는데 그게 `min_hold_days`(기본 365일)보다 짧으면 계속 이자 받기(park).
2. **목표 비중**: 차이 = 목표 주식 비중 × (스테이블 + 주식) − 지금 주식. 예비 현금(`keep_liquid_usd`)은 빼고 계산. 차이가 최소 주문(`min_ticket_usd`)보다 작으면 park.
3. **속도(매크로)**: 경고 신호 5개 중 켜진 개수로 이번에 살 몫을 정함. 0~1개 전부, 2~3개 절반, 4~5개 3분의 1. 나머지는 계속 이자 받고 7일 뒤 다시 봄.
   신호: SPY 200일선 아래, VIX > 25, 하이일드 가산금리 > 5%, 10년-2년 < 0, 연준 자산 4주 변화 < −0.5%. 기준값은 `profile.json`의 `assumptions_invest`에서 바꿀 수 있는 가정이다.
   매크로로 주식 수익률을 맞히는 건 표본 밖에서 대부분 실패한다는 연구(Goyal & Welch 2008, 2024) 때문에 예측이 아니라 나눠 사는 속도로만 쓴다.
4. **매수 가능 목록**: 사용자가 `profile.json`의 `invest_preferences.allowed_tokens`에 미리 적어 둔 종목 안에서만 고른다. 목록에 있어도 자료가 오래됐거나 기준에 안 맞으면 이유와 함께 빼고, 자료가 없는 종목은 이름을 알려 준다. 목록 안에 맞는 종목이 없으면 SPYx(목록에 있을 때)로 가고, SPYx도 없으면 계속 이자 받기. 기본값은 SPYx + 27종목 전부.
5. **후보**: 위험 1~2단계는 SPYx만. 3단계는 절반 SPYx + 절반 스타일 후보. 4~5단계는 스타일 후보만.
   - 모멘텀: 1년 수익률 − SPY(상대강도) > 0이고 200일선 위. 섹터는 12-1 모멘텀(지난 12개월에서 최근 1개월 제외)으로 순위.
   - 가치: 예상 PER이 같은 섹터 중앙값보다 낮은 종목. 200일선 아래면 "가치 함정 주의"를 붙임.
   - 기술적: 가격 > 200일선, 50일선 > 200일선, RSI 40~60(상승 추세 속 눌림). RSI 70 이상은 대기.
6. 가격 자료가 10일보다 오래됐거나 xStocks 목록에 없으면 뺀다(이유 표시). 2026-12-13 기준 NFLX·HD·WMT·UNH·XOM·GE·RTX는 오래된 자료, COST는 목록에 없음.

2026-12-13 결과: 경고 2개(SPY 705.29 < 200일선 733.24, VIX 26.23) → 차이 $920의 절반 $460. 모멘텀 후보 SPYx $230 + MRKx·LLYx·KOx 각 $77.
xStocks는 미국인·미국·영국에서 살 수 없고 지역 제한이 있다. 후보는 사용자가 정한 목록과 기준으로 거른 것이지 투자 권유가 아니다. 사는 건 사람이 승인해야 모의 매수로만 기록된다.
`data/stocks/stress_test.json`은 매크로 숫자만 손으로 바꾼 가상 시나리오(실제 자료 아님)다.

## 위험 성향 + 목표 수익률로 추천 (idle_cash/recommend.py)
1. 사용자가 위험 단계(1 안정 ~ 5 공격)와 목표 기대수익률, 맡길 기간을 고른다.
2. 각 투자처의 위험 요인 6개(스마트컨트랙트, 거래상대방, 디페그, 가격·환율, 유동성, 규제)를 0~3점으로 매기고, 가중합으로 1~5단계를 정한다.
3. 기대수익률 = 금리 − 비용(연환산) − 예상손실. 예상손실은 요인 점수별 가정값의 합 (`data/risk_model.json`, 바꿀 수 있음).
4. 자격요건(KYC, 최소금액, 국내 이용 불가), 락업, 출금 기간으로 먼저 거른다.
5. 위험 단계 안에서 목표를 넘는 것 중 위험이 가장 낮은 곳을 추천한다. 목표에 못 미치면 얼마나 모자라는지, 목표를 채우려면 몇 단계 위험이 필요한지 알려준다.

## 경고·진입 신호를 미리 정하고 과거로 시험하기 (idle_cash/signals.py, idle_cash/backtest.py)
1. 후보 지표 33개(추세, 변동성·심리, 신용, 금리, 유동성, 고용, 가치 등)를 출처·시작 연도·근거 등급과 함께 보여주고, 투자 스타일별 추천 묶음 5개를 제안한다 (`data/signals/catalog.json`).
2. 사용자가 대화로 고르고 고친 기준을 초안으로 만들고, 사용자가 승인해야 저장한다(`save_signal_plan`은 사람 승인 필수).
3. 저장한(또는 초안인) 기준을 과거 자료로 돌린다(`backtest_signal_plan`). 매달 말 그때 발표된 값만 쓰고(발표 지연 반영), 다음 달 가격에 산다고 본다.
   - 진입·경고 알림이 몇 번 나왔는지, 알림 뒤 3·6·12개월 S&P 500 수익률과 최대 하락폭
   - '경고 땐 현금, 진입 땐 다시 들어감' 규칙 vs 그냥 들고 있기 (연 수익률, 최대 낙폭)
   - 학습 기간(대개 ~2012년)에서 가장 나은 개수 조합을 고르고, 그 뒤 검증 기간 성적을 따로 보여줌
   - 지표 하나씩의 성적, 지금 켜진 지표
4. 결과: `docs/backtest.md`, `data/signals/backtest_results.json` (`python tools/run_backtests.py`로 다시 만듦).
5. 저장한 기준이 새로 켜지면 알린다(`check_signal_alerts`, `idle_cash/alerts.py`). 같은 경고·진입이 이어지는 동안은 다시 알리지 않는다.
   - 켜진 지표와 값, 지금과 지표가 가장 비슷했던 과거 3번과 그 뒤 12개월 S&P 500, 과거 같은 알림의 성적
   - `as_of`로 과거 날짜를 재생할 수 있다(그날까지 발표된 자료만 씀). 예: 2007-11 말 추세형 경고, 2009-11 말 진입
   - 알림만 준다. 진입 알림 뒤 사용자가 원하면 주식 후보 점검을 하고, 그 계획도 사람이 승인해야 기록된다
   - 내 컴퓨터에서 매일: `python tools/check_alerts.py --fetch` (cron 예시는 파일 안에 있음)

한 번 저장한 기준을 다시 저장하면(같은 날이어도) 알림 기억이 새로 시작된다. 경고와 진입이 같은 날 함께 켜지면 경고를 먼저 보내고 진입은 다음 점검에 보낸다.

자료는 `data/history/`에 있다(FRED·DataHub에서 2026-12-13에 읽은 월간 값, 기술적 묶음용 주간 값). `python tools/fetch_history.py`로 내 컴퓨터에서 원본을 다시 받아 대조할 수 있다. 가격만 본 결과(배당 빠짐, 현금 이자 0%)이고, 에이전트는 사고팔지 않고 알림만 준다.

## 구조
- `idle_cash/scoring.py` 순기대수익률 = 기본 APY − (진입+출금+스왑+체인 간 이동 비용을 연환산). 보상토큰 APY는 빼고 따로 보여줌. 위험 한도(TVL, 보상 비중, 락업, 감사, KYC, 페그) 필터.
- `idle_cash/engine.py` 결정 엔진: propose / revise / reject / silent. 같은 제안·거절한 제안은 다시 안 묻는다(dedupe).
- `idle_cash/coins.py` SOL·ETH 결정 엔진: propose / reject / stale / silent. `idle_cash/il.py` 비영구적 손실 계산.
- `idle_cash/stocks.py` 이자 vs 토큰화 주식 엔진: propose / park / stale / silent. 스타일 3개(모멘텀, 가치, 기술적).
- `idle_cash/signals.py` 신호 기준 고르기: 지표 목록, 초안(draft), 저장(승인 후)·거절, 잘못된 기준은 이유와 함께 거부(invalid).
- `idle_cash/backtest.py` 신호 백테스트: 발표 지연 반영, 학습·검증 분리, 개수 조합 비교, 지표 하나씩 성적.
- `idle_cash/alerts.py` 신호 알림: warn / entry / warn_off / silent / no_plan / no_data. 비슷했던 과거 3번과 과거 같은 알림 성적.
- `idle_cash/agent.py` LangChain Deep Agents: 메인 에이전트 + 서브에이전트 3개(evidence-checker, why-not-explainer, market-analyst). 도구 27개 중 8개(`propose_move`, `cancel_last_move`, `propose_coin_move`, `cancel_coin_move`, `propose_stock_plan`, `cancel_stock_plan`, `save_signal_plan`, `save_user_plan`)는 `interrupt_on`으로 사람 승인 필수.
- `mcp_server.py` MCP 도구 23개: `check_idle_cash`, `list_pools`, `get_status`, `answer_proposal`, `list_venues`, `recommend_venues`, `get_evidence`, `explain_why_not`, `check_idle_coins`, `answer_coin_proposal`, `compare_coin_options`, `check_invest`, `answer_invest_proposal`, `screen_stocks`, `list_signals`, `draft_signal_plan`, `answer_signal_plan`, `get_signal_plan`, `backtest_signal_plan`, `check_signal_alerts`, `draft_user_plan`, `answer_user_plan`, `build_portfolio`.
- `idle_cash/wallet_reader.py` 공개 주소로 잔액만 읽는다(솔라나 RPC, 이더리움 RPC). 개인키·복구 문구는 받지도 쓰지도 않고, 이 모듈에는 서명·전송 기능이 없다(테스트넷 전송은 `idle_cash/devnet.py`).
- `idle_cash/live.py` DefiLlama 무료 yields API에서 실시간 풀 데이터 읽기(본인 컴퓨터에서 실행).
- `data/pools/` 풀 스냅샷. day1~day3은 출처와 날짜가 붙은 실제 수치, day4만 일부러 숫자 하나를 바꾼 가정(what-if). 수수료·브리지 비용·페그는 가정값이고 파일에 그렇게 적어둠.
- `data/wallet.json` 예시 지갑(솔라나 USDC 2,300, SOL 40, 이더리움 ETH 1.5). 실제 주소가 아니다. `events/replay.json` 재생 이벤트.

## 보안
- MCP에서 승인하면 서버가 확인창(elicitation)으로 사람에게 직접 묻는다. 확인창이 없는 앱에서는 승인이 막힌다.
- HTTP 모드는 기본으로 이 컴퓨터에서만 열리고, 원격은 토큰이 있어야 열린다.
- 링크는 `data/official_sites.json`의 확인된 공식 주소만 안내한다. 목록이 바뀌면 링크를 숨기고 경고한다.
- `requirements.txt`는 검증한 버전으로 고정했다.

## 실행
```
pip install -r requirements.txt
python run_replay.py            # LLM·네트워크 없이 시나리오 80단계 재생, logs/에 실행 로그
python tests/mcp_client_smoke.py # MCP 클라이언트로 서버 호출 테스트 (확인창 승인, 거절 포함)
python tests/security_test.py    # 공식 주소만 안내, 원격 접속 잠금, 버전 고정 점검
python tests/agent_offline_test.py # API 키 없이 딥에이전트 그래프 점검
python tests/backtest_check.py   # 백테스트가 미래 자료를 안 쓰는지, 2008·2020 경고가 잡히는지 점검
python tests/alerts_check.py     # 42년치를 한 달씩 돌려 알림이 구간마다 한 번만 오는지 점검
python tests/run_all.py          # 위 점검을 한 번에
python tools/check_alerts.py --fetch  # 내 컴퓨터에서 최신 자료 받아 저장한 기준으로 오늘 알림 확인
python tools/run_backtests.py    # 추천 묶음 5개 백테스트 → docs/backtest.md
python mcp_server.py             # stdio (Claude Desktop)
python mcp_server.py --http      # streamable HTTP, 이 컴퓨터(127.0.0.1:8000)에서만
python mcp_server.py --http --public  # 다른 컴퓨터에서 접속, .env의 MCP_HTTP_TOKEN(32자 이상) 필요
python run_agent.py 2026-12-12 --fresh   # Deep Agent + 승인 프롬프트 (.env 필요), 기록은 logs/real_run/ (순서: docs/real_run.md)
python web_app.py --fresh       # 같은 에이전트를 브라우저 화면으로, 승인·거절 버튼 (http://127.0.0.1:8765)
python tests/web_app_check.py   # 화면 점검: 승인 카드에서 멈춤, 승인은 모의 실행(기본 모드), 거절은 실행 안 함
```

## 실제 지갑으로 데모 (팬텀)
`.env`에 팬텀이 보여주는 **공개 주소**만 넣으면 그 지갑 잔액을 읽어서 쓴다.
```
SOLANA_ADDRESS=팬텀 > 받기(Receive)에 나오는 솔라나 주소
EVM_ADDRESS=팬텀의 이더리움 0x 주소 (선택)
```
- 개인키나 복구 문구(12·24단어)는 절대 넣지 않는다. 형식이 주소가 아니면 거부한다.
- 실제 지갑으로는 서명·전송을 못 한다. 서명은 `tools/devnet_setup.py`가 만든 테스트넷 전용 지갑으로만 하고, 네트워크가 테스트넷이 아니면(genesis hash 확인) 서명 전에 멈춘다. 실제 돈을 옮기는 건 팬텀 앱에서 본인이 직접 해야 한다.
- 솔라나는 마지막 거래 날짜로 "며칠째 놀고 있는지"를 계산한다. 이더리움은 일반 RPC로는 알 수 없어서, 그 잔액은 스스로 "놀고 있다"고 판단하지 않는다.

## API 키
키는 본인 컴퓨터의 `.env` 파일에만 넣는다. 채팅이나 코드, 깃허브에 붙여넣지 않는다.
```
cp .env.example .env    # 그다음 .env를 열어 ANTHROPIC_API_KEY, LANGSMITH_API_KEY 입력
```
`.gitignore`에 `.env`가 들어 있어서 저장소에 올라가지 않는다. LangSmith 기록은 `LANGSMITH_PROJECT` 이름으로 쌓인다.
`snapshot="live"`를 주면 DefiLlama 실데이터를 쓴다. 감사 여부를 모르는 풀은 감사 규칙에서 걸러진다.

## 재생 시나리오
| 단계 | 상황 | 기대 결과 |
|---|---|---|
| S1 | 솔라나 USDC가 5일째 놀고 있음 (실제 금리) | propose: Jupiter Lend 3.23%. Aave(이더리움) 3.34%가 더 높지만 브리지·수수료 빼면 낮음 |
| S1-approve | 사용자 승인 | paper_executed |
| S2 | 같은 실제 자료 | silent |
| S3 | 실제 Save USDC 3.77% (지금보다 높지만 TVL 460만 달러) | reject: 왜 안 들어가는지 한 번만 알림 |
| S4 | **가정**: Jupiter Lend가 1.0%로 떨어짐 | revise: Aave로 옮기면 비용 빼고 2.11% |
| S5 | 사용자 거절 | hold |
| S6 | 같은 조건 | silent (다시 안 물음) |
| R1 | 스테이블 2,000달러, 위험 3, 목표 4% | Sky sUSDS 기대 3.4%, 목표에 0.6%p 모자람 |
| R2 | 위험 2, 목표 4% | 맞는 곳 없음, 3단계 필요 안내 |
| R3 | 위험 4, 목표 4%, 120일 | Pendle PT 기대 4.14% |
| C1 | SOL 39.5개가 7일째 놀고 있음 | propose: JitoSOL 5.05%, 한 달 $9.47. SOL-USDC 풀은 절반이 USDC가 돼서 제외 |
| C1-approve | 사용자 승인 | paper_executed |
| C2 | ETH 1.45개 11일째 | propose: Lido 2.95%, 출금 1~5일이라 바로 파는 비용까지 빼고 한 달 $3.09. Aave ETH $1.38은 기준 미달 |
| C2-decline | 사용자 거절 | hold |
| C3 | 다음 날 | silent |
| C4 / C4b | 일주일 뒤, 자료가 오래됨 | stale 한 번, 그다음 silent |
| C5 | 공격형: 코인 일부 바뀌어도 됨, 위험 4, 예상 변동 3% | propose: SOL-USDC 풀 한 달 $47.11, 손익분기 +4.28% 안내 |
| C6 | 공격형인데 예상 변동 20% | propose: JitoSOL. 풀은 +20%일 때 $190 덜 벌어서 제외 |
| C7 | 답하기 전에 사용자가 SOL을 직접 옮김 | 묻던 제안은 조용히 지우고 ETH 제안 |
| C8 | 7일은 기다릴 수 있는 사용자의 ETH | propose: Lido, 바로 팔 필요 없어서 한 달 $4.15 |
| I1 | USDC 2년 안 씀, 목표 주식 40%, 경고 2개 | propose: 차이 $920의 절반 $460 (SPYx $230 + MRKx·LLYx·KOx) |
| I1-decline / I2 | 거절, 다음 날 같은 조건 | hold, silent |
| I3 / I3-again | 90일 안에 쓸 수도 있는 돈 | park 한 번, 그다음 silent |
| I4 | 하루 넘은 자료는 안 받는 사용자 | stale |
| I5 / I5-approve | 가치 스타일 | propose: MRKx·ABBVx·NVDAx, NVDA는 가치 함정 주의. 승인 → paper_executed |
| I6 / I7 | 이틀 뒤 / 일주일 뒤 | silent(나눠 사는 중) / propose: 남은 차이 $460의 절반 $230, MRK는 자료가 오래돼 빠짐 |
| I8 | 위험 2단계 | propose: SPYx $460만 |
| I9 / approve / cancel | 기술적 스타일 | propose: KOx·AMZNx·MRKx(RSI 40~60), 승인 후 취소 |
| I10 | **가정** 스트레스(경고 4개) | propose: 3분의 1인 $307 |
| I11 | 목표 비중 3% | park: 살 금액이 최소 주문 $50보다 작음 |
| G1~G3 | 모멘텀 사용자가 추세형으로 시작, 모멘텀 빼고 삼의 법칙 넣고 VIX 경고 30으로 → 승인 | draft, draft, saved |
| G4 | 경고 지표만 고름 | invalid: 진입 조건이 없다고 알려줌 |
| G5 / G6 | 기술적 묶음에 HY 스프레드·AAII 추가 → 거절 | draft(긴 과거 자료가 없어서 대체·지금 값 알림만이라고 안내), kept_old |
| G7 / G8 | VIX 경고를 과거 상위 10%로 / 진입 '5개 중 5개'(3개뿐) | draft / invalid |
| G9~G12 | 저장한 기준 백테스트, 초안 백테스트, 원래 기준 유지 | done, draft, done, kept_old |
| G13 / G14 | 기술적 묶음 백테스트 | 주 단위 자료로 계산(2016년부터) |
| G15 | 기준 없이 백테스트 요청 | no_plan |
| H1~H2 | 추세형 저장 | draft, saved |
| H3 / H4 | 2007-11 말로 재생 / 한 달 뒤 | warn(S&P가 10개월선 아래, 2007-11부터) / silent(같은 경고 반복 안 함) |
| H5 / H6 | 2009-11 말 / 한 달 뒤 | entry / silent |
| H7 / H8 | 오늘(자료 2026-11) / 같은 날 다시 | entry(2026-04부터) / silent |
| H9~H11 | 기술적 묶음으로 바꿔 저장, 오늘(자료 2026-12-11) | 새 기억으로 시작, warn(40주선 아래, VIX/VIX3M 1.02) |
| H12 | 저장한 기준 없음 | no_plan |

## 주의
투자 권유가 아니다. 신호 알림은 사용자가 미리 정한 기준이 맞았다는 사실과 과거 비슷한 때의 결과를 보여줄 뿐 예측이 아니고, 검증 기간(2013년~)에는 '경고 땐 현금' 규칙이 그냥 들고 있기보다 수익이 낮았다(`docs/backtest.md`). 주식 후보는 사용자가 정한 스타일 규칙으로 거른 목록이고, 주가·지표는 적힌 날짜의 스냅샷이다(실시간 아님). 금리는 적힌 날짜의 실제 자료지만 계속 바뀐다. 예상손실·수수료·브리지 비용·스왑 비용은 가정값이다. 비영구적 손실 계산은 전체 구간 풀 기준이라 좁은 구간 풀의 실제 손실은 더 크다. 실제 돈을 쓰는 거래 기능은 없다(기본은 모의 실행 기록, 테스트넷 모드에서는 테스트 토큰만 실제로 보냄).

## 딥에이전트가 하는 일

숫자, 기준, 중복 방지는 결정 엔진(`engine.py`)이 정해. LLM이 숫자를 지어내거나 바꾸지 못하게 하려는 거야. 딥에이전트는 규칙 엔진이 못 하는 일을 맡아.

| 역할 | 어떻게 | 도구 |
|---|---|---|
| 신호 기준 상담 | 사용자 스타일에 맞는 묶음을 제안하고, 말로 고친 내용을 초안으로 만든 뒤 백테스트 결과를 같이 보여줌. 저장은 사람 승인 후 | `list_signal_menu`, `draft_signal_plan`, `backtest_signal_plan`, `save_signal_plan` |
| 매일 알림 점검 | 저장한 기준이 새로 맞았을 때만 알림 초안을 그대로 보냄. "지금 사라"는 말은 하지 않음 | `check_signal_alerts` |
| 계획 | 지갑을 점검하고, 근거 확인 후 묻는 순서를 `write_todos`로 세움 | 내장 |
| 근거 확인 (evidence-checker) | 제안 직전에 금리의 출처·날짜·등급(강함/보통/약함/없음)을 보고, 저장된 링크를 열어 그 숫자가 아직 맞는지 비교. 안 맞거나 못 열면 그대로 말함 | `get_evidence`, `check_source` |
| 시장 전망 (market-analyst) | 주식 제안 전에 켜진 경고 신호, 강한·약한 섹터, 후보별 위험, "무엇이 바뀌면 계획이 바뀌는지"를 3줄로 씀. 가격 예측은 안 함 | `get_evidence('macro')`, `screen_stocks` |
| 반문 답하기 (why-not-explainer) | "왜 SOL-USDC 풀은 아니야?" 같은 질문에 엔진이 쓴 비교표로 답함 | `explain_why_not`, `compare_coin_options` |
| 기록 | 점검·답변마다 결정과 근거를 `memory/decisions.jsonl`에 한 줄씩 남김 | `trace.py` |

`propose_move`, `cancel_last_move`, `propose_coin_move`, `cancel_coin_move`, `propose_stock_plan`, `cancel_stock_plan`, `save_signal_plan`은 `interrupt_on`으로 막혀 있어서 사람이 승인해야 실행되고, 실행도 모의로만 기록돼.

`check_source`는 데이터에 저장된 링크만 열고, 페이지 글은 데이터로만 다뤄 (페이지에 적힌 지시는 따르지 않음). 개발 환경에서는 외부 사이트 접속이 막혀 있어서 이 기능은 내 컴퓨터에서 돌려야 확인돼.

`tests/agent_offline_test.py`는 API 키 없이 대본대로 움직이는 가짜 모델로 실제 딥에이전트 그래프를 돌려. 지갑 점검 → 근거 확인 서브에이전트 호출 → 승인 대기 → 승인 → 기록까지, 스테이블코인, SOL, 토큰화 주식(시장 전망 서브에이전트 포함) 세 번 확인하고, 신호 기준 초안 → 승인 대기 → 저장 → 백테스트 → 2007-11 말 재생 경고까지 이어서 확인해.

근거 확인 중에 실제로 하나 찾았어. Jupiter Lend와 Save 금리는 aprscope의 Kamino USDC 페이지 아래 '비슷한 풀' 목록에서 가져온 숫자인데, 출처 설명이 전용 페이지처럼 적혀 있었어. 이제 출처 설명을 그대로 고쳐 적었어.
