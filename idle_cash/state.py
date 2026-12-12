"""Small JSON state file: positions, pending proposals, declined proposals, seen pools.
This is the agent's memory for dedupe across runs."""
from __future__ import annotations
import json, os

DEFAULT = {"position": None, "pending": None, "declined": [], "seen_rejected": [], "log": []}


class State:
    def __init__(self, path: str):
        self.path = path
        self.data = json.load(open(path)) if os.path.exists(path) else json.loads(json.dumps(DEFAULT))

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        json.dump(self.data, open(self.path, "w"), indent=2, ensure_ascii=False)

    def __getitem__(self, k):
        return self.data[k]

    def __setitem__(self, k, v):
        self.data[k] = v
