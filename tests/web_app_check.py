"""Checks the local web screen (web_app.py) in practice mode: no key, no network, a fixed stand-in model with the
real tools, subagent and approval gate. The page loads; a wallet check stops at the approval card; 승인 runs the
paper step; on a fresh chat 거절 runs nothing and records the decline; nothing is saved as a real-model run;
the server only listens on 127.0.0.1."""
import os, sys, json, tempfile, glob
tmp = tempfile.mkdtemp()
os.environ["IDLE_CASH_AGENT_STATE"] = os.path.join(tmp, "state.json")
os.environ["IDLE_CASH_TRACE"] = os.path.join(tmp, "decisions.jsonl")
os.environ["IDLE_CASH_SNAPSHOT"] = "day1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
before = set(glob.glob(os.path.join(ROOT, "logs/real_run/*")))
sys.argv = ["web_app.py", "--demo"]
import web_app
from starlette.testclient import TestClient

fails = []


def check(name, ok, info=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  {info}"))
    if not ok:
        fails.append(name)


c = TestClient(web_app.app)
check("page loads", c.get("/").status_code == 200 and "승인 화면" in c.get("/").text)
i = c.get("/api/info").json()
check("practice mode is labeled", i["demo"] is True)

r = c.post("/api/send", json={"text": "코인 지갑에 놀고 있는 돈 점검해줘", "today": "2026-12-12"}).json()
check("check stops at the approval card", r["status"] == "approval" and r["asks"][0]["tool"] == "propose_move", r)
check("the card shows the engine's own question", "Jupiter Lend" in r["asks"][0]["summary"] and "모의 실행할까" in r["asks"][0]["summary"], r)
tools = [s["tool"] for s in r["steps"]]
check("plan, check and evidence subagent ran before asking", tools[:3] == ["write_todos", "run_daily_check", "task"], tools)
check("todo list reaches the screen", len(r["todos"]) == 3, r["todos"])
check("a new message waits until the card is answered", c.post("/api/send", json={"text": "다른 거"}).json()["status"] == "error")
r = c.post("/api/decide", json={"answers": [True]}).json()
check("승인 runs the paper step only", r["status"] == "done" and "실제 거래는 없어" in r["answer"], r)
rows = [json.loads(l) for l in open(os.environ["IDLE_CASH_TRACE"])]
check("decision log: approved", rows[-1]["event"] == "crypto_answer" and rows[-1]["inputs"]["choice"] == "approve", rows[-1])

# a fresh state and chat, then 거절 (same agent, its state emptied as --fresh would)
from idle_cash import agent as agent_mod
from idle_cash.state import DEFAULT
agent_mod.STATE.data = json.loads(json.dumps(DEFAULT))
c.post("/api/reset", json={})
r = c.post("/api/send", json={"text": "코인 지갑에 놀고 있는 돈 점검해줘", "today": "2026-12-12"}).json()
check("second chat stops at the card again", r["status"] == "approval", r)
r = c.post("/api/decide", json={"answers": [False]}).json()
check("거절 runs nothing", r["status"] == "done" and "아무것도 옮기지 않았어" in r["answer"], r)
check("거절 calls record_decline", [s["tool"] for s in r["steps"]] == ["record_decline"], r["steps"])
rows = [json.loads(l) for l in open(os.environ["IDLE_CASH_TRACE"])]
check("decision log: declined, no paper step after it", rows[-1]["inputs"]["choice"] == "decline", rows[-1])
check("wrong number of answers is refused", c.post("/api/decide", json={"answers": [True]}).json()["status"] == "error")
check("practice runs are not saved as real-model runs", set(glob.glob(os.path.join(ROOT, "logs/real_run/*"))) == before)
# a real-model chat is saved like run_agent.py (checked here with the stand-in, written to a temp folder)
from idle_cash import web_session
web_session.HERE = tmp
agent_mod.STATE.data = json.loads(json.dumps(DEFAULT))
s2 = web_session.Session(web_app.build_agent(model=__import__("idle_cash.demo_model", fromlist=["x"]).DemoModel()),
                         save_logs=True, model_name="test", today="2026-12-12")
s2.send("(오늘 날짜: 2026-12-12) 점검해줘")
r = s2.decide([True])
log = json.load(open(os.path.join(tmp, r["log"])))
check("saved log has run_agent.py's keys", {"kind", "approvals", "turns", "final_answer", "messages", "langgraph_thread"} <= set(log)
      and log["approvals"][0]["human"] == "approve" and log["via"] == "web_app.py", log.keys())
src = open(os.path.join(ROOT, "web_app.py")).read()
check("server listens on this computer only", 'host="127.0.0.1"' in src and "0.0.0.0" not in src)
html = open(os.path.join(ROOT, "web", "index.html")).read()
check("page writes agent text as text, not HTML", "innerHTML" not in html)
print("WEB APP CHECK PASS" if not fails else f"WEB APP CHECK FAIL {fails}")
sys.exit(1 if fails else 0)
