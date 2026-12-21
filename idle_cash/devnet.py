"""Solana devnet execution: after a human approves, really send test tokens on devnet.

Why devnet: the agent should show the whole loop (propose -> human approves -> money moves),
but it must never hold a key that controls real money. So:
  - it only talks to Solana devnet, and checks the network's genesis hash before every send;
    mainnet or testnet is refused even if the RPC address is changed;
  - it only loads a wallet file that tools/devnet_setup.py made (marked "devnet-only"), never a
    key the user pastes in, so a real wallet key cannot be used by accident;
  - the token is "tUSDC", a test token this project mints on devnet (6 decimals like USDC).
    It has no value. The receiving address stands in for the pool; no real protocol is touched.
Nothing here runs unless IDLE_CASH_EXECUTION=devnet is set and the human approved the move.

RPC is plain JSON over HTTPS (no extra SDK); transactions are built and signed with `solders`.
"""
from __future__ import annotations
import base64, json, os, struct, time, urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEVNET_RPC = "https://api.devnet.solana.com"
DEVNET_GENESIS = "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG"  # Solana devnet genesis hash
MARK = "devnet-only, made by tools/devnet_setup.py"
DECIMALS = 6
MAX_SEND = 100_000  # tUSDC per transfer; a sanity cap, the token has no value
TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
ATA_PROGRAM = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"
SYSTEM_PROGRAM = "11111111111111111111111111111111"


class DevnetError(RuntimeError):
    pass


def enabled() -> bool:
    return os.environ.get("IDLE_CASH_EXECUTION", "paper").strip().lower() == "devnet"


def wallet_dir() -> str:
    return os.environ.get("IDLE_CASH_DEVNET_DIR") or os.path.join(HERE, "memory/devnet")


def explorer(sig: str) -> str:
    return f"https://explorer.solana.com/tx/{sig}?cluster=devnet"


