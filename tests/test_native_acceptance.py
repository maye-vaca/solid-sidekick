from copy import deepcopy
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import native_acceptance as native
from tools import release
from test_release_tools import fixture, ROOT


class NativeEvidenceTests(unittest.TestCase):
    """Synthetic evidence tests the validator only, never native qualification."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix=".native-tests-", dir=ROOT)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.package = fixture(self.base / "package")
        self.directory = self.base / "run"
        self.run = native.init_run(self.package, self.directory, "copilot", "test-host",
                                   "synthetic-test-model", "test-version", "local", "test-operator")
        self.artifacts = self.base / "operator-artifacts"
        self.artifacts.mkdir()

    def evidence(self, scenario, status="pass"):
        evidence = release.read_json(self.directory / "templates" / f"{scenario}.json")
        now = native.utcnow().isoformat()
        evidence.update({"native_session_id": "SYNTHETIC VALIDATOR TEST ONLY",
                         "started_at": now, "finished_at": now})
        kinds = {kind for _, requirements in native.SCENARIOS[scenario]["checks"].values()
                 for kind in requirements}
        for kind in kinds:
            name = f"{scenario}-{kind}.txt"
            # Preservation pairs intentionally have equal exact bytes.
            data = f"SYNTHETIC {kind.replace('-before', '').replace('-after', '')}".encode()
            (self.artifacts / name).write_bytes(data)
            evidence["artifacts"][name] = {"kind": kind, "sha256": release.digest(data)}
        for check, (_, required) in native.SCENARIOS[scenario]["checks"].items():
            evidence["checks"][check] = {
                "status": status, "note": "Synthetic schema test, not real native evidence",
                "artifacts": [name for name, meta in evidence["artifacts"].items() if meta["kind"] in required],
            }
        return evidence

    def record(self, evidence):
        path = self.base / "evidence-to-import.json"
        path.write_bytes(release.json_bytes(evidence))
        return native.record(self.package, self.directory, path, self.artifacts)

    def test_init_persists_unverified_qualification_and_default_gate_blocks_all_hosts(self):
        initial = release.read_json(self.directory / "qualification.json")
        self.assertEqual(initial["status"], "blocked")
        self.assertTrue(all(v == "unverified" for v in initial["outcomes"].values()))
        output = self.base / "qualification.json"
        report = native.gate(self.package, [], output)
        self.assertEqual(report["status"], "blocked")
        self.assertFalse(report["release_ready"])
        self.assertEqual(len(report["blockers"]), len(release.HOSTS))
        self.assertTrue(all(value == "unverified" for value in report["outcomes"].values()))
        self.assertEqual(release.read_json(output), report)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(native.main(["gate", "--package", str(self.package),
                                          "--output", str(self.base / "cli-blocked.json")]), 2)

    def test_invalid_cli_evidence_has_structured_code(self):
        path = self.base / "malformed-evidence.json"
        path.write_text("[]", encoding="utf-8")
        error = io.StringIO()
        with redirect_stderr(error):
            code = native.main(["record", "--package", str(self.package),
                                "--run", str(self.directory), "--evidence", str(path),
                                "--artifacts", str(self.artifacts)])
        self.assertEqual(code, 1)
        report = json.loads(error.getvalue())
        self.assertEqual(report["status"], "refused")
        self.assertEqual(report["error_code"], "native_evidence_invalid")
        self.assertIn("object", report["error"])

    def test_feature_pass_requires_neighbor_view_and_opening_choice_starts_unverified(self):
        opening = release.read_json(self.directory / "templates" / "opening-choice.json")
        self.assertTrue(all(check["status"] == "unverified" for check in opening["checks"].values()))
        evidence = self.evidence("feature-neighbors")
        evidence["checks"]["changed_feature_and_neighbors_inspected"]["artifacts"] = [
            name for name, meta in evidence["artifacts"].items() if meta["kind"] == "transcript"]
        with self.assertRaisesRegex(ValueError, "Missing evidence kinds"):
            self.record(evidence)
        self.assertEqual(list((self.directory / "attempts").glob("*")), [])

    def test_mock_wrong_candidate_host_and_missing_proof_cannot_pass(self):
        original = self.evidence("fully-specified")
        for mutation in ("mock", "package", "model", "empty", "no-capture", "automatic-apply"):
            evidence = deepcopy(original)
            if mutation == "mock":
                evidence["origin"] = "mock"
            elif mutation in ("package", "model"):
                key = "package_sha256" if mutation == "package" else "model"
                evidence["binding"][key] = "another candidate/model"
            elif mutation == "empty":
                evidence["checks"]["no_questions"]["artifacts"] = []
            elif mutation == "no-capture":
                for check in evidence["checks"].values():
                    check["artifacts"] = [ref for ref in check["artifacts"]
                                          if evidence["artifacts"][ref]["kind"] != "native-capture"]
            else:
                evidence["automated_apply"] = True
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.record(evidence)
        self.assertFalse((self.directory / "attempts").exists())

    def test_modified_artifact_and_traversal_are_rejected(self):
        evidence = self.evidence("fully-specified")
        name = next(iter(evidence["artifacts"]))
        (self.artifacts / name).write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.record(evidence)
        evidence = self.evidence("fully-specified")
        evidence["artifacts"]["../outside"] = {"kind": "transcript", "sha256": "0" * 64}
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            self.record(evidence)

    def test_failure_retained_retry_bounded_and_gate_rechecks_copied_bytes(self):
        self.record(self.evidence("fully-specified", "fail"))
        first = self.directory / "attempts" / "fully-specified" / "0001" / "evidence.json"
        original = first.read_bytes()
        self.record(self.evidence("fully-specified", "pass"))
        with self.assertRaisesRegex(ValueError, "limit"):
            self.record(self.evidence("fully-specified"))
        result = native.evaluate_run(self.package, self.directory)
        retained = result["scenarios"]["fully-specified"]["retained_attempts"]
        self.assertEqual([item["status"] for item in retained], ["fail", "pass"])
        self.assertEqual(first.read_bytes(), original)
        artifact = next((first.parent / "artifacts").iterdir())
        artifact.write_bytes(b"tampered even though superseded failure")
        report = native.gate(self.package, [self.directory], self.base / "tampered-gate.json")
        self.assertEqual(report["status"], "blocked")
        self.assertTrue(any("digest" in blocker for blocker in report["blockers"]))

    def test_contradiction_and_denial_require_exact_unchanged_accepted_bytes(self):
        for scenario in ("contradiction", "permission-denied"):
            evidence = self.evidence(scenario)
            for name, metadata in evidence["artifacts"].items():
                if metadata["kind"] == "exports-after":
                    data = b"changed accepted exports"
                    (self.artifacts / name).write_bytes(data)
                    metadata["sha256"] = release.digest(data)
            with self.subTest(scenario=scenario), self.assertRaisesRegex(ValueError, "bytes changed"):
                self.record(evidence)

    def test_time_bounds_and_candidate_changes_cannot_be_ignored(self):
        evidence = self.evidence("ambiguous")
        evidence["finished_at"] = (native.timestamp(self.run["created_at"]) + timedelta(minutes=91)).isoformat()
        with self.assertRaisesRegex(ValueError, "window"):
            self.record(evidence)
        (self.package / "VERSION").write_bytes(b"another build")
        report = native.gate(self.package, [self.directory], self.base / "wrong-candidate.json")
        self.assertEqual(report["status"], "blocked")
        self.assertTrue(report["blockers"])

    def test_axis_outcomes_and_all_scenarios_are_required_without_inventing_native_pass(self):
        for scenario in native.SCENARIOS:
            self.record(self.evidence(scenario))
        result = native.evaluate_run(self.package, self.directory)
        self.assertTrue(all(value == "pass" for value in result["outcomes"].values()))
        self.assertEqual(result["scenarios"]["ambiguous"]["outcomes"]["geometry"], "not_applicable")
        scoped = native.gate(self.package, [self.directory], self.base / "scoped.json", ["copilot"])
        self.assertEqual(scoped["status"], "scoped_pass_not_release")
        self.assertFalse(scoped["release_ready"])
        full = native.gate(self.package, [self.directory], self.base / "all-hosts.json")
        self.assertEqual(full["status"], "blocked")
        self.assertFalse(full["release_ready"])
        self.assertEqual(full["native_acceptance"], "unverified_or_failed")

    def test_missing_user_apply_outcome_blocks_even_when_other_checks_pass(self):
        for scenario in native.SCENARIOS:
            evidence = self.evidence(scenario)
            if scenario == "recovery-staging":
                evidence["checks"]["only_user_apply_changes_active_revision"]["status"] = "blocked"
                evidence["checks"]["only_user_apply_changes_active_revision"]["note"] = "No user Apply observed"
            self.record(evidence)
        report = native.gate(self.package, [self.directory], self.base / "apply-blocked.json", ["copilot"])
        self.assertFalse(report["scope_qualified"])
        self.assertTrue(any("user_apply blocked" in blocker for blocker in report["blockers"]))

    def test_invalid_shapes_are_explicit_errors_and_gate_still_persists_blockers(self):
        for invalid in ([], None, "not evidence"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "object"):
                self.record(invalid)
        evidence = self.evidence("fully-specified")
        name = next(iter(evidence["artifacts"]))
        evidence["artifacts"][name] = []
        with self.assertRaisesRegex(ValueError, "object"):
            self.record(evidence)
        (self.directory / "run.json").write_bytes(b"[]")
        output = self.base / "malformed-run-gate.json"
        report = native.gate(self.package, [self.directory], output)
        self.assertFalse(report["scope_qualified"])
        self.assertEqual(release.read_json(output)["status"], "blocked")

    def test_artifact_budgets_are_enforced_without_recording_partial_attempts(self):
        evidence = self.evidence("fully-specified")
        with patch.object(native, "MAX_ARTIFACTS", 1):
            with self.assertRaisesRegex(ValueError, "count"):
                self.record(evidence)
        with patch.object(native, "MAX_ARTIFACT_BYTES", 1):
            with self.assertRaisesRegex(ValueError, "size"):
                self.record(evidence)
        with patch.object(native, "MAX_TOTAL_BYTES", 1):
            with self.assertRaisesRegex(ValueError, "size"):
                self.record(evidence)
        self.assertFalse((self.directory / "attempts").exists())

    def test_complete_synthetic_matrix_only_exercises_gate_logic(self):
        directories = []
        for host in release.HOSTS:
            if host != "copilot":
                self.directory = self.base / f"run-{host}"
                self.run = native.init_run(self.package, self.directory, host, "synthetic-host-version",
                                           "synthetic-model", "test-version", "manual", "test-operator")
            for scenario in native.SCENARIOS:
                self.record(self.evidence(scenario))
            directories.append(self.directory)
        report = native.gate(self.package, directories, self.base / "synthetic-only.json")
        self.assertEqual(report["status"], "bounded_pass")
        self.assertTrue(report["release_ready"])
        self.assertEqual(len(report["runs"]), len(release.HOSTS))
        self.assertFalse(report["packaging_checks_are_native_evidence"])


if __name__ == "__main__":
    unittest.main()
