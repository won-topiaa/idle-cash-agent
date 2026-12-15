"""The agent picks tokenized stocks only from the user's own buy list (profile invest_preferences.allowed_tokens)."""
import copy, json, os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from idle_cash.stocks import screen, invest_check
from idle_cash.state import State, DEFAULT
from idle_cash.messages import render_invest

snap = json.load(open(os.path.join(HERE, "data/stocks/day1.json")))
prof = json.load(open(os.path.join(HERE, "profile.json")))
wallet = json.load(open(os.path.join(HERE, "data/wallet.json")))
T = "2026-12-13"
fails = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


def run(allowed, risk=3):
    p = copy.deepcopy(prof)
    p["invest_preferences"]["allowed_tokens"] = allowed
    p["preferences"]["risk_level"] = risk
    st = State(os.path.join(HERE, "memory/_buylist_unused.json"))
    st.data = json.loads(json.dumps(DEFAULT))
    return invest_check(st, wallet, snap, p, T)


full = prof["invest_preferences"]["allowed_tokens"]
same = [p["token"] for p in screen(snap, "momentum", T, 10, 3, 3, full)["picks"]] == \
       [p["token"] for p in screen(snap, "momentum", T, 10, 3, 3, None)["picks"]]
check("the shipped list (all 27 + SPYx) picks the same as no list", same)

lst = ["SPYx", "KOx", "PGx", "JNJx", "WMTx", "FAKEx"]
sc = screen(snap, "momentum", T, 10, 3, 3, lst)
check("picks only from the list", all(p["token"] in lst for p in sc["picks"]) and sc["picks"])
check("a token on the list with old data is left out with a reason",
      any(e["ticker"] == "WMT" and "일 지남" in e["reason"] for e in sc["excluded"]))
check("a token on the list with no data is named", sc["buy_list"]["no_data"] == ["FAKEx"])

r = run(lst)
check("proposal stays inside the list", r["decision"] == "propose" and all(x["token"] in lst for x in r["plan"]))
check("message says it picked inside the list", "매수 가능 목록" in render_invest(r) and "FAKEx" in render_invest(r))

r = run(["KOx", "PGx"])
check("without SPYx no index part is added", r["decision"] == "propose" and {x["token"] for x in r["plan"]} <= {"KOx", "PGx"})

r = run(["FAKEx"])
check("nothing on the list fits and no SPYx -> keep earning interest", r["decision"] == "park")

r = run(["KOx"], risk=2)
check("risk 1-2 without SPYx on the list -> keep earning interest", r["decision"] == "park" and "SPYx" in r["reason"])

r = run(["SPYx"], risk=2)
check("risk 1-2 with SPYx -> index only", r["decision"] == "propose" and [x["token"] for x in r["plan"]] == ["SPYx"])

print("BUY LIST CHECK PASS" if not fails else f"BUY LIST CHECK FAIL {fails}")
sys.exit(1 if fails else 0)
