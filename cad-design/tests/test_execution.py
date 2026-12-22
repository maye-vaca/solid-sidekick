"""Offline execution metadata regressions; no CAD imports, execution or approval."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
FOUNDATION = ROOT / "scripts" / "foundation"
sys.path.insert(0, str(FOUNDATION))

from cadkit import execution
from cadkit import __main__ as cli


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "project"
        self.root.mkdir()
        for name in ("design_brief.json", "model.py", "checks.py"):
            shutil.copyfile(ROOT / "templates" / name, self.root / name)
        shutil.copyfile(FOUNDATION / "requirements.txt", self.root / "requirements.txt")
        (self.root / "check-result.txt").write_text("Explicit offline fixture result\n", encoding="utf-8")

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.root.rglob("*") if p.is_file()}

    def invoke(self, *args):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    def test_missing_and_corrupt_state_are_read_only_not_repaired(self):
        before = self.snapshot()
        for args in (("execution", "show"), ("status", "--compact"), ("status", "--json", "--execution")):
            code, out, error = self.invoke(*args, "--project", str(self.root))
            self.assertEqual(code, 0, error)
            report = json.loads(out)
            self.assertEqual(report.get("execution", report)["status"], "missing")
            self.assertEqual(before, self.snapshot())
            self.assertFalse((self.root / ".cadkit-local").exists())
        execution.plan(self.root, "inspect_status")
        path = self.root / execution.STATE
        for content in ('{broken', '{"schema_version":1,"schema_version":1}',
                        execution._encoded({"schema_version": True, "observations": [],
                                            "reads": [], "continuation": None})):
            path.write_text(content, encoding="utf-8")
            before = self.snapshot()
            for args in (("execution", "show"), ("status", "--compact")):
                code, out, error = self.invoke(*args, "--project", str(self.root))
                self.assertNotEqual(code, 0)
                self.assertEqual(out, "")
                self.assertEqual(json.loads(error)["error"]["code"], "execution_state_invalid")
                self.assertEqual(before, self.snapshot())

    def test_plan_is_not_execution_and_observation_requires_real_evidence(self):
        result = execution.plan(self.root, "inspect_status")
        self.assertFalse(result["completed"])
        self.assertEqual(execution.inspect_execution(self.root)["observations"], 0)
        before = self.snapshot()
        for action, outcome, evidence in (
                ("check_run", "planned", ["check-result.txt"]),
                ("apply", "passed", ["check-result.txt"]),
                ("check_run", "passed", ["not-created.txt"])):
            with self.subTest(action=action, outcome=outcome), self.assertRaises(ValueError):
                execution.record_observation(self.root, action, outcome, evidence)
            self.assertEqual(before, self.snapshot())
        result = execution.record_observation(self.root, "check_run", "failed", ["check-result.txt"])
        self.assertFalse(result["independently_verified"])
        status = execution.inspect_execution(self.root)
        self.assertEqual(status["status"], "stale")
        self.assertIn("observations_changed", status["reasons"])
        self.assertEqual(status["last_observation"]["outcome"], "failed")
        self.assertIsNone(status["next_action"])
        self.assertEqual(status["last_observation"]["evidence"][0]["path"], "check-result.txt")
        code, out, error = self.invoke("execution", "show", "--full", "--project", str(self.root))
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(out)["record"]["observations"][0]["outcome"], "failed")
        execution.plan(self.root, "inspect_evidence", blocker="Checks failed; inspect retained result")
        self.assertEqual(execution.inspect_execution(self.root)["status"], "current")

    def test_source_brief_environment_and_evidence_changes_invalidate_hints(self):
        execution.record_observation(self.root, "check_run", "passed", ["check-result.txt"])
        execution.plan(self.root, "inspect_status")
        self.assertEqual(execution.inspect_execution(self.root)["status"], "current")
        before = self.snapshot()
        execution.inspect_execution(self.root)
        self.assertEqual(before, self.snapshot())
        for filename, expected in (("model.py", "source_sha256_changed"),
                                   ("design_brief.json", "brief_sha256_changed"),
                                   ("check-result.txt", "evidence_missing_or_changed:check-result.txt")):
            path = self.root / filename
            data = path.read_bytes()
            path.write_bytes(data + b"\n")
            status = execution.inspect_execution(self.root)
            self.assertEqual(status["status"], "stale")
            self.assertIn(expected, status["reasons"])
            self.assertIsNone(status["next_action"])
            path.write_bytes(data)
        with patch.dict(os.environ, {"CAD_VALIDATION_PYTHON": "different-approved-python"}):
            status = execution.inspect_execution(self.root)
        self.assertIn("environment_sha256_changed", status["reasons"])
        (self.root / "check-result.txt").unlink()
        self.assertIn("evidence_missing_or_changed:check-result.txt",
                      execution.inspect_execution(self.root)["reasons"])

    def test_recorded_choice_and_unverified_environment_never_authorize_execution(self):
        brief_path = self.root / "design_brief.json"
        brief = json.loads(brief_path.read_text(encoding="utf-8"))
        brief["decisions"] = {"bore": {"status": "awaiting_choice", "blocks_modeling": True,
                                       "selected_option": None, "source": "Human intent unresolved"}}
        brief_path.write_text(json.dumps(brief), encoding="utf-8")
        for action in ("edit_source", "run_checks", "qualify", "verify"):
            with self.subTest(action=action), self.assertRaises(ValueError):
                execution.plan(self.root, action)
        execution.plan(self.root, "inspect_status", blocker="Human intent unresolved")
        result = execution.inspect_execution(self.root)
        self.assertEqual(result["next_action"], "inspect_status")
        self.assertEqual(result["blocker"], "Human intent unresolved")
        self.assertIn("not independently verified", result["scope"])

    def test_allowed_hints_do_not_bypass_metadata_or_recorded_failure(self):
        binding, status, doctor = execution._context(self.root)
        status["recorded_gates"].update(blocking_decisions=[], deliverable_awaiting_choice=False,
                                        open_decisions=[])
        status["next_commands"] = ["python -m cadkit.incremental qualify"]
        doctor["status"] = "needs_attention"
        with patch.object(execution, "_context", return_value=(binding, status, doctor)):
            execution.plan(self.root, "edit_source")
            for action in ("run_checks", "qualify"):
                with self.subTest(action=action), self.assertRaises(ValueError):
                    execution.plan(self.root, action)
            doctor["status"] = "ready"
            execution.plan(self.root, "qualify")
            execution.record_observation(self.root, "check_run", "failed", ["check-result.txt"])
            with self.assertRaisesRegex(ValueError, "Recorded failure"):
                execution.plan(self.root, "qualify")
            execution.plan(self.root, "run_checks")
            self.assertEqual(execution.inspect_execution(self.root)["next_action"], "run_checks")

    def test_hash_coverage_recognizes_canonical_and_copied_content(self):
        canonical = Path(self.temporary.name) / "references"
        canonical.mkdir()
        content = "First line\nSecond line\nThird line\n"
        (canonical / "guide.md").write_text(content, encoding="utf-8")
        (self.root / "COPIED_GUIDE.md").write_text(content, encoding="utf-8")
        before = self.snapshot()
        execution.document(self.root, "guide.md", reference_root=canonical, start=1, end=2)
        self.assertEqual(before, self.snapshot())
        first = execution.document(self.root, "guide.md", reference_root=canonical,
                                   start=1, end=2, record=True)
        unknown = execution.inspect_execution(self.root)
        self.assertEqual(unknown["status"], "unknown")
        self.assertIsNone(unknown["next_action"])
        copied = execution.document(self.root, "COPIED_GUIDE.md", start=2, end=3)
        self.assertEqual(first["sha256"], copied["sha256"])
        self.assertEqual(copied["previously_read"], [{"start": 1, "end": 2}])
        (self.root / "COPIED_GUIDE.md").write_text(content + "Changed\n", encoding="utf-8")
        self.assertEqual(execution.document(self.root, "COPIED_GUIDE.md", start=1, end=2)["previously_read"], [])
        before = self.snapshot()
        for start, end in ((0, 1), (2, 1), (1, 121), (1, 9000000)):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                execution.document(self.root, "COPIED_GUIDE.md", start=start, end=end, record=True)
        self.assertEqual(before, self.snapshot())

    def test_invalid_paths_commands_and_linked_state_are_refused(self):
        before = self.snapshot()
        for filename in ("../check-result.txt", "output/../../check-result.txt", "C:\\outside.txt",
                         "\\\\host\\share\\secret.txt", "/etc/passwd", "check-result.txt:stream"):
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                execution.record_observation(self.root, "check_run", "passed", [filename])
        for action in ("python model.py", "apply", "approve", "install", "cmd /c echo unsafe"):
            with self.subTest(action=action), self.assertRaises(ValueError):
                execution.plan(self.root, action)
        self.assertEqual(before, self.snapshot())
        directory = self.root / ".cadkit-local"
        directory.mkdir()
        with patch.object(execution.Path, "lstat", return_value=type("LinkInfo", (), {
                "st_mode": 0, "st_file_attributes": stat_reparse_point()})()):
            with self.assertRaisesRegex(ValueError, "Linked/reparse"):
                execution.inspect_execution(self.root)
        self.assertFalse(list(directory.iterdir()))

    def test_tampered_schema_is_not_interpreted_as_commands_or_success(self):
        execution.plan(self.root, "inspect_status")
        path = self.root / execution.STATE
        record = json.loads(path.read_text(encoding="utf-8"))
        for mutate in (lambda value: value["continuation"].update(next_action="cmd /c do-anything"),
                       lambda value: value.update(command="cmd /c do-anything"),
                       lambda value: value["continuation"]["binding"].update(source_sha256="wrong")):
            invalid = deepcopy(record)
            mutate(invalid)
            path.write_text(json.dumps(invalid), encoding="utf-8")
            before = self.snapshot()
            with self.assertRaises(ValueError):
                execution.inspect_execution(self.root)
            self.assertEqual(before, self.snapshot())

    def test_denied_ledger_is_not_reported_as_missing(self):
        original = Path.lstat

        def denied(path, *args, **kwargs):
            if path.name == "execution.json":
                raise PermissionError("Explicit local metadata read denial")
            return original(path, *args, **kwargs)

        before = self.snapshot()
        with patch.object(Path, "lstat", denied):
            code, out, error = self.invoke("status", "--compact", "--project", str(self.root))
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")
        self.assertIn("Explicit local metadata read denial", error)
        self.assertEqual(before, self.snapshot())

    def test_compact_bounds_preserve_full_blocker_and_refuse_overflow(self):
        blocker = "Unresolved mechanical force path. " + "x" * 1100
        execution.plan(self.root, "inspect_status", blocker=blocker)
        before = self.snapshot()
        code, out, error = self.invoke("status", "--compact", "--project", str(self.root))
        self.assertEqual(code, 0, error)
        self.assertLessEqual(len(out), 4000)
        self.assertEqual(json.loads(out)["execution"]["blocker"], blocker)
        self.assertEqual(before, self.snapshot())
        with self.assertRaisesRegex(ValueError, "nothing truncated"):
            execution.compact_json({"blocker": "x" * 4000})
        with self.assertRaises(ValueError):
            execution.plan(self.root, "inspect_status", blocker="x" * 1201)
        self.assertEqual(before, self.snapshot())
        (self.root / "long.md").write_text("x" * 5000, encoding="utf-8")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "nothing truncated"):
            execution.document(self.root, "long.md", start=1, end=1, record=True)
        self.assertEqual(before, self.snapshot())

    def test_compact_overflow_emits_no_partial_success_or_truncated_gate(self):
        path = self.root / "design_brief.json"
        brief = json.loads(path.read_text(encoding="utf-8"))
        brief["decisions"] = {"bore": {"status": "awaiting_choice", "blocks_modeling": True,
                                       "selected_option": None, "source": "Full unresolved intent " * 250}}
        path.write_text(json.dumps(brief), encoding="utf-8")
        before = self.snapshot()
        code, out, error = self.invoke("status", "--compact", "--project", str(self.root))
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")
        self.assertIn("nothing truncated", json.loads(error)["error"]["message"])
        code, out, error = self.invoke("status", "--json", "--project", str(self.root))
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(out)["recorded_gates"]["blocking_decisions"][0]["source"],
                         brief["decisions"]["bore"]["source"])
        self.assertEqual(before, self.snapshot())

    def test_write_conflict_preserves_both_existing_state_and_other_writer_lock(self):
        execution.plan(self.root, "inspect_status")
        state, old = execution._load(self.root)
        execution.plan(self.root, "inspect_environment")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "concurrently"):
            execution._save(self.root, state, old)
        self.assertEqual(before, self.snapshot())
        lock = self.root / ".cadkit-local" / "execution.lock"
        lock.write_text("Another explicit writer owns this lock", encoding="utf-8")
        before = self.snapshot()
        with self.assertRaises(FileExistsError):
            execution.plan(self.root, "inspect_status")
        self.assertEqual(before, self.snapshot())

    def test_relocated_runtime_works_without_site_packages_and_inspection_writes_nothing(self):
        shutil.copytree(FOUNDATION / "cadkit", self.root / "cadkit",
                        ignore=shutil.ignore_patterns("__pycache__"))
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        before = self.snapshot()
        command = [sys.executable, "-B", "-S", "-m", "cadkit"]
        result = subprocess.run(command + ["status", "--compact"], cwd=self.root, env=environment,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLessEqual(len(result.stdout), 2000)
        self.assertEqual(before, self.snapshot())
        result = subprocess.run(command + ["execution", "plan", "--next", "inspect_environment"],
                                cwd=self.root, env=environment, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        relocated = self.root.with_name("relocated")
        self.root.rename(relocated)
        self.root = relocated
        before = self.snapshot()
        result = subprocess.run(command + ["status", "--compact"], cwd=self.root, env=environment,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["execution"]["status"], "stale")
        self.assertIn("project_changed", json.loads(result.stdout)["execution"]["reasons"])
        self.assertEqual(before, self.snapshot())

    def test_present_metadata_inspection_has_no_writes_processes_or_geometry_imports(self):
        shutil.copytree(FOUNDATION / "cadkit", self.root / "cadkit",
                        ignore=shutil.ignore_patterns("__pycache__"))
        execution.plan(self.root, "inspect_status")
        code = """
