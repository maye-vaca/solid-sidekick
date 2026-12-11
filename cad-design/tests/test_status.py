"""Focused read-only diagnostics tests; fixtures do not build geometry."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch
import uuid


ROOT = Path(__file__).resolve().parents[1]
FOUNDATION = ROOT / "scripts" / "foundation"
sys.path.insert(0, str(FOUNDATION))

from cadkit import __main__ as cli
from cadkit.errors import CadkitError
from cadkit.revision import advance_revision, make_snapshot, sha256
from cadkit.status import collect_status


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.project = Path.cwd() / (".status-test-" + uuid.uuid4().hex)
        self.project.mkdir()
        self.addCleanup(shutil.rmtree, self.project)
        self.brief = json.loads((ROOT / "templates" / "design_brief.json").read_text(encoding="utf-8"))
        self.write("design_brief.json", self.brief)
        (self.project / "model.py").write_text("raise RuntimeError('must not import model')\n", encoding="utf-8")
        (self.project / "checks.py").write_text("raise RuntimeError('must not import checks')\n", encoding="utf-8")
        (self.project / "requirements.txt").write_text("fixture\n", encoding="utf-8")

    def write(self, name, data):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def qualified(self):
        snapshot = make_snapshot(self.brief)
        output = self.project / "output"
        self.write(Path("output") / "revision-state.json", snapshot)
        (output / "assembly.glb").write_bytes(b"fixture")
        (output / "viewer.html").write_text("fixture", encoding="utf-8")
        manifest = {"revision": snapshot["identity"], "parts": [], "instances": [],
                    "files_sha256": {name: sha256(output / name) for name in
                                     ("assembly.glb", "viewer.html", "revision-state.json")}}
        self.write(Path("output") / "manifest.json", manifest)
        self.write(Path("output") / "validation.json", {"status": "geometry_passed_browser_not_run",
                                              "revision": snapshot["identity"],
                                              "exports": {"manifest_sha256": sha256(output / "manifest.json")}})
        state = {"schema_version": 1, "revision": snapshot["identity"],
                 "source_binding": {"files": {p.name: sha256(p) for p in self.project.iterdir() if p.is_file()
                                             and (p.suffix == ".py" or p.name == "requirements.txt")},
                                    "python": str(Path(sys.executable).resolve()), "python_version": sys.version,
                                    "packages": {name: "fixture" for name in ("manifold3d", "numpy", "trimesh")}},
                 "manifest_sha256": sha256(output / "manifest.json"),
                 "validation_sha256": sha256(output / "validation.json")}
        self.write(Path("output") / "incremental-state.json", state)
        return snapshot

    def test_initial_status_is_read_only_and_reports_only_recorded_gates(self):
        choice = {"status": "awaiting_choice", "blocks_modeling": True,
                  "selected_option": None, "source": "Fixture unresolved closure"}
        self.brief["decisions"] = {"closure": choice, "colour": dict(choice, blocks_modeling=False)}
        self.write("design_brief.json", self.brief)
        before = {p.relative_to(self.project): (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in self.project.rglob("*") if p.is_file()}
        result = collect_status(self.project)
        after = {p.relative_to(self.project): (p.read_bytes(), p.stat().st_mtime_ns)
                 for p in self.project.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(result["revision"], make_snapshot(self.brief)["identity"])
        self.assertEqual(result["qualification"]["status"], "missing")
        self.assertEqual([x["id"] for x in result["recorded_gates"]["blocking_decisions"]], ["closure"])
        self.assertIn("unrecorded", result["recorded_gates"]["scope"])
        self.assertNotIn("python -m cadkit.incremental qualify", result["next_commands"])
        self.assertIn("only the user", result["review_action"])

    def test_deliverable_gate_and_untracked_are_explicit(self):
        self.brief["deliverable"] = {"status": "awaiting_choice", "target": None,
                                     "outputs": [], "sequence": [], "source": "Fixture scope choice"}
        self.brief.pop("revision")
        self.write("design_brief.json", self.brief)
        result = collect_status(self.project)
        self.assertIsNone(result["revision"])
        self.assertEqual(result["tracking"], "untracked")
        self.assertTrue(result["recorded_gates"]["deliverable_awaiting_choice"])
        self.assertNotIn("python -m cadkit.incremental qualify", result["next_commands"])

    @patch("cadkit.status.version", return_value="fixture")
    def test_current_qualification_and_changed_source_or_brief_are_distinct(self, _version):
        self.qualified()
        result = collect_status(self.project)
        self.assertEqual(result["qualification"]["status"], "current")
        self.assertEqual(result["qualification"]["validation_status"], "geometry_passed_browser_not_run")
        self.assertIn("python -m cadkit.incremental verify", result["next_commands"])
        (self.project / "model.py").write_text("# authorized work in progress\n", encoding="utf-8")
        result = collect_status(self.project)
        self.assertEqual(result["qualification"]["reasons"], ["source_changed"])
        self.assertNotIn("python -m cadkit.incremental qualify", result["next_commands"])
        self.write("design_brief.json", advance_revision(self.brief, "next", "Fixture advance"))
        result = collect_status(self.project)
        self.assertIn("brief_changed", result["qualification"]["reasons"])

    @patch("cadkit.status.version", return_value="fixture")
    def test_corrupt_brief_qualification_and_export_fail_explicitly(self, _version):
        self.qualified()
        state = json.loads((self.project / "output" / "incremental-state.json").read_text())
        malformed = deepcopy(state)
        malformed["source_binding"]["packages"] = []
        self.write(Path("output") / "incremental-state.json", malformed)
        with self.assertRaises(CadkitError) as caught:
            collect_status(self.project)
        self.assertEqual(caught.exception.code, "state_invalid")
        self.write(Path("output") / "incremental-state.json", state)
        (self.project / "output" / "assembly.glb").write_bytes(b"tampered")
        with self.assertRaises(CadkitError):
            collect_status(self.project)
        (self.project / "design_brief.json").write_text("{broken", encoding="utf-8")
        with self.assertRaises(CadkitError) as caught:
            collect_status(self.project)
        self.assertEqual(caught.exception.code, "state_unreadable")

    def test_recorded_failure_is_not_missing_or_qualified(self):
        self.write(Path("output") / "incremental-last.json", {"status": "failed", "error": "Fixture failed checks",
                                                    "revision": make_snapshot(self.brief)["identity"]})
        result = collect_status(self.project)
        self.assertEqual(result["qualification"]["status"], "failed")
        self.assertNotIn("python -m cadkit.incremental qualify", result["next_commands"])
        self.write(Path("output") / "incremental-last.json", {"status": "mystery"})
        with self.assertRaises(CadkitError):
            collect_status(self.project)

    def test_missing_qualification_does_not_hide_corrupt_leftover_records(self):
        for name, value in (("manifest.json", {"revision": None}),
                            ("revision-state.json", {"schema_version": 1}),
                            ("validation.json", {"status": "unknown"}),
                            ("incremental-last.json", {"status": "failed"})):
            with self.subTest(name=name):
                path = self.write(Path("output") / name, value)
                with self.assertRaises(CadkitError):
                    collect_status(self.project)
                path.unlink()

    @patch("cadkit.status.version", return_value="fixture")
    def test_selected_project_and_custom_output_are_preserved_in_next_commands(self, _version):
        self.qualified()
        custom_output = self.project / "custom exports"
        (self.project / "output").rename(custom_output)
        result = collect_status(self.project, Path("custom exports"))
        self.assertNotEqual(self.project.resolve(), Path.cwd().resolve())
        self.assertEqual(result["command_cwd"], str(self.project.resolve()))
        self.assertEqual(result["qualification"]["status"], "current")
        suffix = " " + subprocess.list2cmdline(["--output", str(custom_output.resolve())])
        self.assertIn("python -m cadkit.incremental verify" + suffix, result["next_commands"])
        self.assertIn("python -m cadkit status --json" + suffix, result["next_commands"])
        result = collect_status(self.project, Path("new exports"))
        suffix = " " + subprocess.list2cmdline(["--output", str((self.project / "new exports").resolve())])
        self.assertIn("python -m cadkit.incremental qualify" + suffix, result["next_commands"])

    def test_cli_json_errors_and_success_have_separate_channels(self):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(["status", "--json", "--project", str(self.project)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout.getvalue())["status"], "ok")
        self.assertEqual(stderr.getvalue(), "")
        for args, expected in ((["status", "--json", "--unsupported"], "invalid_arguments"),
                               (["unsupported", "--json"], "unknown_command")):
            with self.subTest(args=args):
                stdout, stderr = StringIO(), StringIO()
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    code = cli.main(args)
                self.assertEqual(code, 2)
                self.assertEqual(stdout.getvalue(), "")
                self.assertEqual(json.loads(stderr.getvalue())["error"]["code"], expected)

    def test_doctor_dispatch_is_lazy_and_passes_arguments(self):
        with patch("cadkit.__main__.importlib.import_module") as load:
            load.return_value.main.return_value = 7
            self.assertEqual(cli.main(["doctor", "--json"]), 7)
            load.assert_called_once_with(".doctor", "cadkit")
            load.return_value.main.assert_called_once_with(["--json"])

    def test_cli_works_without_geometry_packages_and_does_not_create_cache_files(self):
        environment = dict(os.environ, PYTHONPATH=str(FOUNDATION), PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([sys.executable, "-S", "-m", "cadkit", "status", "--json"],
                                cwd=self.project, env=environment, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["tracking"], "tracked")
        self.assertFalse(any(self.project.rglob("__pycache__")))


if __name__ == "__main__":
    unittest.main()
