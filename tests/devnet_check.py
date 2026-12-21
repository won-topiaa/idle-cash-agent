"""Checks the devnet execution (idle_cash/devnet.py, tools/devnet_setup.py) with no network and no API key.
A fake devnet answers the RPC calls; every transaction the code sends is decoded and its signatures verified.
1. safety: a network whose genesis hash is not devnet is refused; a wallet file not made by devnet_setup is refused;
   amounts outside 0..100,000 are refused
2. setup: makes a marked devnet wallet, creates tUSDC and mints 10,000 in one signed transaction
3. transfer: one signed TransferChecked of exactly the amount, from the wallet to the stand-in pool address
4. in the real graph with a scripted model: rejected -> nothing sent; approved -> the same amount is sent and the
   result carries the signature and explorer link; with devnet off, approval stays a paper record; a failed send
   leaves the paper record and says so"""
import os, sys, json, struct, tempfile, base64
tmp = tempfile.mkdtemp()
os.environ["IDLE_CASH_AGENT_STATE"] = os.path.join(tmp, "state.json")
os.environ["IDLE_CASH_TRACE"] = os.path.join(tmp, "decisions.jsonl")
os.environ["IDLE_CASH_DEVNET_DIR"] = os.path.join(tmp, "devnet")
os.environ["IDLE_CASH_SNAPSHOT"] = "day1"
os.environ.pop("IDLE_CASH_EXECUTION", None)
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))
from solders.transaction import Transaction
from solders.signature import Signature
from idle_cash import devnet as D
import devnet_setup

fails = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


class FakeDevnet:
    def __init__(self, genesis=D.DEVNET_GENESIS):
        self.genesis, self.sent, self.sol = genesis, [], 0

    def __call__(self, method, params=None):
        params = params or []
        if method == "getGenesisHash":
            return self.genesis
        if method == "getLatestBlockhash":
            return {"value": {"blockhash": "11111111111111111111111111111111", "lastValidBlockHeight": 1}}
        if method == "getBalance":
            return {"value": self.sol}
        if method == "requestAirdrop":
            self.sol = params[1]
            return str(Signature.default())
        if method == "getMinimumBalanceForRentExemption":
            return 1461600
        if method == "getSignatureStatuses":
            return {"value": [{"confirmationStatus": "confirmed", "err": None}]}
        if method == "getAccountInfo":
            return {"value": {"owner": D.TOKEN_PROGRAM} if self.sent else None}
        if method == "getTokenAccountBalance":
            return {"value": {"uiAmountString": "10000"}}
        if method == "sendTransaction":
            tx = Transaction.from_bytes(base64.b64decode(params[0]))
            tx.verify()  # raises if any signature is wrong
            self.sent.append(tx)
            return str(tx.signatures[0])
        raise AssertionError(method)


def ix_data(tx, i):
    return bytes(tx.message.instructions[i].data)


def keys(tx, i):
    m = tx.message
    return [str(m.account_keys[k]) for k in m.instructions[i].accounts]


def prog(tx, i):
    m = tx.message
    return str(m.account_keys[m.instructions[i].program_id_index])


# 1. safety
try:
    D.check_devnet(FakeDevnet(genesis="5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d"))
    check("mainnet genesis is refused", False)
except D.DevnetError:
    check("mainnet genesis is refused", True)
for bad in (0, -1, 100_001):
    try:
        D.to_units(bad)
        check(f"amount {bad} refused", False)
    except D.DevnetError:
        check(f"amount {bad} refused", True)
check("25.5 tUSDC is 25,500,000 base units", D.to_units(25.5) == 25_500_000)
try:
    D.load_config()
    check("no wallet yet is refused", False)
except D.DevnetError:
    check("no wallet yet is refused", True)

