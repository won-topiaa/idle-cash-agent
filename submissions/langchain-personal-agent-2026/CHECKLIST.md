# 제출 전 점검표

확인일: 2026-12-21 (KST). 마감: 2026-12-22(화) 20:00 KST, AIFactory 대회 페이지 제출 탭.

## 1. 고정 커밋

- 제출 기준 커밋 해시는 제출 ZIP의 `00_읽어주세요.txt`와 AIFactory 제출 메모에 적었습니다. 이 파일은 그 커밋 안에 들어 있어 자기 해시를 적을 수 없습니다.
- 그 커밋은 `main`에서 이 점검표가 마지막으로 바뀐 커밋입니다: `git log -1 --format=%h -- submissions/langchain-personal-agent-2026/CHECKLIST.md`

## 2. 대회 제출물 5가지

| 요구 사항 | 파일 | 상태 |
|---|---|---|
| 10쪽 설명서: 작품명, 팀명, 문제, 사용 전후 | `description.pdf` (A4 10쪽, 팀 원토피아) | 준비됨 |
| 3분 이내 영상: 사용자와 문제 → 정상 작동 → 중복·정정·거절 → 결과 | `demo.mp4` (2분 57초, 1080p, 영어 내레이션·한국어 자막). 0:00 지민 이야기, 0:36 정상 작동, 1:07 침묵, 1:26 거절 후 기억, 2:27 추적 기록과 재검증, 2:37 실제 LLM 기록과 테스트넷 전송 | 준비됨 |
| 고정 커밋 또는 ZIP, README, 예제 데이터, 실행 방법 | 공개 저장소 github.com/won-topiaa/idle-cash-agent, 고정 커밋(위 1번)과 같은 커밋의 코드 ZIP, `README.md`, `example/scenario.json` | 준비됨 |
| 핵심 실행 기록 5건 이상 (행동, 침묵·보류·승인 거절) | `records/` 9건: 행동 3, 침묵 1, 답변 1, 승인 거절 4 | 준비됨 |
| Deep Agents 단계, 기존 자산과 신규 범위, 알려진 한계 | `README.md`, `description.pdf` 6~9쪽, `docs/tech_note.md` | 준비됨 |

## 3. 테스트와 재생 (API 키 없이, Python 3.13)

| 명령 | 결과 |
|---|---|
| `python tests/run_all.py` | 16가지 모두 통과 (ALL CHECKS PASS) |
| `python run_replay.py` | 80단계 모두 기대 결정과 같음 |
| `python run_replay.py --events submissions/langchain-personal-agent-2026/example/scenario.json --logs submissions/langchain-personal-agent-2026/example/logs` | 지민 시나리오 24단계 모두 같음 |
| `python submissions/langchain-personal-agent-2026/replay.py` | 실제 LLM 기록 9건 재생 9/9 통과, 문장 속 숫자 91개 근거 없음 0 |
| `python tests/recheck_check.py` | 틀린 금리, 다른 풀 이름, 다른 코인 숫자, 금액이 빠진 문장은 승인해도 실행 안 됨, 고친 문장은 통과 |
| `python tests/replay_check.py` | 한 달 수익을 없는 숫자나 다른 옵션(SOL)의 숫자로 바꾼 기록을 재검증이 잡아냄 |

## 4. 실제로 돌린 것과 재생·모의인 것

| 부분 | 실제 | 재생·모의 |
|---|---|---|
| LLM 판단과 문장 | `records/` 9건은 사용자 PC에서 실제 LLM으로 실행 (2026-12-16) | `replay.py`는 그 응답을 기록에서 가져옴. `tests/agent_offline_test.py`, `tests/recheck_check.py`는 대본 모델 |
| 그래프, 도구, 엔진, 승인 단계 | 실제 코드가 매번 실행됨 (재생 포함) | |
| 승인 화면 문장·코드 재검증 | 2026-12-20에 넣음. 테스트와 재생으로 확인 | 기록 9건(12-16)은 그 전에 만들어져, 그때 사용자는 모델이 쓴 문장만 보고 승인함 |
| 서브에이전트 | 실제 실행 기록에서는 실제로 실행 | 재생에서는 최종 답만 기록에서 가져옴 (안의 도구 호출·웹 읽기는 재생 안 함) |
| 돈 옮기기 | 테스트넷만: 승인한 USDC 이동을 테스트 토큰 tUSDC로 Solana 테스트넷에 실제 전송 (실제 돈 없음) | 기본은 모의(paper) 기록. 테스트넷이 아니면 서명 전에 멈춤 (tests/devnet_check.py) |
| 테스트넷 실제 전송 | 사용자 PC 실제 LLM 1회 (2026-12-21): 승인 → tUSDC 2,000개 전송 확인 | logs/real_run/20261221-182716-devnet-act.json, 거래 2gyFYD…BM4t |
| 금리·지갑 자료 | 2026-12에 읽은 실제 금리를 출처·날짜와 저장 | 기록 9건은 저장된 자료(day1, day2)로 돌림. S4·T6 등은 숫자 하나를 바꾼 가정. 실시간 지갑·금리 읽기 코드는 있지만 이번 기록에는 쓰지 않음 |
| 시나리오 기대값 | | 우리가 만든 사례와 기대값. 실제 시장 정확도가 아님 |
| 데모 영상 | 0:31 뒤 에이전트 화면의 대화는 실행 기록 파일에서 가져옴 | 앞 31초 실사 장면과 목소리는 AI로 만든 연출. 0:12~0:28 잠금화면 알림·밀어서 승인 화면은 콘셉트 예시(그런 기능은 아직 없음, 화면에 표시함). 2:27 장면 왼쪽 대화는 재검증 테스트(대본 모델) |

## 5. 개인정보·시크릿

- `.env`는 저장소에 없음 (`.gitignore`), 커밋 이력 전체에서 API 키·토큰·개인키 패턴 검색 결과 없음.
- 지갑은 예시(`data/wallet.json`, 실제 주소 아님). 실행 기록에 사용자 실제 지갑 주소(0x… 또는 솔라나 주소) 없음. 테스트넷 기록에는 이 프로젝트가 만든 테스트넷 전용 지갑·테스트 주소만 있고, 그 지갑 키 파일(`memory/devnet/`)은 저장소에 없음(`.gitignore`).
- 사람은 가상 인물 지민. `profile.json`의 `user` 값("Juwon (sample profile)")은 판단에 쓰지 않는 표시용 이름이고, 기록 05에 그대로 남아 있어 재생 일치를 위해 바꾸지 않음.
- API 키는 사용자 PC의 `.env`에만 둠. 채팅·저장소·기록 어디에도 없음.
