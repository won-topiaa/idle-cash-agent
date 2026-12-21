"""Make a devnet-only test wallet and 10,000 tUSDC for the devnet execution demo.

  python tools/devnet_setup.py          # make (or finish making) the wallet, then show balances

What it does, all on Solana devnet (no real money):
  1. makes a NEW wallet key, saved only on this computer in memory/devnet/config.json (gitignored),
     marked devnet-only. It never asks for, or accepts, your real wallet key.
  2. asks the devnet faucet for 1 SOL for fees (if the faucet is busy, it prints the address and
     https://faucet.solana.com so you can get devnet SOL there, then run this again).
  3. creates a test token tUSDC (6 decimals), mints 10,000 tUSDC to the wallet, and picks a
     stand-in "pool" address to receive transfers.
Then:  IDLE_CASH_EXECUTION=devnet python run_agent.py 2026-12-12 --fresh
"""
from __future__ import annotations
import json, os, sys, time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from idle_cash import devnet as D  # noqa: E402

START_TUSDC = 10_000


def save(cfg: dict) -> None:
    os.makedirs(D.wallet_dir(), exist_ok=True)
    path = os.path.join(D.wallet_dir(), "config.json")
    with open(path, "w") as f:
        json.dump(cfg, f, indent=1)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def sol_balance(rpc, addr: str) -> float:
    return rpc("getBalance", [addr, {"commitment": "confirmed"}])["value"] / 1e9


def main(rpc=None, sleep=time.sleep) -> dict:
    from solders.keypair import Keypair
    rpc = rpc or D.http_rpc()
    D.check_devnet(rpc)
    path = os.path.join(D.wallet_dir(), "config.json")
    if os.path.exists(path):
        cfg = D.load_config()
    else:
        kp, vault, mint = Keypair(), Keypair(), Keypair()
        cfg = {"mark": D.MARK, "network": "devnet", "wallet": str(kp.pubkey()), "secret": list(bytes(kp)),
               "vault": str(vault.pubkey()), "mint": str(mint.pubkey()), "mint_secret": list(bytes(mint)),
               "mint_ready": False}
        save(cfg)
        print("새 테스트넷 전용 지갑을 만들었어:", cfg["wallet"])
    kp = D.load_keypair(cfg)

    if sol_balance(rpc, cfg["wallet"]) < 0.05:
        try:
            sig = rpc("requestAirdrop", [cfg["wallet"], 1_000_000_000])
            D.wait_confirmed(rpc, sig, sleep=sleep)
        except D.DevnetError as e:
            print(f"테스트넷 SOL 받기 실패({e}).")
        if sol_balance(rpc, cfg["wallet"]) < 0.05:
            print("https://faucet.solana.com 에서 Devnet을 고르고 아래 주소로 SOL을 받은 뒤 이 명령을 다시 실행해 줘.")
            print(cfg["wallet"])
            return {"ok": False, "need_sol": cfg["wallet"]}

    if not cfg.get("mint_ready"):
        acct = rpc("getAccountInfo", [cfg["mint"], {"encoding": "base64", "commitment": "confirmed"}])["value"]
        if acct and acct.get("owner") == D.TOKEN_PROGRAM:  # an earlier run's mint transaction landed late
            cfg["mint_ready"] = True
            cfg.pop("mint_secret", None)
            save(cfg)
    if not cfg.get("mint_ready"):
        from solders.system_program import create_account, CreateAccountParams
        mint_kp = Keypair.from_bytes(bytes(cfg["mint_secret"]))
        rent = rpc("getMinimumBalanceForRentExemption", [82])
        ixs = [create_account(CreateAccountParams(from_pubkey=kp.pubkey(), to_pubkey=mint_kp.pubkey(), lamports=rent,
                                                  space=82, owner=D._pk(D.TOKEN_PROGRAM))),
               D.ix_init_mint(mint_kp.pubkey(), kp.pubkey()),
               D.ix_create_ata(kp.pubkey(), kp.pubkey(), mint_kp.pubkey()),
               D.ix_mint_to(mint_kp.pubkey(), D.ata(kp.pubkey(), mint_kp.pubkey()), kp.pubkey(), START_TUSDC * 10 ** D.DECIMALS)]
        sig = D.send(rpc, ixs, [kp, mint_kp])
        if not D.wait_confirmed(rpc, sig, sleep=sleep):
            print("토큰 만들기 확인이 늦어지고 있어. 잠시 뒤 다시 실행해 줘:", D.explorer(sig))
            return {"ok": False, "pending": sig}
        cfg["mint_ready"] = True
        cfg.pop("mint_secret", None)
        save(cfg)
        print("테스트 토큰 tUSDC를 만들고 10,000개를 받았어:", D.explorer(sig))

    bal = rpc("getTokenAccountBalance", [str(D.ata(cfg["wallet"], cfg["mint"])), {"commitment": "confirmed"}])["value"]
    print(f"준비 끝. 지갑 {cfg['wallet']}: SOL {sol_balance(rpc, cfg['wallet']):.3f}, tUSDC {bal['uiAmountString']}")
    print(f"승인하면 tUSDC가 테스트용 받는 주소 {cfg['vault']} 로 갑니다.")
    return {"ok": True, "wallet": cfg["wallet"], "vault": cfg["vault"], "mint": cfg["mint"], "tusdc": bal["uiAmountString"]}


if __name__ == "__main__":
    main()
