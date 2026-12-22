"""Doctor checks must work even when the geometry stack cannot be imported."""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
FOUNDATION = ROOT / "scripts" / "foundation"
MODULE = FOUNDATION / "cadkit" / "doctor.py"
SPEC = importlib.util.spec_from_file_location("cadkit_doctor_test", MODULE)
doctor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(doctor)


class DoctorTests(unittest.TestCase):
    def available(self):
        versions = {"manifold3d": "3.5.4", "numpy": "2.5.2", "trimesh": "5.2.0",
                    "playwright": "1.65.2"}
        stack = contextlib.ExitStack()
        stack.enter_context(patch.dict(os.environ, {}, clear=True))
        stack.enter_context(patch.object(doctor.importlib.metadata, "version",
                                        side_effect=versions.__getitem__))
        stack.enter_context(patch.object(doctor.importlib.util, "find_spec",
                                        side_effect=lambda name: SimpleNamespace(origin=f"/fake/{name}")))
        return stack

    def test_direct_script_is_stdlib_only_and_does_not_import_or_execute_tools(self):
        code = """
import importlib.abc, runpy, sys
class RefuseGeometry(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('cadkit', 'numpy', 'trimesh', 'manifold3d', 'playwright'):
            raise AssertionError('Attempted import: ' + fullname)
sys.meta_path.insert(0, RefuseGeometry())
def audit(event, args):
    if event in ('subprocess.Popen', 'os.system', 'os.startfile', 'os.mkdir', 'os.remove',
                 'os.rename', 'socket.connect', 'socket.bind'):
        raise AssertionError('Side effect: ' + event)
    if event == 'open' and (isinstance(args[1], str) and any(x in args[1] for x in 'wax+')
                            or args[2] & (1 | 2 | 64 | 512 | 1024)):
        raise AssertionError('Write: ' + str(args[0]))
sys.addaudithook(audit)
sys.argv = [sys.argv[1], '--json']
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        result = subprocess.run([sys.executable, "-B", "-S", "-c", code, str(MODULE)],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["read_only"])
        self.assertFalse(report["geometry_smoke"]["executed"])
        self.assertTrue(all(item["status"] in ("missing", "unverified")
                            for item in report["dependencies"].values()))
        self.assertEqual(report["runtime"]["package_directory"], str(MODULE.parent.resolve()))

    def test_available_metadata_does_not_claim_geometry_or_browser_validation(self):
        with self.available():
            report = doctor.diagnose()
        self.assertEqual(report["status"], "ready")
        self.assertTrue(all(item["version_check"] == "within_bounds"
                            for item in report["dependencies"].values()))
        self.assertFalse(report["geometry_smoke"]["executed"])
        self.assertEqual(report["geometry_smoke"]["status"], "unverified")
        self.assertFalse(report["browser"]["launch_verified"])
        self.assertFalse(report["browser"]["automation_available"])
        self.assertEqual(report["browser"]["status"], "not_configured")
        self.assertEqual(report["runtime"]["source_binding"]["packages"]["numpy"], "2.5.2")
        self.assertIn("cadkit/geometry.py", report["runtime"]["source_binding"]["files"])

    def test_module_dispatch_works_without_site_packages(self):
        result = subprocess.run([sys.executable, "-B", "-S", "-m", "cadkit", "doctor", "--json"],
                                cwd=FOUNDATION, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "needs_attention")
        self.assertFalse(report["geometry_smoke"]["executed"])

    def test_missing_metadata_broken_discovery_and_incompatible_versions_are_explicit(self):
        def versions(name):
            if name == "manifold3d":
                raise doctor.importlib.metadata.PackageNotFoundError(name)
            return {"numpy": "1.26.4", "trimesh": "5.2.0", "playwright": "1.65.2"}[name]

        def discover(name):
            if name == "trimesh":
                raise ImportError("broken import path")
            return None

        with self.available(), patch.object(doctor.importlib.metadata, "version", side_effect=versions), \
                patch.object(doctor.importlib.util, "find_spec", side_effect=discover):
            report = doctor.diagnose()
        self.assertEqual(report["status"], "needs_attention")
        self.assertEqual(report["dependencies"]["manifold3d"]["status"], "missing")
        self.assertEqual(report["dependencies"]["numpy"]["version_check"], "outside_bounds")
        self.assertEqual(report["dependencies"]["trimesh"]["status"], "unverified")
        self.assertIn("broken import path", report["dependencies"]["trimesh"]["error"])

    def test_unknown_versions_are_not_claimed_compatible(self):
        for version in ("2.0rc1", "2.5.2+local", "2.0.dev1", "not-a-version"):
            with self.subTest(version=version):
                self.assertEqual(doctor._bounds(version, ">=2,<3"), "unverified")
        self.assertEqual(doctor._bounds("2.0.0", ">=2,<3"), "within_bounds")
        self.assertEqual(doctor._bounds("3", ">=2,<3"), "outside_bounds")
        self.assertEqual(doctor._bounds("2.5", "~=2.0"), "unverified")

    def test_browser_is_resolved_without_launch_and_missing_optional_tools_do_not_fail_core(self):
        with self.available(), patch.object(doctor.shutil, "which", return_value=sys.executable):
            report = doctor.diagnose(browser="test-browser")
        self.assertEqual(report["browser"]["path"], str(Path(sys.executable).resolve()))
        self.assertTrue(report["browser"]["automation_available"])
        self.assertIsNone(report["browser"]["version"])
        self.assertFalse(report["browser"]["launch_verified"])
        with self.available(), patch.object(doctor.shutil, "which", return_value=None):
            report = doctor.diagnose(browser="missing-browser")
        self.assertEqual(report["status"], "ready")
        self.assertEqual(report["browser"]["status"], "missing")
        self.assertFalse(report["browser"]["automation_available"])

    def test_interpreter_mismatch_uses_current_runtime_not_configured_executable(self):
        with self.available(), patch.dict(os.environ, {"CAD_VALIDATION_PYTHON": "absent-python"}), \
                patch.object(doctor.shutil, "which", return_value=None):
            report = doctor.diagnose()
        self.assertEqual(report["status"], "needs_attention")
        self.assertFalse(report["interpreter"]["validation_python_matches"])
        self.assertEqual(report["interpreter"]["executable"], str(Path(sys.executable).resolve()))

    def test_hash_read_failure_is_reported_without_hiding_rest_of_inventory(self):
        original = Path.read_bytes

        def read(path):
            if path.name == "geometry.py":
                raise PermissionError("test denial")
            return original(path)

        with self.available(), patch.object(Path, "read_bytes", read):
            report = doctor.diagnose()
        self.assertEqual(report["status"], "needs_attention")
        self.assertIn("test denial", str(report["runtime"]["source_errors"]))
        self.assertEqual(report["dependencies"]["numpy"]["status"], "available")

    def test_baseline_requires_exact_scope_versions_and_source(self):
        with self.available():
            report = doctor.diagnose()
        interpreter, packages = report["interpreter"], report["dependencies"]
        binding = report["runtime"]["source_binding"]
        baseline = {
            "id": "test-evidence",
            "scope": {key: interpreter[key] for key in
                      ("implementation", "version", "system", "machine", "bits")},
            "packages": {name: packages[name]["version"] for name in doctor.DEPENDENCIES},
            "evidence": {"command": "explicit smoke", "result": "passed",
                         "runtime_files": {"cadkit/geometry.py": binding["files"]["cadkit/geometry.py"]}},
        }
        payload = {"schema_version": 1, "baselines": [baseline]}
        with patch.object(Path, "is_file", return_value=True), \
                patch.object(Path, "read_text", side_effect=lambda **kw: json.dumps(payload)):
            self.assertEqual(doctor._baseline(FOUNDATION, interpreter, packages, binding)["status"], "matched")
            baseline["scope"]["machine"] = "untested-architecture"
            self.assertEqual(doctor._baseline(FOUNDATION, interpreter, packages, binding)["status"], "unverified")
            baseline["scope"]["machine"] = interpreter["machine"]
            baseline["evidence"]["runtime_files"]["cadkit/geometry.py"] = "0" * 64
            self.assertEqual(doctor._baseline(FOUNDATION, interpreter, packages, binding)["status"], "source_changed")
            baseline["evidence"]["result"] = "unverified"
            self.assertEqual(doctor._baseline(FOUNDATION, interpreter, packages, binding)["status"], "unverified")
        for payload in ("[]", "{broken", '{"schema_version": 99}'):
            with self.subTest(payload=payload), patch.object(Path, "is_file", return_value=True), \
                    patch.object(Path, "read_text", return_value=payload):
                self.assertEqual(doctor._baseline(FOUNDATION, interpreter, packages, binding)["status"], "unverified")

    def test_main_json_is_one_report_and_returns_required_issue_exit_code(self):
        output = io.StringIO()
        with self.available(), contextlib.redirect_stdout(output):
            self.assertEqual(doctor.main(["--json"]), 0)
        self.assertEqual(json.loads(output.getvalue())["status"], "ready")
        with self.available(), patch.object(doctor.importlib.util, "find_spec", return_value=None), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(doctor.main(["--json"]), 1)

    def test_compact_retains_metadata_boundaries_and_refuses_issue_overflow(self):
        output = io.StringIO()
        with self.available(), contextlib.redirect_stdout(output):
            self.assertEqual(doctor.main(["--compact"]), 0)
        report = json.loads(output.getvalue())
        self.assertLessEqual(len(output.getvalue()), 2000)
        self.assertTrue(report["metadata_only"])
        self.assertEqual(report["geometry_smoke"]["status"], "unverified")
        self.assertFalse(report["browser"]["launch_verified"])
        with self.available():
            full = doctor.diagnose()
        full["status"] = "needs_attention"
        full["issues"] = ["Unabridged failure evidence " * 300]
        output, error = io.StringIO(), io.StringIO()
        with patch.object(doctor, "diagnose", return_value=full), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            self.assertEqual(doctor.main(["--compact"]), 2)
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(json.loads(error.getvalue())["error"]["code"], "compact_report_too_large")
        self.assertIn("nothing truncated", error.getvalue())
        output = io.StringIO()
        with patch.object(doctor, "diagnose", return_value=full), contextlib.redirect_stdout(output):
            self.assertEqual(doctor.main(["--json"]), 1)
        self.assertEqual(json.loads(output.getvalue())["issues"], full["issues"])

    def test_invalid_json_arguments_use_structured_stderr_without_probing(self):
        output, error = io.StringIO(), io.StringIO()
        with patch.object(doctor, "diagnose") as probe, contextlib.redirect_stdout(output), \
                contextlib.redirect_stderr(error):
            self.assertEqual(doctor.main(["--json", "--install"]), 2)
        probe.assert_not_called()
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(json.loads(error.getvalue())["error"]["code"], "invalid_arguments")


if __name__ == "__main__":
    unittest.main()
