# Idle Cash Agent

놀고 있는 스테이블코인을 찾아서, 비용과 위험 한도를 따진 뒤 가장 나은 곳을 제안하는 에이전트.
MCP 서버로 만들어서 Claude(커스텀 커넥터)나 ChatGPT(개발자 모드)에서 바로 쓸 수 있다.

**실제 거래는 하지 않는다.** 승인하면 모의 실행 기록만 남는다(paper mode).

## 돈 넣을 곳 (data/venues.json, 23종)
| 자산 | 넣을 곳 |
|---|---|
| 원화 (증권계좌 현금) | 파킹통장, CMA RP형, CMA 발행어음형, KOFR 금리형 ETF, CD금리형 ETF, 머니마켓 ETF, 달러 금리형 ETF(환노출) |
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
| data | 독립 데이터 사이트(aavescan, rwa.xyz, aprscope, 한경 데이터센터 등) | 7 |
| news | 날짜 있는 기사 | 3 |
| secondary | 공식 수치를 옮긴 정리 글 | 5 |
| estimate | 실제 수치로 계산(예: CD 3.42% − ETF 총보수 0.02%) | 2 |
| unconfirmed | 최근 수치를 못 찾음 → **추천에서 뺌** | 5 |

수치를 못 찾은 곳: 머니마켓 ETF, 스테이블 LP, 해외 거래소 예치, 리스테이킹(ether.fi가 2026년 EigenLayer에서 거의 철수), Kamino USDC(사이트 안에서 수치가 엇갈림). 추측한 금리로는 추천하지 않는다.

## 위험 성향 + 목표 수익률로 추천 (idle_cash/recommend.py)
1. 사용자가 위험 단계(1 안정 ~ 5 공격)와 목표 기대수익률, 맡길 기간을 고른다.
2. 각 투자처의 위험 요인 6개(스마트컨트랙트, 거래상대방, 디페그, 가격·환율, 유동성, 규제)를 0~3점으로 매기고, 가중합으로 1~5단계를 정한다.
3. 기대수익률 = 금리 − 비용(연환산) − 예상손실. 예상손실은 요인 점수별 가정값의 합 (`data/risk_model.json`, 바꿀 수 있음).
4. 자격요건(KYC, 최소금액, 국내 이용 불가), 락업, 출금 기간으로 먼저 거른다.
5. 위험 단계 안에서 목표를 넘는 것 중 위험이 가장 낮은 곳을 추천한다. 목표에 못 미치면 얼마나 모자라는지, 목표를 채우려면 몇 단계 위험이 필요한지 알려준다.

## 구조
- `idle_cash/scoring.py` 순기대수익률 = 기본 APY − (진입+출금+스왑+체인 간 이동 비용을 연환산). 보상토큰 APY는 빼고 따로 보여줌. 위험 한도(TVL, 보상 비중, 락업, 감사, KYC, 페그) 필터.
- `idle_cash/engine.py` 결정 엔진: propose / revise / reject / silent. 같은 제안·거절한 제안은 다시 안 묻는다(dedupe).
- `idle_cash/agent.py` LangChain Deep Agents: 메인 에이전트 + 서브에이전트 3개(yield-scout, risk-checker, cost-calculator). `propose_move`는 `interrupt_on`으로 사람 승인 필수.
- `mcp_server.py` MCP 도구 6개: `check_idle_cash`, `list_pools`, `get_status`, `answer_proposal`, `list_venues`, `recommend_venues`.
- `idle_cash/wallet_reader.py` 공개 주소로 잔액만 읽는다(솔라나 RPC, 이더리움 RPC). 개인키·복구 문구는 받지도 쓰지도 않고, 서명·전송 기능이 없다.
- `idle_cash/live.py` DefiLlama 무료 yields API에서 실시간 풀 데이터 읽기(본인 컴퓨터에서 실행).
- `data/pools/` 풀 스냅샷. day1~day3은 출처와 날짜가 붙은 실제 수치, day4만 일부러 숫자 하나를 바꾼 가정(what-if). 수수료·브리지 비용·페그는 가정값이고 파일에 그렇게 적어둠.
- `data/wallet.json` 예시 지갑(솔라나 USDC 2,300, SOL 3). 실제 주소가 아니다. `events/replay.json` 재생 이벤트.

## 실행
```
pip install -r requirements.txt
python run_replay.py            # LLM·네트워크 없이 시나리오 12단계 재생, logs/에 실행 로그
python tests/mcp_client_smoke.py # MCP 클라이언트로 서버 호출 테스트
python mcp_server.py             # stdio (Claude Desktop)
python mcp_server.py --http      # streamable HTTP :8000 (ChatGPT 등 원격 연결)
python run_agent.py 2026-12-10   # Deep Agent + 승인 프롬프트 (.env 필요)
```

## 실제 지갑으로 데모 (팬텀)
`.env`에 팬텀이 보여주는 **공개 주소**만 넣으면 그 지갑 잔액을 읽어서 쓴다.
```
SOLANA_ADDRESS=팬텀 > 받기(Receive)에 나오는 솔라나 주소
EVM_ADDRESS=팬텀의 이더리움 0x 주소 (선택)
```
- 개인키나 복구 문구(12·24단어)는 절대 넣지 않는다. 형식이 주소가 아니면 거부한다.
- 이 프로그램은 서명·전송을 못 한다. 실제로 옮기는 건 팬텀 앱에서 본인이 직접 확인하고 서명해야 한다.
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
| R4 | 원화 500만원, 위험 1, 목표 3% | 파킹통장 2.7%, 목표 미달 안내 |
| R5 | 원화 500만원, 위험 2, 목표 3% | CMA 발행어음형 3.10% (기대 3.0%) |

