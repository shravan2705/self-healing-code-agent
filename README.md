# self-healing-code-agent — a coding agent that writes, tests and fixes its own code

[![ci](https://github.com/shravan2705/self-healing-code-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/shravan2705/self-healing-code-agent/actions/workflows/ci.yml)

Give the agent a spec and a test suite. It writes the code, **runs the tests, reads the failures,
fixes the cause, and runs them again** until everything is green. It catches its own regressions
along the way.

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 600px)" srcset="docs/flow-dark-narrow.svg">
  <source media="(max-width: 600px)" srcset="docs/flow-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/flow-dark.svg">
  <img src="docs/flow-light.svg" width="100%" alt="The agent reads a spec and tests, writes code, and the workspace checks each write. Tests run in a time-limited process. Failures go back to the agent until all tests pass. Attempts to edit the tests are refused.">
</picture>

The same loop runs inside coding agents like Claude Code. The tests are the agent's source of
truth, so it is **not allowed to edit them**: it has to fix the code.

Python standard library only. Runs offline with a scripted coder, or `--live` to have Claude write the code.

---

## Quick start

You need Python 3.9 or newer. Nothing to install for the offline mode.

```bash
git clone https://github.com/shravan2705/self-healing-code-agent
cd self-healing-code-agent

python3 heal.py --task duration       # parse "1h 30m" -> 5400
python3 heal.py --task slugify        # "Café Crème!" -> "cafe-creme"
python3 -m unittest discover -s tests -v
```

Each run copies the task into a fresh `workspace/<task>/`, so you can open the code it wrote.

## Real output

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 600px)" srcset="docs/results-dark-narrow.svg">
  <source media="(max-width: 600px)" srcset="docs/results-light-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/results-dark.svg">
  <img src="docs/results-light.svg" width="100%" alt="In the duration task, run 1 passes 3 of 7 tests, run 2 passes 6 of 7 with one regression, run 3 passes all 7.">
</picture>

`python3 heal.py --task duration`:

```text
Task: duration   workspace: workspace/duration

Coder (offline): Reading the spec, the starter file and the tests.
  -> read_file(SPEC.md)
  -> read_file(duration.py)
  -> read_file(tests/test_duration.py)

Coder (offline): Writing a first draft from the spec.
  -> write_file(duration.py)

Coder (offline): Running the tests.
  -> run_tests: 3/7 pass, failing: test_days, test_decimals, test_rejects_garbage, test_uppercase

Coder (offline): 3/7 pass. Fixing: test_days: the 'd' unit is missing: add days (86400 s) | test_decimals: only whole numbers are matched, so '1.5h' is read as '5h': accept decimals and round | test_rejects_garbage: bad input silently returns 0: require the whole string to be duration parts, else ValueError | test_uppercase: units are matched in lowercase only: lowercase the input first
  -> write_file(duration.py)

Coder (offline): Running the tests.
  -> run_tests: 6/7 pass, failing: test_spaces

Coder (offline): 6/7 pass. Regression: test_spaces passed before and fails now. Fixing: test_spaces: the strict whole-string check now rejects spaces between parts: remove whitespace first
  -> write_file(duration.py)

Coder (offline): Running the tests.
  -> run_tests: 7/7 pass ✔

run  passed  failing
  1  3/7     test_days, test_decimals, test_rejects_garbage, test_uppercase
  2  6/7     test_spaces   <- regression: test_spaces
  3  7/7     -

GREEN: final code in workspace/duration

--- a/duration.py
+++ b/duration.py
@@ -1,3 +1,16 @@
+import re
+
+UNITS = {"d": 86400, "h": 3600, "m": 60, "s": 1}
+PART = r"(\d+(?:\.\d+)?)([dhms])"
+
+
 def parse_duration(text: str) -> int:
     """See SPEC.md."""
-    raise NotImplementedError
+    text = text.lower()
+    text = re.sub(r"\s+", "", text)
+    if not re.fullmatch(rf"(?:{PART})+", text):
+        raise ValueError(f"not a duration: {text!r}")
+    total = 0
+    for number, unit in re.findall(PART, text):
+        total += float(number) * UNITS[unit]
+    return round(total)
```

**Run 2 is the interesting one.** The fix for `test_rejects_garbage` (only accept strings made
entirely of duration parts) was right, but it also rejected `"1h 15m"`, which used to pass. The
agent spots that a previously passing test now fails, names it as a regression, and fixes it.

`slugify` follows the same pattern. Cutting the slug back to the last hyphen fixes long titles,
but breaks the case of a single long word with no hyphen:

