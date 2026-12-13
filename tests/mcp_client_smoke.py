"""Talks to mcp_server.py over stdio like Claude or ChatGPT would, and runs S1 -> approve -> S2.
The client answers the server's confirmation form (elicitation) the way a person who said yes would; the shown
text is checked, so the form describes the saved proposal. Then two refusals are checked: a client with no
form cannot approve, and a person who declines in the form leaves the proposal unexecuted."""
import asyncio, json, os, sys
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


SHOWN = []


async def say_yes(context, params):
    SHOWN.append(params.message)
    return types.ElicitResult(action="accept", content={"approve": True})


async def say_no(context, params):
    SHOWN.append(params.message)
    return types.ElicitResult(action="decline")


async def refusals(params) -> bool:
    """A client with no form cannot approve; a 'no' in the form keeps the proposal pending."""
    ok = True
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:  # no elicitation_callback: this client cannot show a form
            await s.initialize()
            await s.call_tool("check_idle_cash", {"today": "2026-12-10", "snapshot": "day1"})
            res = await s.call_tool("answer_proposal", {"choice": "approve", "today": "2026-12-10"})
            d = res.structured_content or json.loads(res.content[0].text)
            st = await s.call_tool("get_status", {})
            st = st.structured_content or json.loads(st.content[0].text)
            print(f"no-form client approve: decision={d.get('decision')} position={st.get('position')}")
            ok &= d.get("decision") == "needs_human" and not st.get("position")
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w, elicitation_callback=say_no) as s:
            await s.initialize()
            res = await s.call_tool("answer_proposal", {"choice": "approve", "today": "2026-12-10"})
            d = res.structured_content or json.loads(res.content[0].text)
            print(f"form answered no: decision={d.get('decision')}")
            ok &= d.get("decision") == "not_approved"
            res = await s.call_tool("answer_proposal", {"choice": "decline", "today": "2026-12-10"})
            d = res.structured_content or json.loads(res.content[0].text)
            print(f"decline without a form: decision={d.get('decision')}")
            ok &= d.get("decision") not in ("needs_human", "not_approved")
    return ok


async def main():
    state = os.path.join(HERE, "memory/smoke_state.json")  # fresh state every run, so the test is repeatable
    for f in (state, os.path.join(HERE, "memory/smoke_trace.jsonl")):
        if os.path.exists(f):
            os.remove(f)
    env = {**os.environ, "IDLE_CASH_STATE": state, "IDLE_CASH_TRACE": os.path.join(HERE, "memory/smoke_trace.jsonl")}
    params = StdioServerParameters(command=sys.executable, args=[os.path.join(HERE, "mcp_server.py")], cwd=HERE, env=env)
    want = ["propose", "paper_executed", "silent", None, "propose", "paper_executed", "propose", "hold", None,
            "propose", None, "paper_executed", "technical", "draft", "saved", "done", "warn", "silent"]
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w, elicitation_callback=say_yes) as s:
            await s.initialize()
            print("tools:", [t.name for t in (await s.list_tools()).tools])
            got = []
            for name, args in [("check_idle_cash", {"today": "2026-12-10", "snapshot": "day1"}),
                               ("answer_proposal", {"choice": "approve", "today": "2026-12-10"}),
                               ("check_idle_cash", {"today": "2026-12-11", "snapshot": "day2"}),
                               ("get_status", {}),
                               ("check_idle_coins", {"today": "2026-12-12", "snapshot": "day1"}),
                               ("answer_coin_proposal", {"choice": "approve", "today": "2026-12-12"}),
                               ("check_idle_coins", {"today": "2026-12-12", "snapshot": "day1"}),
                               ("answer_coin_proposal", {"choice": "decline", "today": "2026-12-12"}),
                               ("compare_coin_options", {"coin": "SOL", "amount": 39.5, "today": "2026-12-12",
                                                         "option_id": "orca_sol_usdc_lp"}),
                               ("check_invest", {"today": "2026-12-13", "snapshot": "day1"}),
                               ("screen_stocks", {"style": "technical", "today": "2026-12-13", "ticker": "NVDAx"}),
                               ("answer_invest_proposal", {"choice": "approve", "today": "2026-12-13"}),
                               ("list_signals", {"style": "technical"}),
                               ("draft_signal_plan", {"request": {"preset": "recession"}, "today": "2026-12-13"}),
                               ("answer_signal_plan", {"choice": "approve", "today": "2026-12-13"}),
                               ("backtest_signal_plan", {"which": "saved", "today": "2026-12-13"}),
                               ("check_signal_alerts", {"as_of": "2008-01-31", "today": "2026-12-13"}),
                               ("check_signal_alerts", {"as_of": "2008-02-29", "today": "2026-12-13"})]:
                res = await s.call_tool(name, args)
                data = res.structured_content or json.loads(res.content[0].text)
                if name == "get_status":
                    print(f"{name}: position={data['position']}")
                elif name == "screen_stocks":
                    print(f"{name}: picks={[p['token'] for p in data['screen']['picks']]} "
                          f"NVDAx={data['evidence']['numbers']['rsi14']} ({data['evidence']['as_of']})")
                elif name == "list_signals":
                    print(f"{name}: {len(data['items'])} indicators, suggested={data['suggested_preset']}")
                    data = {"decision": data["suggested_preset"]}
                elif name == "backtest_signal_plan":
                    print(f"{name}: {data['period']} valid={data['mine']['valid']['strategy']} hold={data['mine']['valid']['buy_hold']}")
                elif name == "compare_coin_options":
                    print(f"{name}: why_not={data['why_not']['answer']}")
                else:
                    print(f"{name}: decision={data.get('decision')} message={data.get('message')}")
                got.append(data.get("decision"))
    forms_ok = len(SHOWN) == 4 and all("모의" in m or "신호" in m for m in SHOWN)
    print("confirmation forms shown:", len(SHOWN), "|", SHOWN[0] if SHOWN else "-")
    for f in (state, os.path.join(HERE, "memory/smoke_trace.jsonl")):
        if os.path.exists(f):
            os.remove(f)
    refused_ok = await refusals(params)
    good = got == want and forms_ok and refused_ok
    print("SMOKE PASS" if good else f"SMOKE FAIL {got} forms_ok={forms_ok} refused_ok={refused_ok}")
    if not good:
        raise SystemExit(1)

asyncio.run(main())
