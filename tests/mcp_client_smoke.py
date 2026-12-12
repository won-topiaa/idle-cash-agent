"""Talks to mcp_server.py over stdio like Claude or ChatGPT would, and runs S1 -> approve -> S2."""
import asyncio, json, os, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


async def main():
    params = StdioServerParameters(command=sys.executable, args=[os.path.join(HERE, "mcp_server.py")], cwd=HERE)
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            print("tools:", [t.name for t in (await s.list_tools()).tools])
            for name, args in [("check_idle_cash", {"today": "2026-12-10", "snapshot": "day1"}),
                               ("answer_proposal", {"choice": "approve", "today": "2026-12-10"}),
                               ("check_idle_cash", {"today": "2026-12-11", "snapshot": "day2"}),
                               ("get_status", {})]:
                res = await s.call_tool(name, args)
                data = res.structured_content or json.loads(res.content[0].text)
                print(f"{name}: decision={data.get('decision')} message={data.get('message')}"
                      if name != "get_status" else f"{name}: position={data['position']}")

asyncio.run(main())
