"""Give the agent a coding task and watch it write, test and fix its way to green.

    python heal.py --task duration
    python heal.py --task slugify
    python heal.py --task duration --live      # Claude writes the code
"""
import argparse
from pathlib import Path

from healer.agent import diff, run
from healer.llm import ClaudeBrain
from healer.offline import OfflineCoder
from healer.workspace import TASKS, Workspace

p = argparse.ArgumentParser()
p.add_argument("--task", default="duration", choices=sorted(d.name for d in TASKS.iterdir() if d.is_dir()))
p.add_argument("--live", action="store_true")
p.add_argument("--max-test-runs", type=int, default=6)
a = p.parse_args()

ws = Workspace(a.task, Path("workspace"))
brain = ClaudeBrain() if a.live else OfflineCoder()
print(f"Task: {a.task}   workspace: {ws.dir}")
result = run(a.task, brain, ws, a.max_test_runs)
print(f"\n{brain.label}: {result['answer']}\n")
print("run  passed  failing")
seen_pass = set()
for i, r in enumerate(result["runs"], 1):
    reg = sorted(set(r["failing"]) & seen_pass)
    print(f"{i:>3}  {r['passed']}/{r['total']:<5} {', '.join(r['failing']) or '-'}" + (f"   <- regression: {', '.join(reg)}" if reg else ""))
    seen_pass |= set(r.get("all", [])) - set(r["failing"])
print(f"\n{'GREEN' if result['done'] else 'NOT GREEN'}: final code in {ws.dir}\n")
print(diff(ws))