## 주의
투자 권유가 아니다. 금리는 적힌 날짜의 실제 자료지만 계속 바뀐다. 예상손실·수수료·브리지 비용은 가정값이다. 실제 거래 기능은 없다(모의 실행만).

## 증권계좌 예수금 (원화)

주식 판 돈이 증권계좌에 그대로 있으면 예탁금 이용료(연 0.4~1.05%, 그린포스트 2026-07-23 기사 기준)만 붙어. 에이전트는 이 돈을 언제 다시 쓸지(`planned_uses`)까지 남은 날짜를 보고, 그 기간 동안 어디 두는 게 가장 나은지 원화로 비교해.

- 비교 대상: 파킹통장, CMA(RP형·발행어음형), KOFR·CD금리 ETF, 달러 금리 ETF (`data/venues.json`의 KRW 항목)
- 계산: (금리 − 사고파는 비용을 기간에 맞춰 연환산 − 예상손실 − 지금 예수금 이용료) × 금액 × 날짜/365
- ETF 왕복 비용 0.03%는 가정이라 표시해둠. 며칠만 둘 돈이면 이 비용 때문에 ETF가 오히려 손해라서 빠짐
- 출금해야 하는 날이 정해져 있으면 출금이 그보다 오래 걸리는 곳은 빼
- 더 받는 돈이 `krw.min_gain_krw`(기본 5천원)보다 적으면 말 안 함
- 거절한 제안은 0.5%p 이상 좋아지기 전엔 다시 안 물어봄. 그 사이 예수금을 직접 쓰면 제안을 지움
- 증권사 로그인이나 주문은 없음. 계좌 정보는 `BROKERAGE_ACCOUNT_FILE`로 사용자가 직접 만든 파일을 넣고, 실행은 모의로만 기록

| 단계 | 상황 | 결과 |
|---|---|---|
| K1 | 1,000만원 8일째 방치, 쓸 계획 없음 | CMA 발행어음형 제안, 30일에 약 17,014원 더 |
| K2·K4 | 같은 제안 / 거절 후 | 조용히 |
| K5 | 3일 뒤 공모주 청약 | 1,701원뿐이라 조용히 (ETF는 손해) |
| K5b | 14일 뒤 등록금 출금 | CMA 발행어음형 제안, 약 7,940원 더 |
| K6 | 예수금 150만원 | 옮길 돈 50만원이라 조용히 |
| K8 | 그 사이 주식 매수 | 제안 지우고 조용히 |

MCP 도구: `check_idle_krw`, `compare_krw_options`(읽기 전용, 날짜·금액·증권사 바꿔보기), `answer_krw_proposal`. 에이전트에서는 `propose_krw_move`가 사람 승인 뒤에만 실행돼.

## 딥에이전트가 하는 일

숫자, 기준, 중복 방지는 결정 엔진(`engine.py`, `krw.py`)이 정해. LLM이 숫자를 지어내거나 바꾸지 못하게 하려는 거야. 딥에이전트는 규칙 엔진이 못 하는 일을 맡아.

| 역할 | 어떻게 | 도구 |
|---|---|---|
| 계획 | 코인 지갑과 예수금을 둘 다 점검하고, 근거 확인 후 묻는 순서를 `write_todos`로 세움 | 내장 |
| 근거 확인 (evidence-checker) | 제안 직전에 금리의 출처·날짜·등급(강함/보통/약함/없음)을 보고, 저장된 링크를 열어 그 숫자가 아직 맞는지 비교. 안 맞거나 못 열면 그대로 말함 | `get_evidence`, `check_source` |
| 반문 답하기 (why-not-explainer) | "왜 CD금리 ETF는 아니야?" 같은 질문에 엔진이 쓴 비교표로 답함 | `explain_why_not` |
| 원화 계획 (krw-planner) | "7일 뒤에 쓸 거면?", "500만원이면?" 같은 가정으로 다시 비교 | `compare_krw_options` |
| 기록 | 점검·답변마다 결정과 근거를 `memory/decisions.jsonl`에 한 줄씩 남김 | `trace.py` |

`propose_move`, `propose_krw_move`, `cancel_last_move`는 `interrupt_on`으로 막혀 있어서 사람이 승인해야 실행되고, 실행도 모의로만 기록돼.

`check_source`는 데이터에 저장된 링크만 열고, 페이지 글은 데이터로만 다뤄 (페이지에 적힌 지시는 따르지 않음). 개발 환경에서는 외부 사이트 접속이 막혀 있어서 이 기능은 내 컴퓨터에서 돌려야 확인돼.

`tests/agent_offline_test.py`는 API 키 없이 대본대로 움직이는 가짜 모델로 실제 딥에이전트 그래프를 돌려. 예수금 점검 → 근거 확인 서브에이전트 호출 → 승인 대기 → 승인 → 기록까지 확인해.

근거 확인 중에 실제로 하나 찾았어. Jupiter Lend와 Save 금리는 aprscope의 Kamino USDC 페이지 아래 '비슷한 풀' 목록에서 가져온 숫자인데, 출처 설명이 전용 페이지처럼 적혀 있었어. 이제 출처 설명을 그대로 고쳐 적었어.
