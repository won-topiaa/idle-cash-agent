"""Impermanent loss for a 50/50 coin-USDC pool (full range, constant product). Pure math, no data.

r = coin price at the end / at the start. f = fees earned over the period as a share of the start value.
  LP value      = V0 * (sqrt(r) + f)
  hold the coin = V0 * r            (what the user does today)
  hold 50/50    = V0 * (1 + r) / 2
LP beats holding the coin only while sqrt(r) + f >= r, i.e. up to r = s^2 with s = (1 + sqrt(1 + 4f)) / 2.
LP beats 50/50 while (sqrt(r) - 1)^2 <= 2f, i.e. sqrt(r) in [1 - sqrt(2f), 1 + sqrt(2f)].

Concentrated pools (Orca whirlpools, Uniswap v3) lose more than this when price moves, and the quoted
fee APR is for positions in range. So treat these numbers as the best case, not the expected case.
"""
from __future__ import annotations
from math import sqrt


def il_vs_hodl(r: float) -> float:
    """Classic impermanent loss vs holding 50/50, as a fraction (negative = loss). Fees not included."""
    return 2 * sqrt(r) / (1 + r) - 1


def fee_share(apy_pct: float, days: int) -> float:
    return apy_pct / 100 * days / 365


def break_even(apy_pct: float, days: int) -> dict:
    f = fee_share(apy_pct, days)
    s = (1 + sqrt(1 + 4 * f)) / 2
    d = sqrt(2 * f)
    return {
        "fee_share_pct": round(f * 100, 3),
        "vs_coin_up_pct": round((s * s - 1) * 100, 2),          # coin up more than this: LP loses to just holding
        "vs_5050_up_pct": round(((1 + d) ** 2 - 1) * 100, 2),
        "vs_5050_down_pct": round(((max(0.0, 1 - d)) ** 2 - 1) * 100, 2),
    }


def scenario(value_usd: float, apy_pct: float, days: int, move_pct: float) -> dict:
    r = 1 + move_pct / 100
    f = fee_share(apy_pct, days)
    lp = value_usd * (sqrt(r) + f)
    coin = value_usd * r
    half = value_usd * (1 + r) / 2
    return {"move_pct": move_pct, "lp_usd": round(lp, 2), "hold_coin_usd": round(coin, 2),
            "hold_5050_usd": round(half, 2), "lp_minus_coin_usd": round(lp - coin, 2),
            "lp_minus_5050_usd": round(lp - half, 2)}


def table(value_usd: float, apy_pct: float, days: int, moves=(-30, -20, -10, 0, 10, 20, 30)) -> list[dict]:
    return [scenario(value_usd, apy_pct, days, m) for m in moves]


def explain(coin: str, apy_pct: float, days: int, expected_move_pct: float | None = None) -> str:
    b = break_even(apy_pct, days)
    s = (f"{coin} 가격이 {days}일 안에 {b['vs_coin_up_pct']}% 넘게 오르면, 풀에 넣는 것보다 {coin} 그대로 들고 있는 게 나아요. "
         f"반대로 떨어지면 절반이 USDC라 덜 잃지만, 그건 코인을 절반 판 것과 같아요.")
    if expected_move_pct is not None:
        s += f" 설정한 예상 변동폭은 ±{expected_move_pct}%예요."
    return s + " 좁은 구간 풀은 실제 손실이 이 계산보다 커요."