```text
run  passed  failing
  1  3/6     test_accents, test_empty, test_max_length_cuts_at_word_boundary
  2  5/6     test_single_long_word_is_cut   <- regression: test_single_long_word_is_cut
  3  6/6     -
```

## Guard rails: what the agent can and can't do

| Rule | Enforced in `healer/workspace.py` | Why |
|---|---|---|
| **Tests are read-only** | `write_file` refuses anything under `tests/` or named `test_*` | Otherwise the easiest way to "pass" is to weaken the tests |
| Stay in the workspace | Paths are resolved, and `../` or absolute paths are refused | The agent can't touch your repo or your machine |
| Only `.py` files, at most 20 KB | `write_file` checks suffix and size | Small surface, no binaries or config files |
| Tests time out after 15 s | `subprocess.run(..., timeout=15)` | An infinite loop in generated code can't hang the agent |
| Clean environment | The test process gets only `PATH` | No API keys or secrets from your shell leak into generated code |
| Test budget | At most 6 test runs (`--max-test-runs`) | The loop always ends; cost is capped |
| Give up honestly | With no fix it trusts, it stops and says what's still failing | Better than guessing until the budget runs out |

**This is not a security sandbox.** Generated code runs as a normal Python process on your
machine. For untrusted tasks or real repos, run the tests inside a container or VM with no network
access, the way production coding agents do.

## How the loop works (`healer/agent.py`)

```python
reply = brain.respond(SYSTEM, messages, TOOLS)      # read_file / write_file / run_tests / list_files
for call in tool_uses(reply):
    try:    out, is_error = execute(workspace, call), False
    except ToolError as e:
            out, is_error = f"Error: {e}", True      # refused writes go back to the model too
messages += [assistant(reply), user(tool_results)]
# run_tests returns: {"passed": 6, "total": 7, "failing": ["test_spaces"], "output": "<tracebacks>"}
```

The system prompt tells the model to read before writing, run tests after every change, fix causes
not symptoms, watch for regressions, never touch the tests, and stop and explain if it's stuck.

## The offline coder: what it is and isn't

The offline coder is **not a general programmer**. For each bundled task it knows a first draft and
one targeted fix per kind of failure. Each round it reads the real test results, applies fixes
**only for the tests that are actually failing**, and runs the tests again. Its regressions are
real: they come from a fix interacting with an earlier one, and the test runner catches them. If a
failure has no known fix, it stops (one test adds an unknown `test_weeks` to prove it).

To see real code generation, use Claude:

```bash
pip install -r requirements.txt     # the anthropic SDK, only needed for --live
ant auth login                      # or: export ANTHROPIC_API_KEY=...  (ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)
python3 heal.py --task duration --live
python3 heal.py --task slugify --live
```

- The model is `claude-opus-5-5` with adaptive thinking. A task is usually 4–10 API calls.
- **Add your own task:** create `tasks/<name>/` with `SPEC.md`, a starter `<name>.py` and
  `tests/test_<name>.py`, then run `python3 heal.py --task <name> --live`.

## Security view

How this project maps to the [OWASP Top 10 for Agentic Applications](https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/), including what it does **not** cover.

| Risk | Control in this repo | Proof | Not covered |
|---|---|---|---|
| **ASI05 Unexpected Code Execution** | Writes are confined to the workspace, tests are read-only, and generated code runs with a time limit and no inherited secrets | `test_guard_rails`, `test_infinite_loop_times_out` | It is not a sandbox: use a container with no network for untrusted tasks |

## Files

```
tasks/duration/        SPEC.md, starter duration.py, tests (7)
tasks/slugify/         SPEC.md, starter slugify.py, tests (6)
healer/workspace.py    fresh copy per run, file tools with guard rails, test runner with timeout
healer/agent.py        system prompt, tools and the write-test-fix loop, plus the final diff
healer/offline.py      the offline coder (bundled tasks only)
healer/llm.py          ClaudeBrain for --live
heal.py                run a task: --task, --live, --max-test-runs
tests/                 8 tests: guard rails, timeout, syntax errors, both tasks, budget, giving up, live request shape
```

## Related

[build-ai-agents](https://github.com/shravan2705/build-ai-agents) ·
[llm-eval-harness](https://github.com/shravan2705/llm-eval-harness) (tests for LLM output) ·
[sql-analyst-agent](https://github.com/shravan2705/sql-analyst-agent) ·
[multi-agent-incident-team](https://github.com/shravan2705/multi-agent-incident-team)

MIT licensed.
