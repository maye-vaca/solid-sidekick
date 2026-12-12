from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "foundation"))
import new_project
from cadkit.fit import read_trials, record_trial
from cadkit.revision import advance_revision, make_snapshot, sha256


def observation(trial_id="nut-01"):
    return {
        "id": trial_id,
        "printer": "Fictional printer A, 0.4 mm nozzle",
        "process": "FFF, 0.2 mm layers; other settings not recorded",
        "material": "PLA, fictional spool A",
        "orientation": "Thread axis +Z, opening on bed",
        "interface": "Nut internal thread against the same trial bolt",
        "source": "Fictional operator bench note, not a physical qualification",
        "observed_fit": "Starts by hand; binds after two turns",
        "measurements": [
            {"name": "engagement", "value": 2, "unit": "turn",
             "source": "Fictional operator counted turns"},
        ],
    }


def tracked_export(project):
    brief = json.loads((ROOT / "templates" / "design_brief.json").read_text(encoding="utf-8"))
    (project / "design_brief.json").write_text(json.dumps(brief), encoding="utf-8")
    (project / "model.py").write_text("# Preserved source fixture\n", encoding="utf-8")
    output = project / "output"
    (output / "parts").mkdir(parents=True)
    (output / "assembled").mkdir()
    snapshot = make_snapshot(brief)
    # Hash-consistency fixtures, not a geometric or physical validation.
    files = {
        "assembly.glb": b"fixture glb",
        "viewer.html": b"fixture viewer",
        "parts/nut.stl": b"fixture local mesh",
        "assembled/nut.stl": b"fixture placed mesh",
        "revision-state.json": json.dumps(snapshot).encode("utf-8"),
    }
    for name, content in files.items():
        (output / name).write_bytes(content)
    manifest = {
        "revision": snapshot["identity"],
        "parts": [{"id": "nut", "stl": "parts/nut.stl"}],
        "instances": [{"id": "nut", "stl": "assembled/nut.stl"}],
        "files_sha256": {name: sha256(output / name) for name in files},
    }
    (output / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return brief, output


def contents(project):
    return {path.relative_to(project).as_posix(): path.read_bytes()
            for path in project.rglob("*")
            if path.is_file() and ".cadkit-local" not in path.relative_to(project).parts}


class FitTests(unittest.TestCase):
    def test_record_binds_exact_tested_export_without_touching_design_or_trial_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            brief, output = tracked_export(project)
            trial = observation()
            original = deepcopy(trial)
            before = contents(project)
            record = record_trial(project, trial)
            self.assertEqual(contents(project), before)
            self.assertEqual(trial, original)
            self.assertEqual(record["trial"], original)
            self.assertEqual(record["kind"], "empirical_fit_observation")
            self.assertEqual(record["evidence"]["revision"], make_snapshot(brief)["identity"])
            self.assertEqual(record["evidence"]["manifest_sha256"], sha256(output / "manifest.json"))
            self.assertEqual(record["evidence"]["files_sha256"]["parts/nut.stl"],
                             sha256(output / "parts" / "nut.stl"))
            self.assertEqual(read_trials(project), [record])

    def test_historical_trial_does_not_bind_to_current_brief_or_require_retained_output_to_read(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            tested, output = tracked_export(project)
            historical = project / "tested-01"
            output.rename(historical)
            current = advance_revision(tested, "design-02", "Explicit sourced adjustment",
                                       updates={"width": dict(tested["dimensions"]["width"], value=130,
                                                              source="Fictional trial-informed decision")})
            (project / "design_brief.json").write_text(json.dumps(current), encoding="utf-8")
            before = contents(project)
            first = record_trial(project, observation(), output="tested-01")
            self.assertEqual(contents(project), before)
            self.assertEqual(first["evidence"]["revision"], make_snapshot(tested)["identity"])
            self.assertNotEqual(first["evidence"]["revision"], make_snapshot(current)["identity"])
            shutil.rmtree(historical)
            self.assertEqual(read_trials(project), [first])

    def test_duplicate_id_cannot_overwrite_and_later_trials_preserve_earlier_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            tracked_export(project)
            record_trial(project, observation())
            directory = project / ".cadkit-local" / "fit-trials"
            path = next(directory.glob("*.json"))
            before = path.read_bytes()
            changed = observation("NUT-01")
            changed["observed_fit"] = "Different report must not overwrite"
            with self.assertRaises(FileExistsError):
                record_trial(project, changed)
            record_trial(project, observation("nut-02"))
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(len(read_trials(project)), 2)

    def test_invalid_observations_do_not_create_log_or_touch_design(self):
        invalid = []
        for field in ("printer", "process", "material", "orientation", "interface", "source", "observed_fit"):
            trial = observation()
            trial[field] = " "
            invalid.append(trial)
        for value in (True, float("nan"), float("inf"), "2"):
            trial = observation()
            trial["measurements"][0]["value"] = value
            invalid.append(trial)
        for field in ("name", "unit", "source"):
            trial = observation()
            del trial["measurements"][0][field]
            invalid.append(trial)
        for trial_id in ("../escape", "bad/name", "bad\\name", "trailing.", "x" * 81):
            invalid.append(observation(trial_id))
        invalid.extend([
            dict(observation(), dimensions={"gap": 1}),
            dict(observation(), status="confirmed"),
            dict(observation(), measurements={}),
            dict(observation(), measurements=observation()["measurements"] * 2),
        ])
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            tracked_export(project)
            before = contents(project)
            for trial in invalid:
                with self.subTest(trial=trial), self.assertRaises(ValueError):
                    record_trial(project, trial)
                self.assertFalse((project / ".cadkit-local").exists())
                self.assertEqual(contents(project), before)

    def test_tampered_or_untracked_exports_are_rejected_without_writes(self):
        for defect in ("mesh", "brief_hash", "manifest_identity", "untracked"):
            with self.subTest(defect=defect), tempfile.TemporaryDirectory() as temporary:
                project = Path(temporary)
                _, output = tracked_export(project)
                if defect == "mesh":
                    (output / "parts" / "nut.stl").write_bytes(b"changed")
                elif defect == "brief_hash":
                    path = output / "revision-state.json"
                    snapshot = json.loads(path.read_text())
                    snapshot["brief"]["intent"] = "Changed tested brief"
                    path.write_text(json.dumps(snapshot))
                else:
                    path = output / "manifest.json"
                    manifest = json.loads(path.read_text())
                    manifest["revision"] = None if defect == "untracked" else {}
                    path.write_text(json.dumps(manifest))
                before = contents(project)
                with self.assertRaises(ValueError):
                    record_trial(project, observation())
                self.assertFalse((project / ".cadkit-local").exists())
                self.assertEqual(contents(project), before)

    def test_corrupt_prior_record_blocks_append_instead_of_hiding_history(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            tracked_export(project)
            record_trial(project, observation())
            directory = project / ".cadkit-local" / "fit-trials"
            path = next(directory.glob("*.json"))
            path.write_text('{"schema_version": 1}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "schema"):
                record_trial(project, observation("nut-02"))
            self.assertEqual(len(list(directory.glob("*.json"))), 1)

    def test_log_cannot_be_inside_tested_generated_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            _, output = tracked_export(project)
            with self.assertRaisesRegex(ValueError, "outside generated output"):
                record_trial(output, observation(), output=output)
            self.assertFalse((output / ".cadkit-local").exists())

    def test_scaffold_cli_works_without_geometry_dependencies_and_git_ignores_log(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = new_project.create_project(root / "design")
            tracked_export(project)
            trial_path = root / "trial.json"
            trial_path.write_text(json.dumps(observation()), encoding="utf-8")
            before = contents(project)
            command = [sys.executable, "-S", "-m", "cadkit", "fit"]
            environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
            result = subprocess.run(
                [*command, "record", str(trial_path), "--project", str(project)],
                cwd=project, env=environment, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            record = json.loads(result.stdout)
            self.assertEqual(contents(project), before)
            listed = subprocess.run(
                [*command, "list"], cwd=project, env=environment,
                capture_output=True, text=True, timeout=30)
            self.assertEqual(listed.returncode, 0, listed.stderr)
            self.assertEqual(json.loads(listed.stdout), [record])
            duplicate = subprocess.run(
                [*command, "record", str(trial_path)], cwd=project, env=environment,
                capture_output=True, text=True, timeout=30)
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertEqual(json.loads(duplicate.stderr)["error"]["code"], "fit_log_failed")
            if shutil.which("git"):
                subprocess.run(["git", "init", "--quiet", str(project)], check=True,
                               capture_output=True, timeout=30)
                ignored = subprocess.run(
                    ["git", "-C", str(project), "check-ignore", "--no-index",
                     ".cadkit-local/fit-trials/trial-nut-01.json"],
                    capture_output=True, text=True, timeout=30)
                self.assertEqual(ignored.returncode, 0, ignored.stderr)


if __name__ == "__main__":
    unittest.main()
