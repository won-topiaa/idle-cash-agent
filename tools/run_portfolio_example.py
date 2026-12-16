"""Writes docs/portfolio_example.md: build_portfolio on the real monthly prices in data/prices, for three ways a
user might ask. python tools/run_portfolio_example.py (no network, no API key). Nothing is saved or bought."""
import json, os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from idle_cash.state import State, DEFAULT
from idle_cash.portfolio import build, render_portfolio, META

prof = json.load(open(os.path.join(HERE, "profile.json")))
snap = json.load(open(os.path.join(HERE, "data/stocks/day1.json")))
TODAY = "2026-12-16"
CASES = [
    ("\"나만의 ETF 만들어 줘\" (기준 없음)", [{"include": []}]),
    ("\"알아서 해\"", [{"use_defaults": True}]),
    ("\"최대 하락 -25% 안쪽, 위험 대비 수익 최대\" → \"엔비디아 10%로, 코카콜라 빼\"",
     [{"max_drawdown_pct": -25, "objective": "sharpe"}, {"base": "last", "fixed": {"NVDAx": 10}, "exclude": ["KOx"]}]),
    ("\"기술주로만, 수익 최대, 최대 하락 -35%까지\"",
     [{"sectors": ["Technology"], "objective": "return", "max_drawdown_pct": -35}]),
]
meta = json.load(open(META))
out = ["# 나만의 ETF 실행 예시 (실제 가격)", "",
       f"가격: {meta['source']}, 배당 포함 {meta['dividends_included']}, 받은 시각 {meta['fetched_at']}, "
       f"{meta['first']}~{meta['last']} 월말 종가, 실패 종목 {len(meta['failed'])}개. "
       "`python tools/run_portfolio_example.py`로 다시 만든다. 계산 결과일 뿐 투자 권유가 아니다.", ""]
for title, reqs in CASES:
    st = State(os.path.join(HERE, "memory/_pf_example.json")); st.data = json.loads(json.dumps(DEFAULT))
    out += [f"## {title}", ""]
    for req in reqs:
        r = build(st, req, prof, snap, TODAY)
        out += [f"요청: `{json.dumps(req, ensure_ascii=False)}`", "", "```", render_portfolio(r), "```", ""]
p = os.path.join(HERE, "memory/_pf_example.json")
if os.path.exists(p):
    os.remove(p)
open(os.path.join(HERE, "docs/portfolio_example.md"), "w").write("\n".join(out))
print("wrote docs/portfolio_example.md")
