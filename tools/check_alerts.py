"""Daily alert check for your own PC (no LLM needed).

    python tools/check_alerts.py                 # check the saved plan in memory/state.json (MCP server's state)
    python tools/check_alerts.py --fetch         # first re-download data/history with tools/fetch_history.py --write
    python tools/check_alerts.py --state memory/agent_state.json   # the Deep Agent's state instead

Prints the alert only when a warning or an entry turns on in a new episode; prints nothing otherwise.
To run it every weekday morning, add a cron line (macOS/Linux), e.g.
    30 8 * * 1-5 cd /path/to/idle-cash-agent && python tools/check_alerts.py --fetch >> memory/alerts.log
It only alerts. Buying or selling is your decision."""
import datetime as dt, os, subprocess, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from idle_cash.state import State
from idle_cash.signals import load_catalog
from idle_cash.alerts import check_alerts
from idle_cash.messages import render_alert


def main():
    args = sys.argv[1:]
    path = args[args.index("--state") + 1] if "--state" in args else os.getenv("IDLE_CASH_STATE", os.path.join(HERE, "memory/state.json"))
    if "--fetch" in args:
        subprocess.run([sys.executable, os.path.join(HERE, "tools/fetch_history.py"), "--write"], check=True)
    state = State(path)
    res = check_alerts(state, load_catalog(), dt.date.today().isoformat())
    state.save()
    msg = render_alert(res)
    if msg:
        print(f"[{dt.datetime.now():%Y-%m-%d %H:%M}]\n{msg}\n")


if __name__ == "__main__":
    main()
