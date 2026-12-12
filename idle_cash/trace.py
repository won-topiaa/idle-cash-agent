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
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event, "inputs": inputs,
           "decision": result.get("decision"), "pick": pick, "reason": det.get("reason"),
           "evidence": evidence or []}
    with open(path, "a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