# ---------- RPC ----------
def http_rpc(url: str | None = None):
    url = url or os.environ.get("IDLE_CASH_DEVNET_RPC") or DEVNET_RPC

    def call(method: str, params: list | None = None):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}).encode()
        req = urllib.request.Request(url, body, {"content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30, context=_ssl_context()) as r:
                out = json.load(r)
        except (OSError, ValueError) as e:  # HTTP 429 from the faucet, timeouts, bad JSON
            raise DevnetError(f"{method}: {e}") from e
        if "error" in out:
            raise DevnetError(f"{method}: {out['error'].get('message', out['error'])}")
        return out["result"]
    return call


def _ssl_context():
    """Use certifi's CA list: python.org builds on macOS ship without system certificates."""
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def check_devnet(rpc) -> None:
    g = rpc("getGenesisHash")
    if g != DEVNET_GENESIS:
        raise DevnetError(f"not Solana devnet (genesis {g}); refusing to send")


# ---------- wallet files ----------
def load_config() -> dict:
    path = os.path.join(wallet_dir(), "config.json")
    if not os.path.exists(path):
        raise DevnetError("no devnet wallet yet: run python tools/devnet_setup.py first")
    cfg = json.load(open(path))
    if cfg.get("mark") != MARK or cfg.get("network") != "devnet":
        raise DevnetError("wallet file was not made by tools/devnet_setup.py; refusing to use it")
    return cfg


def load_keypair(cfg: dict):
    from solders.keypair import Keypair
    return Keypair.from_bytes(bytes(cfg["secret"]))


# ---------- instructions (SPL Token, built by hand so only solders is needed) ----------
def _pk(s):
    from solders.pubkey import Pubkey
    return s if not isinstance(s, str) else Pubkey.from_string(s)


def ata(owner, mint):
    from solders.pubkey import Pubkey
    addr, _ = Pubkey.find_program_address([bytes(_pk(owner)), bytes(_pk(TOKEN_PROGRAM)), bytes(_pk(mint))], _pk(ATA_PROGRAM))
    return addr


def ix_create_ata(payer, owner, mint):
    from solders.instruction import Instruction, AccountMeta as M
    return Instruction(_pk(ATA_PROGRAM), bytes([1]), [  # 1 = CreateIdempotent
        M(_pk(payer), True, True), M(ata(owner, mint), False, True), M(_pk(owner), False, False),
        M(_pk(mint), False, False), M(_pk(SYSTEM_PROGRAM), False, False), M(_pk(TOKEN_PROGRAM), False, False)])


def ix_init_mint(mint, authority):
    from solders.instruction import Instruction, AccountMeta as M
    data = bytes([20, DECIMALS]) + bytes(_pk(authority)) + bytes([0])  # InitializeMint2, no freeze authority
    return Instruction(_pk(TOKEN_PROGRAM), data, [M(_pk(mint), False, True)])


def ix_mint_to(mint, dest_ata, authority, units: int):
    from solders.instruction import Instruction, AccountMeta as M
    return Instruction(_pk(TOKEN_PROGRAM), bytes([7]) + struct.pack("<Q", units),
                       [M(_pk(mint), False, True), M(_pk(dest_ata), False, True), M(_pk(authority), True, False)])


def ix_transfer_checked(src_ata, mint, dst_ata, owner, units: int):
    from solders.instruction import Instruction, AccountMeta as M
    return Instruction(_pk(TOKEN_PROGRAM), bytes([12]) + struct.pack("<QB", units, DECIMALS),
                       [M(_pk(src_ata), False, True), M(_pk(mint), False, False),
                        M(_pk(dst_ata), False, True), M(_pk(owner), True, False)])


def to_units(amount: float) -> int:
    if not (0 < amount <= MAX_SEND):
        raise DevnetError(f"amount {amount} outside 0..{MAX_SEND}")
    return int(round(amount * 10 ** DECIMALS))


# ---------- send ----------
def send(rpc, ixs: list, signers: list) -> str:
    from solders.hash import Hash
    from solders.message import Message
    from solders.transaction import Transaction
    bh = Hash.from_string(rpc("getLatestBlockhash", [{"commitment": "confirmed"}])["value"]["blockhash"])
    msg = Message.new_with_blockhash(ixs, signers[0].pubkey(), bh)
    tx = Transaction(signers, msg, bh)
    return rpc("sendTransaction", [base64.b64encode(bytes(tx)).decode(), {"encoding": "base64", "preflightCommitment": "confirmed"}])


def wait_confirmed(rpc, sig: str, timeout: float = 40, sleep=time.sleep) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        st = rpc("getSignatureStatuses", [[sig]])["value"][0]
        if st and st.get("err"):
            raise DevnetError(f"transaction failed: {st['err']}")
        if st and st.get("confirmationStatus") in ("confirmed", "finalized"):
            return True
        sleep(1.5)
    return False


def transfer(amount: float, rpc=None, sleep=time.sleep) -> dict:
    """Send `amount` tUSDC from the devnet wallet to the stand-in pool address. Call only after approval."""
    rpc = rpc or http_rpc()
    cfg = load_config()
    if not cfg.get("mint_ready"):
        raise DevnetError("devnet setup not finished (no tUSDC yet): run python tools/devnet_setup.py again")
    check_devnet(rpc)
    units = to_units(amount)
    kp = load_keypair(cfg)
    if str(kp.pubkey()) != cfg["wallet"]:
        raise DevnetError("wallet file does not match its address")
    mint, vault = cfg["mint"], cfg["vault"]
    ixs = [ix_create_ata(kp.pubkey(), vault, mint),
           ix_transfer_checked(ata(kp.pubkey(), mint), mint, ata(vault, mint), kp.pubkey(), units)]
    sig = send(rpc, ixs, [kp])
    ok = wait_confirmed(rpc, sig, sleep=sleep)
    return {"network": "devnet", "token": "tUSDC (test token, no value)", "amount": units / 10 ** DECIMALS,
            "from": cfg["wallet"], "to": vault, "signature": sig, "confirmed": ok, "explorer": explorer(sig)}
