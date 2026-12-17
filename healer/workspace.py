"""The agent's sandbox: a fresh copy of the task, file tools with guard rails, and a test runner.

Guard rails:
- every path must stay inside the workspace (no ../, no absolute paths)
- the agent may write only .py files, and never anything under tests/: it can't "pass" by editing the tests
- the test run has a time limit, so an infinite loop can't hang the agent
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

TASKS = Path(__file__).resolve().parent.parent / "tasks"
MAX_FILE = 20_000
TEST_TIMEOUT = 15


class ToolError(Exception):
    pass


class Workspace:
    def __init__(self, task: str, root: Path):
        src = TASKS / task
        if not src.is_dir():
            raise ValueError(f"unknown task {task}; tasks: {', '.join(sorted(p.name for p in TASKS.iterdir()))}")
        self.dir = Path(root) / task
        if self.dir.exists():
            shutil.rmtree(self.dir)
        shutil.copytree(src, self.dir)
        self.starter = {p: (self.dir / p).read_text() for p in self.files() if not p.startswith("tests/")}
        self.runs: List[Dict] = []

    def _path(self, rel: str) -> Path:
        p = (self.dir / rel).resolve()
        if self.dir.resolve() not in p.parents:
            raise ToolError(f"{rel}: outside the workspace")
        return p

    def files(self) -> List[str]:
        return sorted(str(p.relative_to(self.dir)) for p in self.dir.rglob("*")
                      if p.is_file() and "__pycache__" not in p.parts)

    def read(self, rel: str) -> str:
        p = self._path(rel)
        if not p.is_file():
            raise ToolError(f"{rel}: no such file. Files: {', '.join(self.files())}")
        return p.read_text()

    def write(self, rel: str, content: str) -> str:
        p = self._path(rel)
        parts = Path(rel).parts
        if "tests" in parts or p.name.startswith("test_"):
            raise ToolError("tests are read-only: fix the code, not the tests")
        if p.suffix != ".py":
            raise ToolError("only .py files can be written")
        if len(content) > MAX_FILE:
            raise ToolError(f"file too large ({len(content)} chars, limit {MAX_FILE})")
        p.write_text(content)
        return f"wrote {rel} ({len(content.splitlines())} lines)"

    def run_tests(self) -> Dict:
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}
        try:
            proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                                  cwd=self.dir, env=env, capture_output=True, text=True, timeout=TEST_TIMEOUT)
            out = proc.stderr + proc.stdout
        except subprocess.TimeoutExpired:
            result = {"passed": 0, "total": None, "failing": [], "all": [], "output": f"TIMEOUT: tests took over {TEST_TIMEOUT}s "
                      "(infinite loop?)"}
            self.runs.append(result)
            return result
        status = dict(re.findall(r"^(test_\w+) \(.*?\) \.\.\. (ok|FAIL|ERROR)", out, re.M))
        if not status:                                   # import error etc.: the whole module failed
            status = {}
        failing = sorted(t for t, s in status.items() if s != "ok")
        ran = re.search(r"Ran (\d+) test", out)
        total = int(ran.group(1)) if ran else 0
        result = {"passed": total - len(failing) if status else 0, "total": total, "failing": failing,
                  "all": sorted(status), "output": self._trim(out)}
        self.runs.append(result)
        return result

    @staticmethod
    def _trim(out: str, limit: int = 4000) -> str:
        """Keep the failure details, drop the per-test 'ok' noise."""
        keep = [l for l in out.splitlines() if not l.endswith("... ok")]
        text = "\n".join(keep)
        return text if len(text) <= limit else text[:limit] + "\n[...trimmed]"