import builtins, runpy, sys
original = builtins.__import__
def guarded(name, *args, **kwargs):
    if name.split('.')[0] in ('model', 'checks', 'numpy', 'trimesh', 'manifold3d', 'playwright'):
        raise AssertionError('Executed import: ' + name)
    return original(name, *args, **kwargs)
builtins.__import__ = guarded
def audit(event, args):
    if event in ('subprocess.Popen', 'os.system', 'os.startfile', 'os.mkdir', 'os.remove',
                 'os.rename', 'socket.connect', 'socket.bind'):
        raise AssertionError('Side effect: ' + event)
    if event == 'open' and (isinstance(args[1], str) and any(x in args[1] for x in 'wax+')
                            or args[2] & (1 | 2 | 64 | 512 | 1024)):
        raise AssertionError('Write: ' + str(args[0]))
sys.addaudithook(audit)
sys.argv = ['cadkit', *sys.argv[1:]]
runpy.run_module('cadkit', run_name='__main__')
"""
        before = self.snapshot()
        for args in (["status", "--compact"], ["execution", "show", "--full", "--json"]):
            result = subprocess.run([sys.executable, "-B", "-S", "-c", code, *args],
                                    cwd=self.root, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], "ok" if args[0] == "status" else "stale")
            self.assertEqual(before, self.snapshot())


def stat_reparse_point():
    return getattr(execution.stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


if __name__ == "__main__":
    unittest.main()
