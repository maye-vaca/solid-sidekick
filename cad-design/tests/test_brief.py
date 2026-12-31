from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "foundation"))
import new_project
from cadkit.brief import inspect_brief
from cadkit.revision import advance_revision, make_snapshot, validate_brief


class BriefTests(unittest.TestCase):
    def project(self, directory):
        return new_project.create_project(Path(directory) / "design")

    def write_brief(self, root, brief):
        path = root / "design_brief.json"
        path.write_text(json.dumps(brief), encoding="utf-8")
        return path

    def cli(self, path, *args):
        return subprocess.run(
            [sys.executable, "-B", "-S", "-m", "cadkit", "brief", "--brief", str(path),
             "--json", *args],
            env={**os.environ, "PYTHONPATH": str(ROOT / "scripts" / "foundation")},
            capture_output=True, text=True, timeout=30, cwd=path.parent,
        )

    def test_scaffold_command_is_dependency_free_read_only_and_copied(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root = self.project(directory)
            path = root / "design_brief.json"
            before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            result = self.cli(path, "--static")
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["status"], "passed")
            self.assertTrue(report["modeling_ready"])
            self.assertEqual(report["static_advisories"], [])
            self.assertEqual(before, {p.relative_to(root): p.read_bytes()
                                      for p in root.rglob("*") if p.is_file()})
            copied = subprocess.run(
                [sys.executable, "-B", "-S", "-m", "cadkit", "brief", "--json"],
                cwd=root, env={**os.environ, "PYTHONPATH": ""}, capture_output=True,
                text=True, timeout=30)
            self.assertEqual(copied.returncode, 0, copied.stderr)

    def test_malformed_decision_and_schema_fail_before_source_read(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root = self.project(directory)
            source = json.loads((root / "design_brief.json").read_text())
            source["decisions"]["layout"] = {
                "status": "selected", "blocks_modeling": True,
                "selected": "A-frame", "source": "Recorded choice",
            }
            result = self.cli(self.write_brief(root, source), "--static")
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            error = json.loads(result.stderr)["error"]
            self.assertEqual(error["code"], "brief_invalid")
            self.assertIn("selected_option", error["message"])
            source["decisions"] = {}
            for version in (True, "1", 2):
                source["schema_version"] = version
                result = self.cli(self.write_brief(root, source))
                self.assertEqual(result.returncode, 1)
                self.assertIn("schema_version", json.loads(result.stderr)["error"]["message"])

    def test_estimated_range_existing_reference_derived_signed_and_angles_remain_valid(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root = self.project(directory)
            brief = json.loads((root / "design_brief.json").read_text())
            brief["dimensions"] = {
                "presenter_height": {"value": 50, "range": [48, 52], "unit": "mm",
                                     "status": "estimated", "source": "User said roughly 50 mm",
                                     "source_event_ids": ["sizing-message"]},
                "audience_height": {"value": 100 / 3, "unit": "mm", "status": "estimated",
                                    "source": "User said roughly two thirds",
                                    "derivation": "presenter_height * 2 / 3"},
                "table_height": {"value": 22.5, "range": [20, 25], "unit": "mm",
                                 "status": "assumed", "source": "User proposed 20-25 mm",
                                 "derivation": "Chosen nominal midpoint; not measured"},
                "table_center_y": {"value": -16, "unit": "mm", "status": "assumed",
                                   "source": "Proposed signed placement"},
                "table_arc_degrees": {"value": 90, "unit": "deg", "status": "assumed",
                                      "source": "Proposed arc"},
            }
            brief["revision"]["dependencies"] = {}
            brief["deliverable"]["objects"] = {
                "figurines": {"role": "existing_reference", "source": "User already owns figurines"},
                "table": {"role": "manufacture", "source": "Requested accessory"},
            }
            path = self.write_brief(root, brief)
            report = inspect_brief(path)
            self.assertEqual(report["status"], "passed")
            self.assertEqual(json.loads(path.read_text()), brief)
            changed = deepcopy(brief["deliverable"])
            changed["objects"]["table"]["source"] = "Updated explicit scope source"
            revised = advance_revision(brief, "scope-02", "Clarify scope",
                                       brief_updates={"deliverable": changed})
            self.assertNotEqual(make_snapshot(brief)["identity"]["brief_sha256"],
                                make_snapshot(revised)["identity"]["brief_sha256"])
            self.assertEqual(revised["dimensions"], brief["dimensions"])
            self.assertEqual(revised["deliverable"]["objects"]["figurines"],
                             brief["deliverable"]["objects"]["figurines"])
            with self.assertRaisesRegex(ValueError, "preserved"):
                advance_revision(brief, "bad", "Cannot change preserved scope",
                                 brief_updates={"deliverable": changed}, preserve=["deliverable"])

    def test_wrong_build_signature_stale_checks_and_dimension_mismatch_without_execution(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root = self.project(directory)
            brief = json.loads((root / "design_brief.json").read_text())
            brief["dimensions"] = {"height": {"value": 50, "unit": "mm", "status": "estimated",
                                             "source": "Approximate user sizing"}}
            brief["revision"]["dependencies"] = {}
            path = self.write_brief(root, brief)
            (root / "model.py").write_text(
                "raise RuntimeError('must never execute')\n"
                "from dataclasses import dataclass\n"
                "@dataclass\nclass Dimensions:\n    height: float\n    extra: float\n"
                "def build(d):\n    raise RuntimeError('must never execute')\n",
                encoding="utf-8")
            result = self.cli(path, "--static")
            self.assertEqual(result.returncode, 1, result.stderr)
            report = json.loads(result.stdout)
            self.assertTrue(report["brief_valid"])
            self.assertTrue(report["modeling_ready"])
            self.assertEqual(report["status"], "attention_required")
            findings = {item["code"]: item for item in report["static_advisories"]}
            self.assertEqual(set(findings), {"build_signature", "dimension_names", "stale_riser_checks"})
            self.assertTrue(all(item["advisory"] for item in findings.values()))
            self.assertIn("extra", findings["dimension_names"]["message"])
            self.assertFalse((root / "output").exists())

    def test_blocking_choice_and_optional_metadata_validation(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root = self.project(directory)
            brief = json.loads((root / "design_brief.json").read_text())
            brief["decisions"]["mount"] = {
                "status": "awaiting_choice", "blocks_modeling": True,
                "selected_option": None, "source": "Unanswered mount choice",
            }
            report = inspect_brief(self.write_brief(root, brief))
            self.assertEqual(report["status"], "blocked")
            self.assertTrue(report["brief_valid"])
            self.assertFalse(report["modeling_ready"])
            for value in ([-1, True], [0, 100], [130, 140], [130, 100], [0, float("inf")]):
                invalid = deepcopy(brief)
                invalid["dimensions"]["width"]["range"] = value
                with self.subTest(value=value), self.assertRaisesRegex(ValueError, "range"):
                    validate_brief(invalid)
            invalid = deepcopy(brief)
            invalid["deliverable"]["objects"] = {"figurines": {"role": "existing_reference", "source": ""}}
            with self.assertRaisesRegex(ValueError, "source"):
                validate_brief(invalid)
            del brief["revision"]
            self.assertIsNone(validate_brief(brief))

    def test_angle_unit_is_advisory_not_a_blanket_positive_dimension_rule(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            root = self.project(directory)
            brief = json.loads((root / "design_brief.json").read_text())
            brief["dimensions"]["table_arc_degrees"] = {
                "value": -90, "unit": "mm", "status": "assumed", "source": "Proposed angle"}
            findings = inspect_brief(self.write_brief(root, brief), static=True)["static_advisories"]
            self.assertEqual([item["code"] for item in findings], ["dimension_names", "angle_unit"])
            brief["dimensions"]["table_arc_degrees"]["unit"] = "deg"
            findings = inspect_brief(self.write_brief(root, brief), static=True)["static_advisories"]
            self.assertNotIn("angle_unit", [item["code"] for item in findings])