# 2. setup
net = FakeDevnet()
r = devnet_setup.main(rpc=net, sleep=lambda s: None)
cfg = json.load(open(os.path.join(os.environ["IDLE_CASH_DEVNET_DIR"], "config.json")))
check("setup: wallet file is marked devnet-only", cfg["mark"] == D.MARK and cfg["network"] == "devnet")
check("setup: the mint key is dropped once the token exists", cfg["mint_ready"] and "mint_secret" not in cfg)
tx = net.sent[0]
check("setup: one signed transaction, wallet and mint signed", len(net.sent) == 1 and len(tx.signatures) == 2)
check("setup: create mint account, init mint (6 decimals), wallet token account, mint 10,000 tUSDC",
      [prog(tx, i) for i in range(4)] == [D.SYSTEM_PROGRAM, D.TOKEN_PROGRAM, D.ATA_PROGRAM, D.TOKEN_PROGRAM]
      and ix_data(tx, 1)[:2] == bytes([20, 6])
      and ix_data(tx, 3) == bytes([7]) + struct.pack("<Q", 10_000 * 10 ** 6))
check("setup: a second run reuses the wallet and sends nothing new",
      devnet_setup.main(rpc=net, sleep=lambda s: None)["wallet"] == r["wallet"] and len(net.sent) == 1)
bad = dict(cfg, mark="pasted key")
json.dump(bad, open(os.path.join(tmp, "devnet", "config.json"), "w"))
try:
    D.load_config()
    check("a wallet file without the devnet mark is refused", False)
except D.DevnetError:
    check("a wallet file without the devnet mark is refused", True)
json.dump(cfg, open(os.path.join(tmp, "devnet", "config.json"), "w"))

half = dict(cfg, mint_ready=False)
json.dump(half, open(os.path.join(tmp, "devnet", "config.json"), "w"))
try:
    D.transfer(5, rpc=FakeDevnet(), sleep=lambda s: None)
    check("transfer before tUSDC exists is refused with a clear message", False)
except D.DevnetError as e:
    check("transfer before tUSDC exists is refused with a clear message", "setup not finished" in str(e))
check("setup run again finds the token that landed late and does not create it twice",
      devnet_setup.main(rpc=net, sleep=lambda s: None)["ok"] and len(net.sent) == 1)

# 3. transfer
net.sent.clear()
t = D.transfer(25.5, rpc=net, sleep=lambda s: None)
tx = net.sent[0]
check("transfer: one transaction, signed only by the devnet wallet",
      len(net.sent) == 1 and len(tx.signatures) == 1 and str(tx.message.account_keys[0]) == cfg["wallet"])
check("transfer: TransferChecked of exactly 25.5 tUSDC (6 decimals)",
      prog(tx, 1) == D.TOKEN_PROGRAM and ix_data(tx, 1) == bytes([12]) + struct.pack("<QB", 25_500_000, 6))
check("transfer: from the wallet's token account to the stand-in pool's token account",
      keys(tx, 1) == [str(D.ata(cfg["wallet"], cfg["mint"])), cfg["mint"], str(D.ata(cfg["vault"], cfg["mint"])), cfg["wallet"]])
check("transfer: result has the signature and a devnet explorer link",
      t["confirmed"] and t["explorer"] == f"https://explorer.solana.com/tx/{t['signature']}?cluster=devnet")
try:
    D.transfer(5, rpc=FakeDevnet(genesis="4uhcVJyU9pJkvQyS88uRDiswHXSCkY3zQawwpjk2NsNY"), sleep=lambda s: None)
    check("transfer on a non-devnet network is refused before signing", False)
except D.DevnetError:
    check("transfer on a non-devnet network is refused before signing", True)

# 4. the real graph, scripted model
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.types import Command
from idle_cash import agent as A
from idle_cash.runner import devnet_results

GOOD = "USDC 2,000개를 Jupiter Lend (Solana)에 넣으면 비용 빼고 연 3.22%, 한 달 약 $5.36야"


class Scripted(GenericFakeChatModel):
    def bind_tools(self, tools, **kw):
        return self


