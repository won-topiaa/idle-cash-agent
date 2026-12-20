"""Replays the recorded real-model runs (records/*.json) with no API key and no network.

What is replayed and what runs again:
- The model's words and tool-call choices come from the record (a stand-in model returns them in order).
- Everything else runs again for real: the Deep Agents graph, every tool and the rule engine, the approval
  stops (interrupt_on) answered with the recorded human answer, the decision log, and the code re-check
  (idle_cash/recheck.py) at each approval stop and over the whole run.
- Subagents: their final answers come from the record (the record keeps what the subagent returned, not the
  calls it made inside), so a subagent's own tool calls and its web reads are not replayed.

For each record it compares the tool sequence and every tool result with the record, then re-checks the run.
  python submissions/langchain-personal-agent-2026/replay.py            # all records, writes eval/replay_results.json
  python submissions/langchain-personal-agent-2026/replay.py 03-coin-reject.json
"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
REC = os.path.join(HERE, "records")


def child(path: str, state: str, trace: str) -> dict:
    """Runs in its own process, so each record starts from clean module state."""
    rec = json.load(open(path))
    entry = next(r for r in json.load(open(os.path.join(REC, "index.json")))["records"]
                 if r["file"] == os.path.basename(path))
    KNOWN = {k["tool"]: k for k in entry.get("known_differences", [])}
    os.environ["IDLE_CASH_AGENT_STATE"] = state
    os.environ["IDLE_CASH_TRACE"] = trace
    os.environ["IDLE_CASH_SNAPSHOT"] = rec.get("snapshot") or "day1"
    sys.path.insert(0, ROOT)
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage
    from idle_cash import agent as A
    from idle_cash.runner import run_turn, message_log
    from idle_cash.recheck import check_record

    class Recorded(GenericFakeChatModel):
        def bind_tools(self, tools, **kw):
            return self

    main, n = [], 0
    for m in rec["messages"]:
        if m["type"] != "ai":
            continue
        calls = []
        for tc in m.get("tool_calls") or []:
            n += 1
            calls.append({"name": tc["name"], "args": tc["args"], "id": f"rec{n}", "type": "tool_call"})
        main.append(AIMessage(content=m["content"], tool_calls=calls))
    sub_answers = [AIMessage(content=m["content"]) for m in rec["messages"] if m["type"] == "tool" and m.get("tool") == "task"]
    sub_model = Recorded(messages=iter(sub_answers))
    A.SUBAGENTS[:] = [dict(s, model=sub_model) for s in A.SUBAGENTS]
    agent = A.build_agent(model=Recorded(messages=iter(main)))
    cfg = {"configurable": {"thread_id": "replay"}}
    answers = [a["human"] == "approve" for t in rec["turns"] for a in t["approvals"]]
    replayed_turns, error, out = [], None, None
    try:
        for t in rec["turns"]:
            out, turn = run_turn(agent, cfg, t["user"], lambda req: answers.pop(0) if answers else False,
                                 show=lambda *_: None)
            replayed_turns.append(turn)
    except Exception as e:  # the graph asked the model for more than the record holds: the run diverged
        error = f"{type(e).__name__}: {e}"[:300]
    msgs = [message_log(m) for m in (out or {}).get("messages", [])] if out else []

    # compare tool results with the record, in order
    rec_tools = [(m.get("tool"), m["content"]) for m in rec["messages"] if m["type"] == "tool"]
    new_tools = [(m.get("tool"), m["content"]) for m in msgs if m["type"] == "tool"]
    same_seq = [t for t, _ in rec_tools] == [t for t, _ in new_tools]
    compared = []
    for (rt, rc), (nt, nc) in zip(rec_tools, new_tools):
        if rt == "task":
            compared.append({"tool": rt, "result": "from record (subagent)"})
            continue
        # same text; or the record kept only the first 6,000 characters (older logs) and the rest matches
        if rc == nc or (len(rc) >= 6000 and nc.startswith(rc)):
            compared.append({"tool": rt, "result": "same"})
            continue
        k = KNOWN.get(rt)
        if k and rc.startswith(k["recorded_starts"]) and nc.startswith("Error"):
            compared.append({"tool": rt, "result": "known difference (both errors)", "why": k["why"]})
            continue
        compared.append({"tool": rt, "result": "differs", "recorded": rc[:160], "replayed": nc[:160]})
    profile = json.load(open(os.path.join(ROOT, "profile.json")))
    replayed_record = {"messages": msgs, "turns": replayed_turns}
    gates = [json.loads(l) for l in open(trace)] if os.path.exists(trace) else []
    gates = [{"tool": g["inputs"]["tool"], "verdict": g["decision"], "problems": g["evidence"][0]["problems"],
              "server_text": g["evidence"][0]["server_text"]} for g in gates if g["event"] == "gate_recheck"]
    rechk = check_record(replayed_record, profile)
    finals_same = [t["final_answer"] for t in replayed_turns] == [t["final_answer"] for t in rec["turns"]]
    decisions_same = ([a["human"] for t in replayed_turns for a in t["approvals"]]
                      == [a["human"] for t in rec["turns"] for a in t["approvals"]])
    return {"error": error, "tool_sequence_same": same_seq, "tools": compared,
            "approval_answers_same": decisions_same, "final_answers_same": finals_same,
            "gate_recheck": gates, "run_recheck": rechk,
            "ok": not error and same_seq and decisions_same and finals_same
            and all(c["result"] != "differs" for c in compared) and rechk["ok"]
            and all(g["verdict"] == "pass" for g in gates)}


def main():
    idx = json.load(open(os.path.join(REC, "index.json")))["records"]
    only = set(sys.argv[1:])
    by_file = {r["file"]: r for r in idx}
    for f in list(only):  # a record that continues another run needs that run first
        while by_file.get(f, {}).get("continues_from"):
            f = by_file[f]["continues_from"]
            only.add(f)
    tmp = tempfile.mkdtemp()
    states, results = {}, []
    for r in idx:
        if only and r["file"] not in only:
            continue
        state = states.get(r["continues_from"]) or os.path.join(tmp, r["file"] + ".state.json")
        trace = os.path.join(tmp, r["file"] + ".trace.jsonl")
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", os.path.join(REC, r["file"]), state,
                            trace], cwd=ROOT, capture_output=True, text=True)
        try:
            res = json.loads(p.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            res = {"ok": False, "error": (p.stderr or p.stdout)[-600:]}
        states[r["file"]] = state
        res = {"file": r["file"], "case": r["case"], "what": r["what"], **res}
        results.append(res)
        tools = res.get("tools", [])
        same = sum(1 for t in tools if t["result"] in ("same", "from record (subagent)"))
        known = sum(1 for t in tools if t["result"].startswith("known"))
        gates = ", ".join(f"{g['tool']} {g['verdict']}" for g in res.get("gate_recheck", [])) or "승인 단계 없음"
        rc = res.get("run_recheck", {})
        print(f"{'ok  ' if res['ok'] else 'FAIL'} {r['file']:30} 도구 {same}/{len(tools)} 일치{f' (+{known} 알려진 차이)' if known else ''} · 재검증 숫자 "
              f"{rc.get('figures_checked', 0)}개 중 근거 없음 {rc.get('unsupported_total', '?')} · 승인 단계: {gates}"
              + (f" · 오류 {res['error']}" if res.get("error") else ""))
    out = {"note": "기록된 실제 LLM 응답으로 그래프·도구·승인·재검증을 다시 돌린 결과 (API 키·네트워크 없음). "
                   "모델의 말과 서브에이전트의 답은 기록에서 가져왔다.",
           "passed": sum(r["ok"] for r in results), "total": len(results), "results": results}
    if not only:
        os.makedirs(os.path.join(HERE, "eval"), exist_ok=True)
        json.dump(out, open(os.path.join(HERE, "eval", "replay_results.json"), "w"), ensure_ascii=False, indent=2)
    print(f"REPLAY {'PASS' if out['passed'] == out['total'] else 'FAIL'}: {out['passed']}/{out['total']}")
    sys.exit(0 if out["passed"] == out["total"] else 1)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        print(json.dumps(child(*sys.argv[2:5]), ensure_ascii=False))
    else:
        main()
