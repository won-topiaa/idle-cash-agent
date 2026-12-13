"""Security checks: verified links only, a changed address list hides every link, HTTP mode is locked."""
import asyncio, json, logging, os, shutil, sys, tempfile
logging.disable(logging.INFO)
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from idle_cash import safety
from idle_cash.safety import filter_links, official_site, load_sites, REMOVED

fails = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


# 1. Every protocol the engine can propose maps to a checked address.
import glob
projects = set()
for f in glob.glob(os.path.join(HERE, "data/pools/*.json")):
    pools = json.load(open(f))
    projects |= {p["project"] for p in (pools["pools"] if isinstance(pools, dict) else pools)}
projects = sorted(projects)
coins = json.load(open(os.path.join(HERE, "data/coins/day1.json")))["options"]
opts = [o["id"] if isinstance(o, dict) else o for o in (coins if isinstance(coins, list) else coins.values())]
missing = [n for n in projects + opts if not official_site(n)]
check(f"official site for every pool and coin option ({len(projects)} pools, {len(opts)} options)", not missing)
check("xStocks tokens -> xstocks.fi", official_site("NVDAx")["url"] == "https://xstocks.fi")

# 2. Look-alike links seen in search results are removed; checked ones stay.
bad = ["https://sites.google.com/cryptowalletuk.com/kamino", "https://kamiinofinance.github.io/",
       "https://uniswap-v4-app.github.io/", "https://aave.com.evil.io/", "https://aave.com@evil.io/", "www.evil.com"]
out = filter_links("링크: " + " ".join(bad))
check("look-alike and trick links removed", all(b not in out for b in bad) and out.count(REMOVED) == len(bad))
good = "https://app.aave.com/reserve, https://www.orca.so. 근거 https://aavescan.com/x"
check("checked links kept", filter_links(good) == good)

# 3. If the address list changes without the pin, links are withheld with a warning.
tmp = tempfile.mkdtemp()
try:
    p = os.path.join(tmp, "official_sites.json")
    d = json.load(open(safety.SITES_PATH))
    d["official"]["kamino"]["url"] = "https://kamiinofinance.github.io"
    d["official"]["kamino"]["domains"] = ["kamiinofinance.github.io"]
    json.dump(d, open(p, "w"))
    s = load_sites(p)
    check("changed list is not trusted", not s["ok"])
    check("changed list -> no site, warning", "warning" in official_site("kamino_sol_lend", sites=s))
    t = filter_links("https://kamiinofinance.github.io https://aave.com", sites=s)
    check("changed list -> every link hidden + warning", "http" not in t and safety.WARN in t)
finally:
    shutil.rmtree(tmp)

# 4. HTTP mode: local only by default; --public needs a token and rejects requests without it.
from idle_cash.http_guard import build_app, BearerAuth
import mcp_server  # noqa: E402  (loads the server object only)


async def asgi(app, headers):
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(m):
        sent.append(m)
    scope = {"type": "http", "method": "POST", "path": "/mcp", "headers": headers, "query_string": b"",
             "http_version": "1.1", "scheme": "http", "server": ("127.0.0.1", 8000), "client": ("1.2.3.4", 5)}
    await app(scope, receive, send)
    return next(m["status"] for m in sent if m["type"] == "http.response.start")

local = build_app(mcp_server.server, public=False)
check("default HTTP app is not token-wrapped and binds this computer", not isinstance(local, BearerAuth))
from starlette.testclient import TestClient
hdr = {"content-type": "application/json", "accept": "application/json, text/event-stream"}
body = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}
with TestClient(local, base_url="http://evil.example.com") as c:
    check("default HTTP app refuses another site's Host header (DNS rebinding)",
          c.post("/mcp", json=body, headers=hdr).status_code == 421)
with TestClient(build_app(mcp_server.server, public=False), base_url="http://127.0.0.1:8000") as c:
    check("default HTTP app answers this computer", c.post("/mcp", json=body, headers=hdr).status_code == 200)
try:
    build_app(mcp_server.server, public=True, token=None)
    check("--public without a token refuses to start", False)
except SystemExit:
    check("--public without a token refuses to start", True)
tok = "t" * 40
pub = build_app(mcp_server.server, public=True, token=tok)
check("--public: no token -> 401", asyncio.run(asgi(pub, [])) == 401)
check("--public: wrong token -> 401", asyncio.run(asgi(pub, [(b"authorization", b"Bearer " + b"x" * 40)])) == 401)


async def _ok(send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b""})
st = asyncio.run(asgi(BearerAuth(lambda sc, r, s: _ok(s), tok), [(b"authorization", f"Bearer {tok}".encode())]))
check("--public: right token passes through", st == 200)

# 5. Versions are pinned.
req = [l.strip() for l in open(os.path.join(HERE, "requirements.txt")) if l.strip() and not l.startswith("#")]
check("every requirement pinned with ==", all("==" in l for l in req))

print("SECURITY PASS" if not fails else f"SECURITY FAIL {fails}")
sys.exit(1 if fails else 0)
