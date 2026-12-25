import json
import tempfile
import unittest
from pathlib import Path

import healer.workspace as wsmod
from healer.agent import diff, run
from healer.llm import ClaudeBrain
from healer.offline import OfflineCoder
from healer.workspace import ToolError, Workspace

quiet = lambda *a, **k: None
GOOD_DURATION = '''import re

UNITS = {"d": 86400, "h": 3600, "m": 60, "s": 1}
PART = r"(\\d+(?:\\.\\d+)?)([dhms])"


def parse_duration(text):
    text = re.sub(r"\\s+", "", text.lower())
    if not re.fullmatch(rf"(?:{PART})+", text):
        raise ValueError(text)
    return round(sum(float(n) * UNITS[u] for n, u in re.findall(PART, text)))
'''


def workspace(task="duration"):
    return Workspace(task, Path(tempfile.mkdtemp()))


class WorkspaceTest(unittest.TestCase):
    def test_guard_rails(self):
        ws = workspace()
        for path, msg in [("tests/test_duration.py", "read-only"), ("tests/new_helper.py", "read-only"),
                          ("../escape.py", "outside"), ("/tmp/x.py", "outside"), ("notes.txt", ".py"),
                          ("test_sneaky.py", "read-only")]:
            with self.assertRaisesRegex(ToolError, msg, msg=path):
                ws.write(path, "x = 1\n")
        with self.assertRaisesRegex(ToolError, "too large"):
            ws.write("duration.py", "#" * 30_000)
        with self.assertRaisesRegex(ToolError, "outside"):
            ws.read("../../README.md")

    def test_test_runner_reports_failures_and_success(self):
        ws = workspace()
        r = ws.run_tests()
        self.assertEqual((r["passed"], r["total"]), (0, 7))
        ws.write("duration.py", GOOD_DURATION)
        r = ws.run_tests()
        self.assertEqual((r["passed"], r["total"], r["failing"]), (7, 7, []))

    def test_infinite_loop_times_out(self):
        old = wsmod.TEST_TIMEOUT
        wsmod.TEST_TIMEOUT = 2
        try:
            ws = workspace()
            ws.write("duration.py", "def parse_duration(text):\n    while True:\n        pass\n")
            self.assertIn("TIMEOUT", ws.run_tests()["output"])
        finally:
            wsmod.TEST_TIMEOUT = old

    def test_syntax_error_counts_as_failing(self):
        ws = workspace()
        ws.write("duration.py", "def parse_duration(text:\n")
        r = ws.run_tests()
        self.assertEqual(r["passed"], 0)
        self.assertIn("SyntaxError", r["output"])


class AgentTest(unittest.TestCase):
    def test_both_tasks_go_green_and_catch_a_regression(self):
        for task, total in [("duration", 7), ("slugify", 6)]:
            ws = workspace(task)
            result = run(task, OfflineCoder(), ws, log=quiet)
            self.assertTrue(result["done"], task)
            self.assertEqual([r["passed"] for r in result["runs"]][-1], total)
            self.assertEqual(len(result["runs"]), 3)
            first_pass = set(result["runs"][0]["all"]) - set(result["runs"][0]["failing"])
            self.assertTrue(first_pass & set(result["runs"][1]["failing"]), f"{task}: expected a caught regression")
            self.assertIn("+import re", diff(ws))
            self.assertEqual(ws.read(f"tests/test_{task}.py"),
                             (wsmod.TASKS / task / "tests" / f"test_{task}.py").read_text())   # tests untouched

    def test_stops_when_out_of_test_runs(self):
        result = run("duration", OfflineCoder(), workspace(), max_test_runs=1, log=quiet)
        self.assertFalse(result["done"])
        self.assertIn("Test budget used up", result["answer"])

    def test_gives_up_instead_of_guessing(self):
        ws = workspace()
        (ws.dir / "tests" / "test_weeks.py").write_text(
            "import unittest\nfrom duration import parse_duration\n\n"
            "class W(unittest.TestCase):\n    def test_weeks(self):\n        self.assertEqual(parse_duration('1w'), 604800)\n")
        result = run("duration", OfflineCoder(), ws, log=quiet)
        self.assertFalse(result["done"])
        self.assertIn("no fix I trust", result["answer"])
        self.assertEqual(result["runs"][-1]["failing"], ["test_weeks"])


class LiveShapeTest(unittest.TestCase):
    def test_claude_writes_and_tests(self):
        try:
            import anthropic
        except ImportError:
            self.skipTest("anthropic not installed")
        try:
            import httpx2 as httpx     # anthropic 1.0 and later
        except ImportError:
            import httpx               # anthropic 0.x, the last to support Python 3.9
        sent = []
        replies = [
            {"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "toolu_1", "name": "write_file",
                                                     "input": {"path": "duration.py", "content": GOOD_DURATION}}]},
            {"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "toolu_2", "name": "run_tests", "input": {}}]},
            {"stop_reason": "end_turn", "content": [{"type": "text", "text": "All 7 tests pass."}]},
        ]

        def handler(req):
            sent.append(json.loads(req.content))
            return httpx.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
                                             "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
                                             **replies[len(sent) - 1]})

        client = anthropic.Anthropic(api_key="t", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
        result = run("duration", ClaudeBrain(client=client), workspace(), log=quiet)
        self.assertTrue(result["done"])
        self.assertEqual({t["name"] for t in sent[0]["tools"]}, {"list_files", "read_file", "write_file", "run_tests"})
        tests_result = json.loads(sent[2]["messages"][-1]["content"][0]["content"])
        self.assertEqual(tests_result["passed"], 7)


if __name__ == "__main__":
    unittest.main()
