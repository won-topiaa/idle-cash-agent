"""Replay the sample events through the deterministic engine and write run logs.
No LLM and no network needed. Usage: python run_replay.py [--events FILE --logs DIR]"""
import json, os
from idle_cash.state import State
from idle_cash.engine import daily_check, answer
from idle_cash.messages import render, render_coin
from idle_cash.coins import coin_check, coin_answer
from idle_cash.stocks import invest_check, invest_answer
from idle_cash.messages import render_invest, render_signals, render_backtest, render_alert
from idle_cash.alerts import check_alerts
from idle_cash.backtest import run_for_state
from idle_cash.signals import load_catalog, draft_plan, signal_answer
import copy
from idle_cash.recommend import recommend, render_ko

HERE = os.path.dirname(os.path.abspath(__file__))


def main(events_path=None, logs_dir=None):
    profile = json.load(open(os.path.join(HERE, "profile.json")))
    wallet = json.load(open(os.path.join(HERE, "data/wallet.json")))
    steps = json.load(open(events_path or os.path.join(HERE, "events/replay.json")))["steps"]
    state_path = os.path.join(HERE, "memory/replay_state.json" if not events_path else "memory/scenario_state.json")
    if os.path.exists(state_path):
        os.remove(state_path)
    logs_dir = logs_dir or os.path.join(HERE, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    for f in os.listdir(logs_dir):  # only the replay's own files; logs/real_run/ (real model runs) is kept
        if f.endswith(".json") and os.path.isfile(os.path.join(logs_dir, f)):
            os.remove(os.path.join(logs_dir, f))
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
        if s["event"] in ("signal_backtest", "signal_alert"):
            if s["event"] == "signal_backtest":
                res = run_for_state(state, load_catalog(), s.get("which"), s["today"])
                msg = render_backtest(res)
            else:
                res = check_alerts(state, load_catalog(), s["today"], s.get("as_of"))
                msg = render_alert(res)
            passed = res["decision"] == s["expect"]
            for path, want in s.get("expect_values", {}).items():
                got_v = res
                for k in path.split("."):
                    got_v = (got_v[k] if isinstance(got_v, dict) else got_v[int(k)] if isinstance(got_v, list) and k.isdigit()
                             and int(k) < len(got_v) else None)
                passed &= got_v == want
            passed &= all(any(w in n for n in res.get("notes", [])) for w in s.get("expect_notes", []))
            ok &= passed
            json.dump({"step": s["id"], "today": s["today"], "event": s["event"], "story": s.get("story"),
                       "user_said": s.get("user_said"), "expected": s["expect"], "got": res["decision"], "pass": passed,
                       "message_to_user": msg, "result": res, "state_after": state.data.get("signals")},
                      open(os.path.join(logs_dir, f"{s['id']}.json"), "w"), indent=2, ensure_ascii=False)
            state.save()
            print(f"[{'PASS' if passed else 'FAIL'}] {s['id']:<10} expect={s['expect']:<15} got={res['decision']:<15} "
                  f"{(msg or '(조용히 넘어감)').splitlines()[0]}")
            continue
        if s["event"] in ("signal_draft", "signal_answer"):
            if s["event"] == "signal_draft":
                res = draft_plan(state, load_catalog(), s["request"], profile, s["today"])
            else:
                res = signal_answer(state, s["answer"], s["today"])
            msg = render_signals(res)
            passed = res["decision"] == s["expect"] and all(any(w in n for n in res.get("notes", []) + res.get("errors", []))
                                                             for w in s.get("expect_notes", []))
            ok &= passed
            json.dump({"step": s["id"], "today": s["today"], "event": s["event"], "story": s.get("story"),
                       "user_said": s.get("user_said"), "request": s.get("request"), "expected": s["expect"],
                       "got": res["decision"], "pass": passed, "message_to_user": msg, "result": res,
                       "state_after": state.data.get("signals")},
                      open(os.path.join(logs_dir, f"{s['id']}.json"), "w"), indent=2, ensure_ascii=False)
            state.save()
            print(f"[{'PASS' if passed else 'FAIL'}] {s['id']:<10} expect={s['expect']:<15} got={res['decision']:<15} "
                  f"{(msg or '').splitlines()[0]}")
            continue
        if s["event"] in ("invest_check", "invest_answer"):
            if s["event"] == "invest_check":
                prof = copy.deepcopy(profile)
                prof["invest_preferences"].update(s.get("prefs", {}))
                prof["preferences"].update(s.get("risk", {}))
                snap = json.load(open(os.path.join(HERE, f"data/stocks/{s['snapshot']}.json")))
                res = invest_check(state, step_wallet, snap, prof, s["today"])
            else:
                res = invest_answer(state, s["answer"], s["today"])
            msg = render_invest(res)
            passed = res["decision"] == s["expect"]
            ok &= passed
            json.dump({"step": s["id"], "today": s["today"], "event": s["event"], "story": s.get("story"),
                       "settings_changed": {**s.get("prefs", {}), **s.get("risk", {})} or None, "expected": s["expect"],
                       "got": res["decision"], "pass": passed, "message_to_user": msg, "result": res,
                       "state_after": state.data.get("stocks")},
                      open(os.path.join(logs_dir, f"{s['id']}.json"), "w"), indent=2, ensure_ascii=False)
            state.save()
            print(f"[{'PASS' if passed else 'FAIL'}] {s['id']:<10} expect={s['expect']:<15} got={res['decision']:<15} "
                  f"{msg or '(조용히 넘어감)'}")
            continue
        if s["event"] in ("coin_check", "coin_answer"):
            if s["event"] == "coin_check":
                prof = copy.deepcopy(profile)
                prof["coin_preferences"].update(s.get("prefs", {}))
                snap = json.load(open(os.path.join(HERE, f"data/coins/{s['snapshot']}.json")))
                res = coin_check(state, step_wallet, snap, prof, s["today"])
            else:
                res = coin_answer(state, s["answer"], s["today"])
            msg = render_coin(res)
            passed = res["decision"] == s["expect"]
            ok &= passed
            json.dump({"step": s["id"], "today": s["today"], "event": s["event"], "story": s.get("story"),
                       "settings_changed": s.get("prefs"), "expected": s["expect"], "got": res["decision"],
                       "pass": passed, "message_to_user": msg, "result": res, "state_after": state.data.get("coins")},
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
    import argparse
    ap = argparse.ArgumentParser(description="Replay events through the engine (no LLM, no network).")
    ap.add_argument("--events", help="another scenario file in the same format (default: events/replay.json)")
    ap.add_argument("--logs", help="where to write the step logs (default: logs/)")
    a = ap.parse_args()
    raise SystemExit(main(a.events, a.logs))
