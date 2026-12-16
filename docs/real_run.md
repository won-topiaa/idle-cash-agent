# 실제 모델로 돌리기 (내 컴퓨터에서, 약 20분)

대회 제출물에 "핵심 실행 기록 5건 이상(행동한 사례, 침묵·보류·승인 거절 사례)"이 들어간다. 지금 기록(`docs/run_logs.md`)은 대본 모델로 만든 것이라, 아래 순서로 실제 모델 기록을 만든다. 키는 `.env`에만 넣고 채팅이나 저장소에는 절대 넣지 않는다.

## 1. 준비 (한 번만)
```
git pull
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # .env를 열어 ANTHROPIC_API_KEY, LANGSMITH_API_KEY 입력 (LANGSMITH_TRACING=true 그대로)
.venv/bin/python tests/run_all.py   # 키 없이 도는 점검. ALL CHECKS PASS 가 나와야 함 (Windows: .venv\Scripts\python)
rm -f memory/agent_state.json # 이전 기록 없이 처음부터 시작
```

## 2. 실행 6번 (순서대로)
가상환경의 python을 직접 쓴다: `.venv/bin/python` (Windows는 `.venv\Scripts\python`). 아래 표의 `python`은 이것으로 바꿔 읽는다.

| # | 명령 | 승인 질문 | 남기려는 사례 |
|---|---|---|---|
| 1 | `IDLE_CASH_SNAPSHOT=day1 python run_agent.py 2026-12-12 --fresh --answers y --label act` | y | 제안하고 승인 후 모의 실행 |
| 2 | `IDLE_CASH_SNAPSHOT=day2 python run_agent.py 2026-12-13 --answers n --label silent` | 안 뜨는 게 정상 | 할 일이 없으면 조용히 있음 (1번 상태를 이어 씀, `--fresh` 없음) |
| 3 | `python run_agent.py 2026-12-12 --fresh --ask "SOL이랑 ETH 놀고 있는 거 점검해줘" --answers n --label coin-reject` | n | 사람이 거절하면 실행 안 함 |
| 4 | `python run_agent.py 2026-12-13 --fresh --ask "남는 스테이블코인으로 토큰화 주식 살지 점검해줘" --answers <y 또는 n> --label invest` | 내 판단대로 | 이자로 둘지 투자할지 판단 |
| 5 | `python run_agent.py 2026-12-13 --fresh --ask "경기침체 경고 신호 기준 같이 정하자" --then "경기침체 경계형 묶음 그대로 저장해줘" --answers n --label signal-reject` | n | 신호 저장을 거절하면 저장 안 함 (두 번째 말은 `--then`) |
| 6 | `python run_agent.py 2026-12-12 --fresh --ask "왜 Ethena는 아니야?" --label why-not` | 없음 | 왜 안 골랐는지 설명 |

- `--fresh`: 빈 상태에서 시작한다. 앞 실행에서 남은 대기 제안 때문에 조용히 끝나는 일을 막는다.
- `--answers`: 승인 질문에 순서대로 답한다. 답을 다 쓴 뒤에 승인 질문이 더 나오면 거절로 처리한다(키보드 입력을 기다리지 않음).
- `--then`: 답이 나온 뒤 이어서 보낼 내 말. 여러 번 쓸 수 있다. 직접 이어서 치고 싶으면 `--chat`.
- Windows PowerShell은 `IDLE_CASH_SNAPSHOT=day1 python ...` 대신 `$env:IDLE_CASH_SNAPSHOT="day1"; python ...`, 2번은 `"day2"`로 바꾸고, 3번부터는 `Remove-Item Env:IDLE_CASH_SNAPSHOT`로 지운 뒤 돌린다.

실제 모델이라 말과 결과가 위 표와 다를 수 있다. 다르면 다시 돌리지 말고 그대로 둔다. 그 기록도 제출 자료가 된다.

첫 시도(2026-12-16) 기록은 `logs/real_run/2026-12-16-first-try/`에 그대로 두었다. 그때는 에이전트가 승인 도구를 부르지 않고 채팅으로 "진행할까?"를 물었고, 실행이 한 턴뿐이라 답할 수 없었고, 모든 실행이 1번의 대기 제안을 이어받아 조용히 끝났다. 그래서 시스템 프롬프트에 "승인 도구 호출이 곧 질문"이라는 규칙을 넣고, `run_agent.py`에 `--fresh`, `--answers`, `--then`을 넣었다(`tests/run_agent_check.py`로 점검).

## 3. 기록이 남는 곳
- `logs/real_run/<시간>-<label>.json`: 질문, 도구 호출 순서, 승인 질문과 내 답(y/n), 최종 답, 전체 메시지
- LangSmith 프로젝트 `idle-cash-agent`: 같은 실행의 단계별 추적. 심사위원에게 보여줄 실행은 LangSmith에서 공유 링크를 만들 수 있다(공개 여부는 직접 결정)
- `memory/` 폴더: 상태 파일. 저장소에 안 올라감

## 4. 올리기 전에
- `.env`에 실제 지갑 주소(SOLANA_ADDRESS, EVM_ADDRESS)를 넣고 돌렸다면 기록에 그 공개 주소와 잔액이 들어간다. 올릴지 직접 정한다.
- 확인 후: `git add logs/real_run && git commit -m "Add real model run logs (second try)" && git push origin main` (main 브랜치에서)
- 그다음 Claude에게 말하면 `docs/run_logs.md`, 보고서 한계 절, 기술 노트를 실제 기록으로 바꾼다.
