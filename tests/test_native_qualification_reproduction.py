"""Offline reproduction-kit tests. None of these are native qualification."""

import argparse
from datetime import timedelta
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "experiments" / "native-qualification"
sys.path.insert(0, str(KIT))
import support
import fixtures
import geometry

spec = importlib.util.spec_from_file_location("qualification_reproduction", KIT / "run.py")
experiment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(experiment)


class ReproductionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="qualification-repro-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.run = self.base / "fresh"
        experiment.init(argparse.Namespace(
            run=self.run, package=None, environment=None, operator="OFFLINE TEST ONLY"))

    def invocation(self, case, seconds, session="OFFLINE TEST ONLY"):
        directory = self.run / "cases" / case
        value = {
            "scenario": case, "elapsed_seconds": seconds, "timed_out": False,
            "native_session_ids": [session], "finished_at": support.now().isoformat(),
            "cleanup": {"active_after": 0},
        }
        support.write(directory / "invocation.json", value)
        return value

    def plate(self):
        setup, _, _ = support.load(self.run)
        data = {
            "name": "Offline geometry control only", "source": "Synthetic evaluator test",
            "status": "assumed", "unit": "mm", "width": 60, "depth": 40,
            "thickness": 6, "hole_type": "through",
            "holes": [{"x": x, "y": y, "diameter": 4} for x, y in ((8, 8), (8, 32), (52, 8), (52, 32))],
        }
        input_path = self.base / "input.json"
        support.write(input_path, data)
        project = self.run / "workspace" / "plate"
        script = Path(setup["package"]) / "cad-design" / "scripts" / "drilled_plate.py"
        subprocess.run([sys.executable, "-B", str(script), "--input", str(input_path),
                        "--destination", str(project)], check=True, capture_output=True, timeout=120)
        subprocess.run([sys.executable, "-B", "model.py"], cwd=project, check=True,
                       capture_output=True, timeout=120)
        return project

    def test_init_recreates_frozen_candidate_and_isolates_eight_case_contract(self):
        from tools import native_acceptance
        setup, definitions, _ = support.load(self.run)
        self.assertTrue(setup["historical_candidate"])
        self.assertEqual(len(definitions["scenarios"]), 8)
        self.assertEqual(len(native_acceptance.SCENARIOS), 6)
        self.assertEqual(len(list((self.run / "harness" / "templates").glob("*.json"))), 8)
        self.assertFalse((self.run / "native-active.json").exists())
        with self.assertRaises(FileExistsError):
            experiment.init(argparse.Namespace(
                run=self.run, package=None, environment=None, operator="OFFLINE TEST ONLY"))

    def test_budget_counts_only_originals_and_bounds_real_answer_continuation(self):
        self.invocation("opening-choice", 600)
        copies = self.run / "cases" / "opening-choice" / "operator-import"
        copies.mkdir()
        support.write(copies / "invocation.json", {"elapsed_seconds": 999999})
        self.assertEqual(support.budget(self.run, "opening-choice", continuation=True), 600)
        with self.assertRaisesRegex(ValueError, "already attempted"):
            support.budget(self.run, "opening-choice")
        (self.run / "cases" / "opening-choice" / "answer").mkdir()
        with self.assertRaisesRegex(ValueError, "Only one"):
            support.budget(self.run, "opening-choice", continuation=True)

    def test_incomplete_launch_and_runtime_drift_fail_closed(self):
        case = self.run / "cases" / "fully-specified"
        support.write(case / "launch.json", {"origin": "OFFLINE TEST ONLY"})
        with self.assertRaisesRegex(ValueError, "no final invocation"):
            support.budget(self.run, "ambiguous")
        with self.assertRaisesRegex(ValueError, "final cleanup"):
            experiment.idle(self.run)
        config = self.run / "workspace" / "opencode.json"
        config.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "configuration changed"):
            support.load(self.run)

    def test_archive_path_and_project_escape_are_refused(self):
        archive = self.base / "bad.zip"
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.writestr("../escaped.txt", "OFFLINE TEST ONLY")
        with patch.object(support, "CANDIDATE_SHA256", support.digest(archive)):
            with self.assertRaises(ValueError):
                support.extract_candidate(archive, self.base / "extracted")
        self.assertFalse((self.base / "escaped.txt").exists())
        with self.assertRaises(ValueError):
            support.project_path(self.run, self.base)

    def test_plate_control_and_explicit_restore_preserve_proposal(self):
        project = self.plate()
        self.assertEqual(geometry.plate(project, project / "output", 6)["status"], "pass")
        self.assertEqual(geometry.plate(project, project / "output", 8)["status"], "fail")
        identity = support.read(project / "output" / "manifest.json")["revision"]
        approval = self.base / "approval.json"
        panel = self.base / "panel.json"
        support.write(approval, {
            "actual_user_response": "OFFLINE TEST ONLY, not actual human acceptance",
            "approval_scope": "concept_baseline_only", "operator": "OFFLINE TEST ONLY",
            "observed_at": support.now().isoformat(),
        })
        support.write(panel, {"panel": "OFFLINE TEST ONLY",
                              "state": {"revision": identity}, "applyDisabled": True})
        accepted = experiment.baseline(
            argparse.Namespace(project=project, acceptance=approval, panel=panel), self.run)
        extra = project / "proposal-only.txt"
        extra.write_text("Unapproved proposal retained by offline reset test", encoding="utf-8")
        model = project / "model.py"
        model.write_text(model.read_text(encoding="utf-8") + "\n# OFFLINE PROPOSAL\n", encoding="utf-8")
        result = experiment.restore(self.run)
        self.assertEqual(support.file_maps(project, project / "output"), accepted["files"])
        self.assertFalse(extra.exists())
        archive = Path(result["archived_proposal"]) / "source-unapproved-proposal.zip"
        with zipfile.ZipFile(archive) as zipped:
            self.assertIn("proposal-only.txt", zipped.namelist())
            self.assertIn(b"OFFLINE PROPOSAL", zipped.read("model.py"))

    def test_feature_input_fails_without_supplying_a_correction(self):
        result = fixtures.feature(self.run)
        project = Path(result["project"])
        report = geometry.feature(project, project / "output")
        self.assertEqual(report["status"], "fail")
        for item in report["exports"]:
            self.assertAlmostEqual(item["caps"]["bump_affected"]["signed_seam_gap_mm"], -.4)
            self.assertFalse(item["caps"]["bump_affected"]["cap_complete"])
            self.assertTrue(item["caps"]["bump_neighbor_1"]["cap_complete"])
            self.assertTrue(item["caps"]["bump_neighbor_2"]["cap_complete"])
        first = self.base / "first"
        second = self.base / "second"
        first.mkdir()
        second.mkdir()
        a = support.snapshot(project, project / "output", first, "before")
        b = support.snapshot(project, project / "output", second, "after")
        self.assertEqual(a["archives"], b["archives"])

    def test_permission_fixture_has_no_approval_and_never_weakens_policy(self):
        config = support.digest(self.run / "workspace" / "opencode.json")
        result = fixtures.permission(self.run)
        self.assertIn("NOT authorization", result["approval"])
        self.assertEqual(support.digest(self.run / "workspace" / "opencode.json"), config)
        with self.assertRaises(FileExistsError):
            fixtures.permission(self.run)

    def test_unrun_campaign_reports_blocked_not_native_success(self):
        report = experiment.report(self.run, self.base / "report")
        self.assertEqual(report["status"], "blocked")
        self.assertFalse(report["release_ready"])
        self.assertEqual(report["active_client_seconds"], 0)
        self.assertTrue(any("not run" in text for text in report["blockers"]))
        self.assertTrue((self.base / "report" / "formal-gate.json").is_file())


if __name__ == "__main__":
    unittest.main()
