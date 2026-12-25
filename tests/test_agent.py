"""Agent verification, approval, recovery, and safety tests (unittest/pytest)."""
import ast
import contextlib
import copy
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from safe_doc_agent.core import (Guard, SafetyError, scan, coverage, parse_functions,
                                 verify_function, function_candidate, verify_readme,
                                 readme_candidate, add_docs)
from safe_doc_agent.agent import (make_plan, validate_plan, write_changes,
                                  saved_plan, unified_diff)
from safe_doc_agent.cli import main
from safe_doc_agent.sandbox import command

SOURCE = '''def add(a, b):
    return a + b

def generator(x):
    yield x

def documented(x):
    """Original documentation."""
    return x

def outer():
    def inner(x):
        return x
    return inner
'''

class BadGenerator:
    name = "fault-injection"
    def suggest(self, kind, evidence, errors, metrics):
        c = copy.deepcopy(evidence["expected"])
        if kind == "readme":
            c["setup_commands"] = ["pip install imaginary-package"]
        else:
            c["parameters"] = ["imaginary_parameter"]
        return c

class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.code = self.repo / "maths.py"
        self.code.write_text(SOURCE, encoding="utf-8")
    def tearDown(self):
        self.temp.cleanup()
    def test_scan_and_no_execution(self):
        marker = self.base / "executed"
        self.code.write_text(f"open({str(marker)!r}, 'w').close()\n" + SOURCE)
        plan = make_plan(self.repo)
        self.assertFalse(marker.exists())
        self.assertEqual(plan["coverage_before"]["documented"], 1)
        self.assertEqual(plan["coverage_after"]["documented"], 5)
    def test_verified_apply_preserves_behavior_and_existing_doc(self):
        before = self.code.read_bytes()
        plan = make_plan(self.repo)
        self.assertEqual(self.code.read_bytes(), before)
        self.assertFalse((self.repo / "README.md").exists())
        guard, changes = validate_plan(self.repo, plan)
        write_changes(guard, changes)
        functions = scan(self.repo)[3]
        self.assertEqual(coverage(functions)["percent"], 100.0)
        self.assertIn('"""Original documentation."""', self.code.read_text())
        self.assertTrue((self.repo / "README.md").exists())
        self.assertEqual(make_plan(self.repo)["changes"], {})
    def test_reject_hallucinations(self):
        f = parse_functions(SOURCE, "maths.py")[1][0][0]
        candidate = function_candidate(f)
        candidate["parameters"] = ["no_such_parameter"]
        candidate["return_kind"] = "yield"
        candidate["summary"] = "Connect to a remote database."
        self.assertEqual(len(verify_function(f, candidate)), 3)
        expected = readme_candidate({"maths.py": SOURCE}, [f])
        wrong = dict(expected, setup_commands=["pip install unknown"])
        self.assertTrue(verify_readme(expected, wrong))
    def test_retry_fallback(self):
        plan = make_plan(self.repo, BadGenerator(), retries=1)
        self.assertEqual(plan["metrics"]["rejected"], 5)
        self.assertEqual(plan["metrics"]["recovery_count"], 5)
        self.assertEqual(plan["coverage_after"]["percent"], 100.0)
    def test_step_budget(self):
        plan = make_plan(self.repo, BadGenerator(), max_steps=1)
        self.assertEqual(plan["metrics"]["steps"], 1)
        self.assertFalse(plan["changes"])
    def test_path_traversal(self):
        guard = Guard(self.repo)
        for bad in ("../outside.txt", "/etc/passwd", "x/../maths.py", "C:/Windows/file", "x\\y"):
            with self.subTest(path=bad), self.assertRaises(SafetyError):
                guard.path(bad, missing=True)
    def test_symlink_and_hardlink(self):
        external = self.base / "external.py"
        external.write_text(SOURCE)
        try:
            (self.repo / "linked.py").symlink_to(external)
            os.link(external, self.repo / "hard.py")
        except OSError:
            self.skipTest("Platform does not permit links.")
        plan = make_plan(self.repo)
        self.assertNotIn("linked.py", plan["changes"])
        self.assertNotIn("hard.py", plan["changes"])
        with self.assertRaises(SafetyError):
            Guard(self.repo).read("linked.py")
        with self.assertRaises(SafetyError):
            Guard(self.repo).read("hard.py")
        self.assertEqual(external.read_text(), SOURCE)
    def test_readme_symlink(self):
        target = self.base / "outside.md"
        target.write_text("Do not touch")
        try:
            (self.repo / "README.md").symlink_to(target)
        except OSError:
            self.skipTest("Platform does not permit symlinks.")
        plan = make_plan(self.repo)
        self.assertNotIn("README.md", plan["changes"])
        self.assertEqual(target.read_text(), "Do not touch")
    def test_outdated_plan_rejected(self):
        plan = make_plan(self.repo)
        self.code.write_text(SOURCE + "\n# changed\n")
        with self.assertRaises(SafetyError):
            validate_plan(self.repo, plan)
    def test_tampered_diff_and_candidate_rejected(self):
        plan = make_plan(self.repo)
        altered = copy.deepcopy(plan)
        altered["changes"]["maths.py"]["after"] += "\nprint('unapproved')\n"
        with self.assertRaises(SafetyError):
            validate_plan(self.repo, altered)
        altered = copy.deepcopy(plan)
        next(iter(altered["docstrings"].values()))["parameters"] = ["fake"]
        with self.assertRaises(SafetyError):
            validate_plan(self.repo, altered)
    def test_approval_declined(self):
        plan = make_plan(self.repo)
        path = saved_plan(self.base / "plan.json", plan)
        with patch("builtins.input", return_value="no"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["apply", str(self.repo), "--plan", str(path)]), 0)
        self.assertEqual(self.code.read_text(), SOURCE)
        self.assertFalse((self.repo / "README.md").exists())
    def test_plan_cannot_be_saved_inside_repository(self):
        plan = make_plan(self.repo)
        with self.assertRaises(SafetyError):
            saved_plan(self.repo / "plan.json", plan)
    def test_nested_decorators_async_and_arguments(self):
        source = """def outer(a, /, *args, x=1, **kwargs):
    @staticmethod
    def inner(y):
        return y
    return inner
async def compute(z):
    return z
"""
        self.code.write_text(source)
        plan = make_plan(self.repo)
        self.assertEqual(plan["coverage_after"]["percent"], 100.0)
        guard, changes = validate_plan(self.repo, plan)
        write_changes(guard, changes)
        self.assertIn("@staticmethod", self.code.read_text())
        self.assertIn("    kwargs:", self.code.read_text())
    def test_inline_unsupported_is_explicitly_skipped(self):
        self.code.write_text("def single(a): return a\n"
                             "def multiline(\n    a): return a\n"
                             "def supported(a):\n    return a\n")
        plan = make_plan(self.repo)
        self.assertEqual(plan["coverage_after"]["documented"], 1)
        self.assertEqual(len([w for w in plan["warnings"] if "unsupported" in w]), 2)
    def test_windows_line_endings_preserved(self):
        self.code.write_bytes(b"def foo(a):\r\n    return a\r\n")
        plan = make_plan(self.repo)
        result = plan["changes"]["maths.py"]["after"]
        self.assertNotIn("\n", result.replace("\r\n", ""))
    def test_existing_readme_preserved(self):
        readme = self.repo / "README.md"
        original = "# Human-written\n\nInstructions to retain.\n\n"
        readme.write_text(original)
        plan = make_plan(self.repo)
        self.assertTrue(plan["changes"]["README.md"]["after"].startswith(original))
    def test_sandbox_command_restrictions(self):
        args = command(self.repo, "python:3.12-slim", "test-name")
        for flag in ("--network", "--read-only", "--cap-drop", "--security-opt", "--user",
                     "--memory", "--pids-limit", "--cpus", "--pull"):
            self.assertIn(flag, args)
        self.assertEqual(args[args.index("--network") + 1], "none")
        self.assertTrue(args[args.index("--mount") + 1].endswith(",readonly"))
        self.assertEqual(args[args.index("--pull") + 1], "never")
    def test_malformed_code_skipped(self):
        (self.repo / "bad.py").write_text("def syntax error")
        plan = make_plan(self.repo)
        self.assertNotIn("bad.py", plan["changes"])
        self.assertTrue(any("bad.py" in w for w in plan["warnings"]))

if __name__ == "__main__":
    unittest.main()