def call(name, args, i):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"d{i}", "type": "tool_call"}])


def flow(decision, thread):
    if os.path.exists(os.environ["IDLE_CASH_AGENT_STATE"]):
        os.remove(os.environ["IDLE_CASH_AGENT_STATE"])
    A.STATE.__init__(os.environ["IDLE_CASH_AGENT_STATE"])  # fresh state each run
    after = call("record_decline", {"today": "2026-12-10"}, 3) if decision == "reject" else AIMessage(content="끝")
    script = iter([call("run_daily_check", {"today": "2026-12-10"}, 1),
                   call("propose_move", {"summary": GOOD, "today": "2026-12-10"}, 2), after, AIMessage(content="끝")])
    agent = A.build_agent(model=Scripted(messages=script))
    cfg_ = {"configurable": {"thread_id": thread}}
    out = agent.invoke({"messages": [{"role": "user", "content": "놀고 있는 돈 점검해줘"}]}, cfg_)
    req = out["__interrupt__"][0].value["action_requests"][0]
    d = {"type": "approve"} if decision == "approve" else {"type": "reject", "message": "아니"}
    out = agent.invoke(Command(resume={"decisions": [d]}), cfg_)
    return req, out


A.devnet.http_rpc = lambda url=None: live  # the agent's devnet sends go to the fake network
os.environ["IDLE_CASH_EXECUTION"] = "devnet"
live = FakeDevnet()
req, out = flow("reject", "dn-reject")
check("approval text says an approved move sends test tUSDC on devnet", "테스트넷에서 실제로 보냅니다" in req["description"])
check("rejected: nothing is sent", live.sent == [] and devnet_results(out) == [])
req, out = flow("approve", "dn-approve")
sent = devnet_results(out)
check("approved: exactly one devnet transfer of the proposed 2,000 tUSDC",
      len(live.sent) == 1 and ix_data(live.sent[0], 1) == bytes([12]) + struct.pack("<QB", 2_000_000_000, 6))
check("approved: the tool result carries ok, signature and explorer link",
      len(sent) == 1 and sent[0]["ok"] and sent[0]["explorer"].endswith("?cluster=devnet"))
rows = [json.loads(l) for l in open(os.environ["IDLE_CASH_TRACE"])]
check("trace: devnet_transfer row with the signature as evidence",
      any(r["event"] == "devnet_transfer" and r["decision"] == "devnet_sent"
          and r["evidence"][0].get("signature") == sent[0]["signature"] for r in rows))
c = A.cancel_last_move.invoke({"today": "2026-12-11"})
check("cancel after a devnet send: the record is undone and the result says the test tokens stay sent",
      c["decision"] == "paper_cancelled" and "not sent back" in c.get("devnet_note", "") and len(live.sent) == 1)
check("cancel approval text says the devnet tokens are not returned",
      "돌려받지 않습니다" in A.gate_description({"name": "cancel_last_move", "args": {}}, {}, None))
live = FakeDevnet(genesis="5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d")
req, out = flow("approve", "dn-mainnet")
sent = devnet_results(out)
tm = [m for m in out["messages"] if m.type == "tool" and m.name == "propose_move"][-1]
check("wrong network: nothing sent, the move stays a paper record and says why",
      live.sent == [] and sent and not sent[0]["ok"] and "not Solana devnet" in sent[0]["error"]
      and json.loads(tm.content)["decision"] == "paper_executed")
os.environ.pop("IDLE_CASH_EXECUTION")
live = FakeDevnet()
req, out = flow("approve", "dn-off")
check("devnet off (default): approval stays a paper record, nothing sent",
      live.sent == [] and devnet_results(out) == [] and "테스트넷" not in req["description"])
print("DEVNET CHECK PASS" if not fails else f"DEVNET CHECK FAILED: {fails}")
sys.exit(1 if fails else 0)
