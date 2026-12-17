"""An offline stand-in for the model, so the demo runs free with no API key.

Be clear about what this is: it is NOT a general coder. For each bundled task it knows a
first draft and a set of targeted fixes, one per kind of failure. Each round it reads the
test output, picks fixes ONLY for the tests that are actually failing, rewrites the file,
and runs the tests again. Like a real model it can break something while fixing something
else, and then the tests catch it. Use --live to have Claude write the code itself.
"""
from __future__ import annotations

import itertools
import json
import re
from typing import Any, Dict, List, Set


def render_duration(f: Set[str]) -> str:
    units = '{"d": 86400, "h": 3600, "m": 60, "s": 1}' if "test_days" in f else '{"h": 3600, "m": 60, "s": 1}'
    num = r"\d+(?:\.\d+)?" if "test_decimals" in f else r"\d+"
    unit = "[dhms]" if "test_days" in f else "[hms]"
    body = []
    if "test_uppercase" in f:
        body.append("    text = text.lower()")
    if "test_spaces" in f:
        body.append('    text = re.sub(r"\\s+", "", text)')
    if "test_rejects_garbage" in f:
        body += ['    if not re.fullmatch(rf"(?:{PART})+", text):',
                 '        raise ValueError(f"not a duration: {text!r}")']
    conv, ret = ("float", "round(total)") if "test_decimals" in f else ("int", "total")
    body += ["    total = 0",
             "    for number, unit in re.findall(PART, text):",
             f"        total += {conv}(number) * UNITS[unit]",
             f"    return {ret}"]
    return (f'import re\n\nUNITS = {units}\nPART = r"({num})({unit})"\n\n\n'
            f'def parse_duration(text: str) -> int:\n    """See SPEC.md."""\n' + "\n".join(body) + "\n")


def render_slugify(f: Set[str]) -> str:
    lines = ["import re"]
    if "test_accents" in f:
        lines.append("import unicodedata")
    lines += ["", "", "def slugify(title: str, max_length: int = 50) -> str:", '    """See SPEC.md."""']
    if "test_accents" in f:
        lines.append('    title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()')
    lines.append('    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")')
    if "test_max_length_cuts_at_word_boundary" in f:
        lines.append("    if len(slug) > max_length:")
        if "test_single_long_word_is_cut" in f:
            lines += ['        head = slug[:max_length + 1]',
                      '        slug = head.rsplit("-", 1)[0] if "-" in head else slug[:max_length]']
        else:
            lines.append('        slug = slug[:max_length + 1].rsplit("-", 1)[0]')
        lines.append('        slug = slug.strip("-")')
    else:
        lines.append("    slug = slug[:max_length]")
    lines.append('    return slug or "untitled"' if "test_empty" in f else "    return slug")
    return "\n".join(lines) + "\n"


TASKS = {
    "duration": {"file": "duration.py", "render": render_duration, "why": {
        "test_days": "the 'd' unit is missing: add days (86400 s)",
        "test_decimals": "only whole numbers are matched, so '1.5h' is read as '5h': accept decimals and round",
        "test_uppercase": "units are matched in lowercase only: lowercase the input first",
        "test_rejects_garbage": "bad input silently returns 0: require the whole string to be duration parts, else ValueError",
        "test_spaces": "the strict whole-string check now rejects spaces between parts: remove whitespace first"}},
    "slugify": {"file": "slugify.py", "render": render_slugify, "why": {
        "test_accents": "accented letters are dropped as non-ASCII: strip accents with NFKD normalization first",
        "test_max_length_cuts_at_word_boundary": "the slug is cut mid-word: cut back to the last hyphen",
        "test_empty": "a title with no letters gives an empty slug: return 'untitled'",
        "test_single_long_word_is_cut": "cutting back to a hyphen fails when there is none: fall back to a hard cut"}},
}


class OfflineCoder:
    label = "Coder (offline)"

    def __init__(self):
        self._ids = itertools.count(1)
        self.fixes: Set[str] = set()

    def _call(self, _tool, **args):
        return {"type": "tool_use", "id": f"toolu_offline_{next(self._ids):02d}", "name": _tool, "input": args}

    @staticmethod
    def _say(text, *calls):
        return {"stop_reason": "tool_use" if calls else "end_turn", "content": [{"type": "text", "text": text}, *calls]}

    @staticmethod
    def _history(messages) -> List[Dict[str, Any]]:
        calls, results = [], {}
        for m in messages:
            if isinstance(m["content"], list):
                for b in m["content"]:
                    if b.get("type") == "tool_use":
                        calls.append(b)
                    elif b.get("type") == "tool_result":
                        results[b["tool_use_id"]] = b
        return [{"name": c["name"], "input": c["input"], "result": results.get(c["id"], {}).get("content", ""),
                 "error": results.get(c["id"], {}).get("is_error", False)} for c in calls]

    def respond(self, system, messages, tools):
        task = re.search(r"Task: (\w+)", messages[0]["content"]).group(1)
        if task not in TASKS:
            return self._say(f"The offline coder only knows the bundled tasks ({', '.join(TASKS)}). Use --live.")
        t = TASKS[task]
        hist = self._history(messages)
        if not hist:
            return self._say("Reading the spec, the starter file and the tests.",
                             self._call("read_file", path="SPEC.md"), self._call("read_file", path=t["file"]),
                             self._call("read_file", path=f"tests/test_{task}.py"))
        last = hist[-1]
        if last["name"] == "read_file":
            return self._say("Writing a first draft from the spec.",
                             self._call("write_file", path=t["file"], content=t["render"](self.fixes)))
        if last["name"] == "write_file":
            return self._say("Running the tests.", self._call("run_tests"))
        if last["error"]:
            return self._say(f"I can't continue: {last['result'].replace('Error: ', '')}")
        runs = [json.loads(h["result"]) for h in hist if h["name"] == "run_tests" and not h["error"]]
        now = runs[-1]
        if not now["failing"] and now["passed"]:
            return self._say(f"All {now['total']} tests pass after {len(runs)} test runs. Fixes made: "
                             + ("; ".join(t["why"][f] for f in sorted(self.fixes)) or "none, the first draft passed") + ".")
        failing = set(now["failing"])
        regressed = failing & ({x for r in runs[:-1] for x in self._passed(r)})
        todo = sorted(f for f in failing if f in t["why"] and f not in self.fixes)
        if not todo:
            return self._say(f"Still failing: {', '.join(sorted(failing))}. I have no fix I trust for these, so I'm "
                             "stopping here rather than guessing. A human should look at the test output.")
        self.fixes.update(todo)
        note = (f"Regression: {', '.join(sorted(regressed))} passed before and fails now. " if regressed else "")
        return self._say(f"{now['passed']}/{now['total']} pass. {note}Fixing: "
                         + " | ".join(f"{f}: {t['why'][f]}" for f in todo),
                         self._call("write_file", path=t["file"], content=t["render"](self.fixes)))

    @staticmethod
    def _passed(run):
        return set(run.get("all", [])) - set(run["failing"])
