"""A local web screen for the Deep Agent: chat on the left, what the agent did on the right, and approve/reject
buttons when it stops for approval. It opens only on this computer (127.0.0.1), so no one else can reach it.

  python web_app.py                  # real model; keys come from your local .env (never paste keys into chat)
  python web_app.py --demo           # practice mode: no key, a fixed stand-in model, nothing saved as a real run
  python web_app.py --fresh          # start from an empty state file (earlier proposals not waiting)
Then open http://127.0.0.1:8765 in your browser. Stop with Ctrl+C.

Real-model chats are saved to logs/real_run/<time>-web.json (same shape as run_agent.py) and traced in LangSmith
when LANGSMITH_TRACING=true. Nothing here moves money: every action is paper mode and waits for your button."""
import argparse, os, threading
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--demo", action="store_true", help="practice mode with a stand-in model (no key)")
ap.add_argument("--fresh", action="store_true", help="start from an empty state file")
ap.add_argument("--port", type=int, default=8765)
ap.add_argument("--today", default="2026-12-12", help="date shown in the box at the start (the data snapshot's day)")
a = ap.parse_args()

from dotenv import load_dotenv
load_dotenv()
if a.demo:  # practice runs keep their own state, so they never touch the real-model state file
    os.environ.setdefault("IDLE_CASH_AGENT_STATE", os.path.join(HERE, "memory/agent_state_demo.json"))
    os.environ.setdefault("IDLE_CASH_TRACE", os.path.join(HERE, "memory/decisions_demo.jsonl"))
state_path = os.environ.get("IDLE_CASH_AGENT_STATE", os.path.join(HERE, "memory/agent_state.json"))
if (a.fresh or a.demo) and os.path.exists(state_path):
    os.remove(state_path)  # before the agent module loads the state

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route
from idle_cash.agent import build_agent
from idle_cash.web_session import Session

if a.demo:
    from idle_cash.demo_model import DemoModel
    agent, model_name = build_agent(model=DemoModel()), "demo (stand-in, not an LLM)"
else:
    agent, model_name = build_agent(), os.environ.get("IDLE_CASH_MODEL", "default")
session = Session(agent, save_logs=not a.demo, model_name=model_name, today=a.today)
lock = threading.Lock()  # one person, one chat: requests run one at a time


def _run(fn, *args):
    with lock:
        try:
            return fn(*args)
        except Exception as e:  # show the problem on the screen instead of a blank page
            return {"status": "error", "error": f"{type(e).__name__}: {str(e)[:300]}"}


async def page(request):
    return FileResponse(os.path.join(HERE, "web", "index.html"))


async def info(request):
    return JSONResponse({"demo": a.demo, "today": a.today, "tracing": os.environ.get("LANGSMITH_TRACING") == "true",
                         "project": os.environ.get("LANGSMITH_PROJECT")})


async def send(request):
    body = await request.json()
    text = str(body.get("text", "")).strip()[:2000]
    if not text:
        return JSONResponse({"status": "error", "error": "할 말을 적어 줘."})
    day = str(body.get("today", "")).strip()
    try:
        date.fromisoformat(day)
        session.today = day
        text = f"(오늘 날짜: {day}) {text}"
    except ValueError:
        pass
    return JSONResponse(await run_in_threadpool(_run, session.send, text))


async def decide(request):
    body = await request.json()
    answers = [bool(x) for x in body.get("answers", [])]
    return JSONResponse(await run_in_threadpool(_run, session.decide, answers))


async def reset(request):
    with lock:
        session.new_thread()
    return JSONResponse({"status": "ok"})


app = Starlette(routes=[Route("/", page), Route("/api/info", info), Route("/api/send", send, methods=["POST"]),
                        Route("/api/decide", decide, methods=["POST"]), Route("/api/reset", reset, methods=["POST"])])

if __name__ == "__main__":
    import uvicorn
    print(f"열기: http://127.0.0.1:{a.port}   ({'연습 모드: 대본 모델' if a.demo else '실제 모델'})")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")
