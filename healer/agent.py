"""The coding loop: read -> write -> run tests -> read failures -> fix -> run tests ... until green."""
from __future__ import annotations

import difflib
import json
from typing import Any, Dict, List

from .workspace import ToolError, Workspace

SYSTEM = """You are a careful coding agent. Implement the task in the workspace so that every test passes.

Rules:
- Read SPEC.md, the starter file and the tests first.
- You cannot change anything under tests/. Fix the code, never the tests.
- After every change, call run_tests. Read the failure output carefully and fix the cause, not the symptom.
- Watch for regressions: a test that passed before and fails now means your last change broke it.
- Keep the code small, readable and standard-library only.
- When all tests pass, stop and summarize what you built and what each fix was for.
- If you can't make progress after a few attempts, stop and explain what is blocking you."""

TOOLS: List[Dict[str, Any]] = [
    {"name": "list_files", "description": "List the files in the workspace.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "read_file", "description": "Read a file in the workspace.",
     "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "write_file", "description": "Replace a .py file's whole content. Files under tests/ are read-only.",
     "input_schema": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                      "required": ["path", "content"]}},
    {"name": "run_tests", "description": "Run the unit tests. Returns passed/total, failing test names and the failure output.",
     "input_schema": {"type": "object", "properties": {}}},
]


def execute(ws: Workspace, name: str, args: Dict[str, Any]) -> str:
    if name == "list_files":
        return json.dumps(ws.files())
    if name == "read_file":
        return ws.read(args["path"])
    if name == "write_file":
        return ws.write(args["path"], args["content"])
    if name == "run_tests":
        return json.dumps(ws.run_tests())
    raise ToolError(f"unknown tool {name}")


def run(task: str, brain, ws: Workspace, max_test_runs: int = 6, log=print) -> Dict[str, Any]:
    messages: List[Dict[str, Any]] = [{"role": "user", "content": f"Task: {task}. Make all the tests pass."}]
    for _ in range(40):
        reply = brain.respond(SYSTEM, messages, TOOLS)
        messages.append({"role": "assistant", "content": reply["content"]})
        calls = [b for b in reply["content"] if b["type"] == "tool_use"]
        text = "\n".join(b["text"] for b in reply["content"] if b["type"] == "text").strip()
        if not calls:
            return {"answer": text, "runs": ws.runs, "done": bool(ws.runs) and not ws.runs[-1]["failing"]
                    and ws.runs[-1]["passed"] > 0}
        if text:
            log(f"\n{brain.label}: {text}")
        results = []
        for c in calls:
            if c["name"] == "run_tests" and len(ws.runs) >= max_test_runs:
                out, err = f"Test budget used up ({max_test_runs} runs). Stop and report.", True
            else:
                try:
                    out, err = execute(ws, c["name"], c["input"]), False
                except (ToolError, KeyError) as exc:
                    out, err = f"Error: {exc}", True
            if c["name"] == "run_tests" and not err:
                r = json.loads(out)
                log(f"  -> run_tests: {r['passed']}/{r['total']} pass" + (f", failing: {', '.join(r['failing'])}" if r["failing"] else " ✔"))
            else:
                log(f"  -> {c['name']}({c['input'].get('path', '')}){' ERROR: ' + out if err else ''}")
            results.append({"type": "tool_result", "tool_use_id": c["id"], "content": out, "is_error": err})
        messages.append({"role": "user", "content": results})
    return {"answer": "[stopped: too many steps]", "runs": ws.runs, "done": False}


def diff(ws: Workspace) -> str:
    out = []
    for rel, before in ws.starter.items():
        after = ws.read(rel)
        if after != before:
            out += difflib.unified_diff(before.splitlines(), after.splitlines(), f"a/{rel}", f"b/{rel}", lineterm="")
    return "\n".join(out)
