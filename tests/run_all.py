"""Runs every offline check in one go: python tests/run_all.py (no API key, no network)."""
import os, subprocess, sys
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCN = "submissions/langchain-personal-agent-2026"
checks = ["run_replay.py", f"run_replay.py --events {SCN}/example/scenario.json --logs {SCN}/example/logs", "tests/mcp_client_smoke.py", "tests/security_test.py", "tests/agent_offline_test.py",
          "tests/backtest_check.py", "tests/alerts_check.py", "tests/buy_list_check.py", "tests/user_plan_check.py",
          "tests/portfolio_check.py", "tests/run_agent_check.py", "tests/web_app_check.py", "tests/recheck_check.py", "tests/replay_check.py", "tests/devnet_check.py",
          "tools/make_run_log_bundle.py"]  # last: rebuilds docs/run_logs.md from the fresh logs
failed = []
for c in checks:
    r = subprocess.run([sys.executable, *c.split()], cwd=root, capture_output=True, text=True)
    last = (r.stdout.strip().splitlines() or ["(no output)"])[-1]
    print(f"{'ok  ' if r.returncode == 0 else 'FAIL'} {c.split(' --')[0] + (' (지민 시나리오)' if '--events' in c else '')}: {last[:90]}")
    if r.returncode:
        failed.append(c)
        print(r.stderr[-1500:])
print("ALL CHECKS PASS" if not failed else f"{len(failed)} FAILED: {failed}")
sys.exit(1 if failed else 0)
