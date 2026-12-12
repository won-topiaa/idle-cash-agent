"""Append-only decision log: every check, every answer, with the evidence behind it. One JSON object per line."""
from __future__ import annotations
import json, os
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def record(event: str, inputs: dict, result: dict, evidence: list | None = None, path: str | None = None) -> None:
    path = path or os.environ.get("IDLE_CASH_TRACE") or os.path.join(HERE, "memory/decisions.jsonl")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    det = result.get("details") or {}
    pick = (det.get("to") or {}).get("id") or (det.get("to") or {}).get("pool")
    if not pick and isinstance(result.get("pick"), dict):  # SOL/ETH results (coins.py)
        p = result["pick"]
        pick = p.get("option")
        evidence = evidence or [{"apy": p.get("apy"), "as_of": p.get("apy_as_of"), "status": p.get("apy_status"),
                                 "net_usd_per_month": p.get("net_usd_per_month"), "assumed": p.get("assumed")}]
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event, "inputs": inputs,
           "decision": result.get("decision"), "pick": pick, "reason": det.get("reason"),
           "evidence": evidence or []}
    with open(path, "a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
