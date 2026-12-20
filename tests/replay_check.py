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

idx_path = os.path.join(sub, "records", "index.json")
idx_backup = open(idx_path, encoding="utf-8").read()


def tampered(new_value, name):
    """Copy record 01 with its approval sentence's monthly gain ($5.36) replaced, replay it alone."""
    rec = json.load(open(os.path.join(sub, "records", "01-act.json")))
    for m in rec["messages"]:
        for tc in m.get("tool_calls") or []:
            if tc["name"] == "propose_move":
                assert "$5.36" in tc["args"]["summary"]
                tc["args"]["summary"] = tc["args"]["summary"].replace("$5.36", new_value)
    bad = os.path.join(sub, "records", name)
    json.dump(rec, open(bad, "w"), ensure_ascii=False)
    try:
        idx = json.loads(idx_backup)
        idx["records"].append(dict(idx["records"][0], file=name))
        json.dump(idx, open(idx_path, "w"), ensure_ascii=False, indent=2)
        return subprocess.run([sys.executable, replay, name], cwd=root, capture_output=True, text=True)
    finally:
        open(idx_path, "w", encoding="utf-8").write(idx_backup)
        os.remove(bad)


# a number that appears nowhere
p = tampered("$7.36", "zz-tampered.json")
check("made-up monthly gain: replay fails", p.returncode != 0 and "FAIL" in p.stdout)
check("made-up monthly gain: the approval stop's re-check fails", "propose_move fail" in p.stdout)
# a real number from another check in the same kind of run: SOL's JitoSOL gain
p = tampered("$9.47", "zz-tampered2.json")
check("another option's real number ($9.47, SOL) in the stablecoin sentence: re-check fails",
      p.returncode != 0 and "propose_move fail" in p.stdout)
# replaying a record that continues another run starts from that run's state
p = subprocess.run([sys.executable, replay, "02-silent.json"], cwd=root, capture_output=True, text=True)
check("02 alone runs 01 first and passes", p.returncode == 0 and "01-act.json" in p.stdout)
print("REPLAY CHECK PASS" if not fails else f"REPLAY CHECK FAILED: {fails}")
sys.exit(1 if fails else 0)
