"""Read-only wallet reader for the demo with a real wallet (for example Phantom).

It takes PUBLIC addresses only and calls public RPC read methods. It never asks for, stores or uses a
private key or seed phrase, and it cannot sign or send anything. Moving money is always done by the
user, who signs in their own wallet app.

.env (all optional):
  SOLANA_ADDRESS=<public Solana address shown in Phantom>
  EVM_ADDRESS=<public 0x address shown in Phantom for Ethereum>
  SOLANA_RPC_URL=https://api.mainnet-beta.solana.com   (default)
  EVM_RPC_URL=https://ethereum-rpc.publicnode.com       (default)
If neither address is set, the sample wallet in data/wallet.json is used.
"""
from __future__ import annotations
import json, os, re, urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SPL_TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
SOLANA_MINTS = {"EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "USDC"}  # Circle's USDC on Solana
EVM_TOKENS = {  # Ethereum mainnet, 6 decimals each
    "USDC": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
    "USDT": "0xdAC17F958D2ee523a2206206994597C13D831ec7",
}
_B58 = re.compile(r"^[1-9A-HJ-NP-Za-km-z]+$")


def check_solana_address(a: str) -> str:
    a = a.strip()
    if not _B58.match(a) or not 32 <= len(a) <= 44:
        raise ValueError("Not a public Solana address. Use the address Phantom shows under Receive, "
                         "never a private key or recovery phrase.")
    return a


def check_evm_address(a: str) -> str:
    a = a.strip()
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", a):
        raise ValueError("Not a public 0x address (42 characters). Never paste a private key.")
    return a


def _rpc(url: str, method: str, params: list):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        out = json.load(r)
    if "error" in out:
        raise RuntimeError(f"{method}: {out['error']}")
    return out["result"]


def _day(ts: int | None) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).date().isoformat() if ts else None


def read_solana(address: str, url: str | None = None, rpc=_rpc) -> list[dict]:
    url = url or os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
    address = check_solana_address(address)
    sigs = rpc(url, "getSignaturesForAddress", [address, {"limit": 1}])
    last = _day(sigs[0].get("blockTime")) if sigs else None  # last activity = idle since
    out = []
    lamports = rpc(url, "getBalance", [address])["value"]
    if lamports:
        out.append({"asset": "SOL", "chain": "solana", "amount": lamports / 1e9, "idle_since": last, "location": "wallet"})
    accts = rpc(url, "getTokenAccountsByOwner",
                [address, {"programId": SPL_TOKEN_PROGRAM}, {"encoding": "jsonParsed"}])["value"]
    for a in accts:
        info = a["account"]["data"]["parsed"]["info"]
        amt = float(info["tokenAmount"]["uiAmountString"])
        if amt and info["mint"] in SOLANA_MINTS:
            out.append({"asset": SOLANA_MINTS[info["mint"]], "chain": "solana", "amount": amt,
                        "idle_since": last, "location": "wallet"})
    return out


def read_evm(address: str, url: str | None = None, rpc=_rpc) -> list[dict]:
    url = url or os.getenv("EVM_RPC_URL", "https://ethereum-rpc.publicnode.com")
    address = check_evm_address(address)
    out = []
    wei = int(rpc(url, "eth_getBalance", [address, "latest"]), 16)
    if wei:
        out.append({"asset": "ETH", "chain": "ethereum", "amount": wei / 1e18, "idle_since": None, "location": "wallet"})
    for sym, token in EVM_TOKENS.items():
        data = "0x70a08231" + address[2:].lower().rjust(64, "0")  # balanceOf(address)
        raw = int(rpc(url, "eth_call", [{"to": token, "data": data}, "latest"]), 16)
        if raw:
            # Plain RPC can't tell when the balance last moved, so idle_since is unknown (the agent then won't
            # call it idle on its own; the user can say how long it has sat).
            out.append({"asset": sym, "chain": "ethereum", "amount": raw / 1e6, "idle_since": None, "location": "wallet"})
    return out


def load_wallet() -> dict:
    sol, evm = os.getenv("SOLANA_ADDRESS"), os.getenv("EVM_ADDRESS")
    if not sol and not evm:
        return json.load(open(os.path.join(HERE, "data/wallet.json")))
    bal = []
    if sol:
        bal += read_solana(sol)
    if evm:
        bal += read_evm(evm)
    return {"note": "Read-only balances from public addresses. Nothing can be signed or sent from here.",
            "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "balances": bal, "positions": []}
