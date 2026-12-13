"""Talks to mcp_server.py over stdio like Claude or ChatGPT would, and runs S1 -> approve -> S2."""
import asyncio, json, os, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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
        async with ClientSession(r, w) as s:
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
            print("SMOKE PASS" if got == want else f"SMOKE FAIL {got}")
            if got != want:
                raise SystemExit(1)

asyncio.run(main())
