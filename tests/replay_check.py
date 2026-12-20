"""Checks the record replay (submissions/langchain-personal-agent-2026/replay.py), no API key:
1. all recorded real-model runs replay with the same tools, answers and approvals, and pass the re-check
2. a tampered copy (a wrong monthly gain written into the approval sentence) is caught by the re-check"""
import json, os, shutil, subprocess, sys, tempfile
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sub = os.path.join(root, "submissions", "langchain-personal-agent-2026")
replay = os.path.join(sub, "replay.py")
fails = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


p = subprocess.run([sys.executable, replay], cwd=root, capture_output=True, text=True)
check("all records replay and pass the re-check", p.returncode == 0 and "REPLAY PASS" in p.stdout)

# tamper with a copy of record 01: the approval sentence now claims $7.36 a month instead of $5.36
tmp = tempfile.mkdtemp()
rec = json.load(open(os.path.join(sub, "records", "01-act.json")))
for m in rec["messages"]:
    for tc in m.get("tool_calls") or []:
        if tc["name"] == "propose_move":
            assert "$5.36" in tc["args"]["summary"]
            tc["args"]["summary"] = tc["args"]["summary"].replace("$5.36", "$7.36")
bad = os.path.join(sub, "records", "zz-tampered.json")
json.dump(rec, open(bad, "w"), ensure_ascii=False)
idx_path = os.path.join(sub, "records", "index.json")
idx_backup = open(idx_path, encoding="utf-8").read()
try:
    idx = json.loads(idx_backup)
    first = dict(idx["records"][0], file="zz-tampered.json")
    idx["records"].append(first)
    json.dump(idx, open(idx_path, "w"), ensure_ascii=False, indent=2)
    p = subprocess.run([sys.executable, replay, "zz-tampered.json"], cwd=root, capture_output=True, text=True)
    out = p.stdout
    check("tampered sentence: replay fails", p.returncode != 0 and "FAIL" in out)
    check("tampered sentence: the approval stop's re-check fails", "propose_move fail" in out)
finally:
    open(idx_path, "w", encoding="utf-8").write(idx_backup)
    os.remove(bad)
print("REPLAY CHECK PASS" if not fails else f"REPLAY CHECK FAILED: {fails}")
sys.exit(1 if fails else 0)
