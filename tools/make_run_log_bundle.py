"""Builds docs/run_logs.md, the run-record bundle for the contest, from the files the checks write:
logs/*.json (run_replay.py, deterministic engine) and traces/agent_offline.json (tests/agent_offline_test.py,
the real Deep Agents graph with a scripted model). Nothing here is typed by hand except the short labels.
Usage: python tests/run_all.py first (or run_replay.py + agent_offline_test.py), then python tools/make_run_log_bundle.py"""
import json, os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (record title, kind, steps, what to look at) - the steps are replay ids in logs/
RECORDS = [
    ("놀고 있는 USDC를 찾아 제안하고, 승인 뒤에만 모의 실행", "실행", ["S1", "S1-approve"],
     "비용을 빼면 Aave(금리 3.34%)보다 Jupiter Lend(3.23%)가 더 벌어서 Jupiter를 골랐다. 승인 전엔 아무것도 움직이지 않는다."),
    ("다음 날 바뀐 게 없으면 말하지 않음", "침묵", ["S2"],
     "같은 자료, 같은 상황이면 메시지를 보내지 않는다."),
    ("금리가 더 높은 새 풀을 거절하고 이유를 한 번만 말함", "거절", ["S3"],
     "연 3.77%로 지금보다 높지만 풀 규모 $4.6M(기준 $50M)과 감사 미확인으로 제외했다."),
    ("조건이 바뀌면 옮기는 비용까지 따져서 수정 제안", "수정 제안", ["S4"],
     "가정 상황: Jupiter 금리가 1.0%로 떨어졌다. 브리지·수수료를 빼도 Aave가 1.11%p 나아서 옮기자고 한다."),
    ("사용자가 거절하면 기억하고 같은 걸 다시 묻지 않음", "보류", ["S5", "S6"],
     "거절한 제안과 그때 차이(1.11%p)를 기억한다. 다음 날 같은 상황에선 말하지 않는다."),
    ("거절 뒤 격차가 0.5%p 넘게 더 벌어졌을 때만 한 번 다시 물음", "수정 제안", ["S7", "S7-decline"],
     "차이가 2.01%p로 0.9%p 더 벌어져서 이유를 밝히고 한 번 더 묻는다. 또 거절하면 다시 보류한다."),
    ("승인 직후 마음이 바뀌면 바로 되돌리기", "취소", ["T3", "T3-approve", "T4"],
     "모의 실행을 취소하고 돈을 지갑으로 되돌린 기록을 남긴다."),
    ("돈이 들어 있는 풀이 위험해지면 바로 경고, 같은 경고는 반복 안 함", "경고", ["T6", "T7"],
     "가정 상황: 풀 규모가 하루에 99% 줄었다. 빼라고 권하지만 옮기는 건 승인 뒤에만 한다."),
    ("자료가 오래되면 제안을 멈추고 한 번만 알림", "보류", ["T10", "T11"],
     "금리 자료가 석 달 전 것이라서 판단하지 않는다. 0%로 착각하지 않고 '확인할 수 없다'고 말한다."),
    ("90일 안에 쓸 돈은 주식으로 보내지 않음", "보류", ["I3", "I3-again"],
     "사용자가 정한 돈의 기간(90일)이 주식 최소 보유 기간(365일)보다 짧아서 이자 받는 곳에 그대로 둔다."),
    ("미리 정한 경고 타이밍이 오면 알리고, 같은 구간엔 다시 안 알림", "신호 알림", ["H3", "H4"],
     "2007-11 말까지 나온 자료만으로 다시 돌린 결과다. 비슷했던 과거 달과 그 뒤 12개월 성적을 같이 보여주고, 사고팔지는 사용자가 정한다."),
    ("오늘 자료로 본 진입 알림", "신호 알림", ["H7", "H8"],
     "2026-11 말 기준 진입 지표 2개가 켜졌다. 같은 날 다시 확인하면 말하지 않는다."),
]

DECISION_KO = {"propose": "제안", "paper_executed": "모의 실행", "silent": "침묵", "reject": "거절", "revise": "수정 제안",
               "hold": "보류(거절 기억)", "paper_cancelled": "모의 실행 취소", "alert": "위험 경고", "stale": "자료 오래됨",
               "park": "이자 받는 곳에 둠", "warn": "경고 알림", "entry": "진입 알림",
               "draft": "기준 초안", "saved": "기준 저장", "done": "백테스트 완료"}


def load(step):
    return json.load(open(os.path.join(HERE, "logs", f"{step}.json")))


