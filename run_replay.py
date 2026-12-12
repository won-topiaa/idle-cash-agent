"""Replay the sample events through the deterministic engine and write run logs.
No LLM and no network needed. Usage: python run_replay.py"""
import json, os, shutil
from idle_cash.state import State
from idle_cash.engine import daily_check, answer
from idle_cash.messages import render
from idle_cash.recommend import recommend, render_ko
from idle_cash.krw import krw_check, krw_answer, render_krw

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    profile = json.load(open(os.path.join(HERE, "profile.json")))
    wallet = json.load(open(os.path.join(HERE, "data/wallet.json")))
    steps = json.load(open(os.path.join(HERE, "events/replay.json")))["steps"]
    state_path = os.path.join(HERE, "memory/replay_state.json")
    if os.path.exists(state_path):
        os.remove(state_path)
    logs_dir = os.path.join(HERE, "logs")
    shutil.rmtree(logs_dir, ignore_errors=True)
    os.makedirs(logs_dir)
    state = State(state_path)
    ok = True
    for s in steps:
        if s.get("reset"):
            os.path.exists(state_path) and os.remove(state_path)
            state = State(state_path)
        step_wallet = s.get("wallet", wallet)
        if s["event"] == "recommend":
            r = recommend(s["asset"], s["amount"], s["risk_level"], s["target"], s["hold_days"], profile["preferences"])
            got = r["pick"]["id"] if r["pick"] else "none"
            msg, passed = render_ko(r), got == s["expect"]
            ok &= passed
            json.dump({"step": s["id"], "story": s["story"], "expected": s["expect"], "got": got, "pass": passed,
                       "message_to_user": msg, "result": r},
                      open(os.path.join(logs_dir, f"{s['id']}.json"), "w"), indent=2, ensure_ascii=False)
            print(f"[{'PASS' if passed else 'FAIL'}] {s['id']:<10} expect={s['expect']:<15} got={got:<15} {msg}")
            continue
        if s["event"] in ("krw_check", "krw_answer"):
            if s.get("reset_krw"):
                state.data.pop("krw", None)
            res = (krw_check(state, s["account"], profile, s["today"]) if s["event"] == "krw_check"
                   else krw_answer(state, s["answer"], s["today"]))
            msg = render_krw(res)
            pick = res.get("details", {}).get("to", {}).get("id") if res["decision"] == "propose_krw" else None
            passed = res["decision"] == s["expect"] and (not s.get("expect_pick") or pick == s["expect_pick"])
            ok &= passed
            json.dump({"step": s["id"], "today": s["today"], "event": s["event"], "story": s.get("story"),
                       "expected": s["expect"], "got": res["decision"], "pick": pick, "pass": passed,
                       "message_to_user": msg, "result": res, "state_after": state.data.get("krw")},
                      open(os.path.join(logs_dir, f"{s['id']}.json"), "w"), indent=2, ensure_ascii=False)
            state.save()
            print(f"[{'PASS' if passed else 'FAIL'}] {s['id']:<10} expect={s['expect']:<15} got={res['decision']:<15} "
                  f"{msg or '(조용히 넘어감)'}")
            continue
        if s["event"] == "daily_check":
            pools = json.load(open(os.path.join(HERE, f"data/pools/{s['pools']}.json")))["pools"]
            res = daily_check(state, step_wallet, pools, profile, s["today"])
        else:
            res = answer(state, s["answer"], s["today"])
        msg = render(res)
        passed = res["decision"] == s["expect"]
        ok &= passed
        log = {"step": s["id"], "today": s["today"], "event": s["event"], "story": s.get("story"),
               "expected": s["expect"], "got": res["decision"], "pass": passed,
               "message_to_user": msg, "result": res, "state_after": state.data}
        json.dump(log, open(os.path.join(logs_dir, f"{s['id']}.json"), "w"), indent=2, ensure_ascii=False)
        state.save()
        print(f"[{'PASS' if passed else 'FAIL'}] {s['id']:<10} expect={s['expect']:<15} got={res['decision']:<15} "
              f"{msg or '(조용히 넘어감)'}")
    print("ALL PASS" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
