# Idle Cash Agent

놀고 있는 스테이블코인을 찾아서, 비용과 위험 한도를 따진 뒤 가장 나은 곳을 제안하는 에이전트.
MCP 서버로 만들어서 Claude(커스텀 커넥터)나 ChatGPT(개발자 모드)에서 바로 쓸 수 있다.

**실제 거래는 하지 않는다.** 승인하면 모의 실행 기록만 남는다(paper mode).

## 돈 넣을 곳 (data/venues.json, 18종)
| 자산 | 넣을 곳 |
|---|---|
| 원화 (증권계좌 현금) | 파킹통장, CMA RP형, CMA 발행어음형, KOFR 금리형 ETF, CD금리형 ETF, 머니마켓 ETF, 달러 금리형 ETF(환노출) |
| 스테이블코인 | DeFi 대출풀(Aave 등), Sky sUSDS, Ethena sUSDe, 토큰화 국채 USDY·BUIDL, Pendle PT 고정금리, 스테이블 LP, 해외 거래소 예치(국내 이용 불가 표시) |
| ETH | 국내 거래소 스테이킹, Lido stETH, 리스테이킹 |

각 항목에 수익이 나오는 구조, 출금 기간, 락업, 자격요건, 위험 요인 점수, 근거 링크가 들어 있다.
금리는 샘플이고 `apy_source`에 확인한 출처와 날짜를 적었다. 실제로 쓰기 전엔 실데이터로 바꿔야 한다.

## 위험 성향 + 목표 수익률로 추천 (idle_cash/recommend.py)
1. 사용자가 위험 단계(1 안정 ~ 5 공격)와 목표 기대수익률, 맡길 기간을 고른다.
2. 각 투자처의 위험 요인 6개(스마트컨트랙트, 거래상대방, 디페그, 가격·환율, 유동성, 규제)를 0~3점으로 매기고, 가중합으로 1~5단계를 정한다.
3. 기대수익률 = 금리 − 비용(연환산) − 예상손실. 예상손실은 요인 점수별 가정값의 합 (`data/risk_model.json`, 바꿀 수 있음).
4. 자격요건(KYC, 최소금액, 국내 이용 불가), 락업, 출금 기간으로 먼저 거른다.
5. 위험 단계 안에서 목표를 넘는 것 중 위험이 가장 낮은 곳을 추천한다. 목표에 못 미치면 얼마나 모자라는지, 목표를 채우려면 몇 단계 위험이 필요한지 알려준다.

## 구조
- `idle_cash/scoring.py` 순기대수익률 = 기본 APY − (진입+출금+스왑 비용을 연환산). 보상토큰 APY는 빼고 따로 보여줌. 위험 한도(TVL, 보상 비중, 락업, 감사, KYC, 페그) 필터.
- `idle_cash/engine.py` 결정 엔진: propose / revise / reject / silent. 같은 제안·거절한 제안은 다시 안 묻는다(dedupe).
- `idle_cash/agent.py` LangChain Deep Agents: 메인 에이전트 + 서브에이전트 3개(yield-scout, risk-checker, cost-calculator). `propose_move`는 `interrupt_on`으로 사람 승인 필수.
- `mcp_server.py` MCP 도구 6개: `check_idle_cash`, `list_pools`, `get_status`, `answer_proposal`, `list_venues`, `recommend_venues`.
- `idle_cash/live.py` DefiLlama 무료 yields API에서 실제 풀 데이터 읽기.
- `data/` 샘플 지갑과 샘플 풀 스냅샷(가상 데이터, 실제 프로토콜 아님). `events/replay.json` 재생 이벤트.

## 실행
```
pip install -r requirements.txt
python run_replay.py            # LLM·네트워크 없이 시나리오 12단계 재생, logs/에 실행 로그
python tests/mcp_client_smoke.py # MCP 클라이언트로 서버 호출 테스트
python mcp_server.py             # stdio (Claude Desktop)
python mcp_server.py --http      # streamable HTTP :8000 (ChatGPT 등 원격 연결)
python run_agent.py 2026-12-10   # Deep Agent + 승인 프롬프트 (.env 필요)
```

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
| S1 | USDC가 5일째 놀고 있음 | propose |
| S1-approve | 사용자 승인 | paper_executed |
| S2 | 변화 없음 | silent |
| S3 | 연 40% 새 풀(보상토큰 92%, TVL 작음, 미감사) | reject |
| S4 | 현재 풀 이율 하락 | revise (옮기는 비용 빼고도 나을 때만) |
| S5 | 사용자 거절 | hold |
| S6 | 같은 조건 | silent (다시 안 물음) |
| R1 | 스테이블 2,000달러, 위험 3, 목표 4% | DeFi 대출풀 (기대 4.2%) |
| R2 | 위험 2, 목표 4% | 맞는 곳 없음, 3단계 필요 안내 |
| R3 | 위험 4, 목표 6%, 60일 | Pendle PT (기대 6.9%) |
| R4 | 원화 500만원, 위험 1, 목표 3% | 파킹통장 + 목표 미달 안내 |
| R5 | 원화 500만원, 위험 2, 목표 3% | CMA 발행어음형 (기대 3.0%) |

## 주의
투자 권유가 아니다. 금리는 샘플, 예상손실은 가정값이다. 실제 거래 기능은 없다(모의 실행만).