def main():
    out = ["# 핵심 실행 기록 묶음", "",
           "이 문서는 `python tools/make_run_log_bundle.py`가 저장소 안의 실행 기록 파일에서 그대로 뽑아 만든 것이다. "
           "사용자에게 간 말은 한 글자도 고치지 않았다. 모든 이동은 모의(paper) 실행이고 실제 거래는 없다.", "",
           "- 엔진 기록: `run_replay.py`가 80단계를 돌리고 단계마다 `logs/<단계>.json`에 상황, 기대값, 결과, 사용자에게 간 말, 그 뒤 기억을 남긴다.",
           "- 에이전트 기록: `tests/agent_offline_test.py`가 실제 Deep Agents 그래프(도구 24개, 승인 게이트 7개, 서브에이전트 3개)를 돌려서 "
           "`traces/agent_offline.json`에 남긴다. 모델의 말만 대본이고 도구와 승인 게이트는 실제 코드다. 실제 LLM으로 돌린 기록은 LangSmith 실행 뒤 추가한다.",
           "- 다시 만들기: `python tests/run_all.py` → `python tools/make_run_log_bundle.py`", ""]
    # summary table
    out += ["## 한눈에 보기", "", "| # | 기록 | 종류 | 단계 | 결과 |", "|---|---|---|---|---|"]
    for i, (title, kind, steps, _) in enumerate(RECORDS, 1):
        got = " → ".join(DECISION_KO.get(load(s)["got"], load(s)["got"]) for s in steps)
        ok = all(load(s)["pass"] for s in steps)
        out.append(f"| {i} | {title} | {kind} | {', '.join(steps)} | {got} {'(기대와 같음)' if ok else '(기대와 다름)'} |")
    out.append("")
    # each record
    for i, (title, kind, steps, why) in enumerate(RECORDS, 1):
        out += [f"## {i}. {title}", "", f"종류: {kind}. {why}", ""]
        for s in steps:
            d = load(s)
            when = d.get("today") or ""
            out.append(f"**{s}** ({when}, {d.get('event')}) 결과: {DECISION_KO.get(d['got'], d['got'])}")
            out.append("")
            msg = d.get("message_to_user")
            if msg:
                out += ["> " + line if line else ">" for line in msg.splitlines()]
            else:
                out.append("> (사용자에게 보낸 말 없음)")
            out += ["", f"기록 파일: `logs/{s}.json`", ""]
    # agent graph trace
    tr = json.load(open(os.path.join(HERE, "traces", "agent_offline.json")))
    out += ["## 에이전트 그래프 실행 기록 (Deep Agents, 승인 게이트 포함)", "",
            "실제 그래프가 어떤 도구를 어떤 순서로 불렀고 어디서 사람 승인을 기다렸는지 보여준다. 마지막 대화는 사용자가 승인 대신 거절한 경우로, "
            "저장 도구가 실행되지 않고 전에 승인한 기준이 그대로 남는 것을 테스트가 확인한다.", ""]
    for n, t in enumerate(tr["turns"], 1):
        inp = t["input"]
        if inp.startswith("resume: "):
            dec = json.loads(inp[8:])["decisions"][0]
            inp = "사람이 승인함" if dec["type"] == "approve" else f"사람이 거절함 (\"{dec.get('message', '')}\")"
        else:
            inp = f"사용자: \"{inp}\""
        out.append(f"{n}. {inp}")
        for st in t["steps"]:
            if "call" in st:
                extra = f" → 서브에이전트 {st['args']['subagent_type']}" if st["call"] == "task" else ""
                out.append(f"    - 도구 호출: `{st['call']}`{extra}")
            elif "result_of" in st:
                c = st["content"]
                dec = st.get("decision")
                if dec:
                    out.append(f"    - 결과: {DECISION_KO.get(dec, dec)}")
                elif c.startswith("User rejected"):
                    out.append("    - 결과: 도구 실행 안 됨 (사람이 거절)")
                elif st["result_of"] == "task":
                    out.append(f"    - 서브에이전트 답: {c}")
            elif "agent_says" in st:
                out.append(f"    - 에이전트: \"{st['agent_says']}\"")
        for a in t.get("stopped_for_approval") or []:
            out.append(f"    - 멈춤: `{a['tool']}` 실행 전 사람 승인 기다림")
    out.append("")
    path = os.path.join(HERE, "docs", "run_logs.md")
    open(path, "w").write("\n".join(out) + "\n")
    print("wrote", path, len(RECORDS), "records,", sum(len(r[2]) for r in RECORDS), "steps,", len(tr["turns"]), "agent turns")


if __name__ == "__main__":
    main()
