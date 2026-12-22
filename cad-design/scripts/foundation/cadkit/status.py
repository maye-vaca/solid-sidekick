"""Read recorded project state without building, qualifying, staging or applying."""

import argparse
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import re
from subprocess import list2cmdline
import sys

from .errors import CadkitError, emit_error
from .revision import make_snapshot, sha256, validate_snapshot, verify_export


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"), parse_constant=_invalid_constant)
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        return data
    except (OSError, UnicodeError, ValueError) as error:
        raise CadkitError("state_unreadable", f"Cannot read valid state: {path}",
                          details={"path": str(path), "reason": str(error)},
                          remediation="Inspect and restore the recorded evidence; status does not repair it.") from error


def _invalid_constant(value):
    raise ValueError(f"Non-finite JSON value: {value}")


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _last_operation(record):
    status = record.get("status")
    if status not in ("validated", "verified", "failed", "invalidated"):
        raise ValueError("Unsupported last-operation state")
    if status == "invalidated":
        if (not isinstance(record.get("reason"), str) or not record["reason"].strip()
                or not isinstance(record.get("evidence"), list)
                or not all(isinstance(item, str) and item for item in record["evidence"])):
            raise ValueError("Invalidated qualification requires reason and preserved evidence paths")
    else:
        identity = record.get("revision")
        if (not isinstance(identity, dict)
                or set(identity) != {"schema_version", "id", "parent_id", "brief_sha256"}
                or type(identity["schema_version"]) is not int or identity["schema_version"] != 1
                or not isinstance(identity["id"], str) or not identity["id"]
                or not _digest(identity["brief_sha256"])):
            raise ValueError("Last-operation state requires a valid revision identity")
        if status == "failed" and (not isinstance(record.get("error"), str) or not record["error"].strip()):
            raise ValueError("Failed last-operation state requires error evidence")


def _inspect_unqualified(output):
    """Absence of qualification must not hide corrupt leftover state."""
    manifest_path = output / "manifest.json"
    snapshot_path = output / "revision-state.json"
    saved = _read(snapshot_path) if snapshot_path.exists() else None
    if saved is not None:
        validate_snapshot(saved)
    if manifest_path.exists():
        manifest = _read(manifest_path)
        if not isinstance(manifest.get("parts"), list) or not isinstance(manifest.get("instances"), list):
            raise ValueError("Manifest requires part and instance lists")
        verify_export(saved, output)
    report_path = output / "validation.json"
    if report_path.exists():
        report = _read(report_path)
        if report.get("status") not in ("passed", "geometry_passed_browser_not_run", "failed", "blocked"):
            raise ValueError("Unsupported validation status")


def _qualification(state, snapshot, root, output):
    required = {"schema_version", "revision", "source_binding", "manifest_sha256", "validation_sha256"}
    binding = state.get("source_binding")
    if (set(state) != required or type(state["schema_version"]) is not int
            or state["schema_version"] != 1
            or not isinstance(binding, dict)
            or set(binding) != {"files", "python", "python_version", "packages"}
            or not isinstance(binding["files"], dict) or not binding["files"]
            or not all(isinstance(k, str) and _digest(v) for k, v in binding["files"].items())
            or not all(isinstance(binding[k], str) and binding[k] for k in ("python", "python_version"))
            or not isinstance(binding["packages"], dict)
            or set(binding["packages"]) != {"manifold3d", "numpy", "trimesh"}
            or not all(isinstance(v, str) and v for v in binding["packages"].values())
            or not _digest(state["manifest_sha256"]) or not _digest(state["validation_sha256"])):
        raise ValueError("Unsupported or incomplete incremental qualification state")
    # Verify the recorded export's own snapshot, even when the working brief advanced.
    saved = _read(output / "revision-state.json")
    identity = validate_snapshot(saved)
    if state["revision"] != identity:
        raise ValueError("Qualification identity does not match the saved export snapshot")
    # Load JSON explicitly first so malformed records cannot masquerade as stale evidence.
    _read(output / "manifest.json")
    _read(output / "validation.json")
    verify_export(saved, output, require_validation=True)
    if (state["manifest_sha256"] != sha256(output / "manifest.json")
            or state["validation_sha256"] != sha256(output / "validation.json")):
        raise ValueError("Qualification hashes do not match recorded manifest/validation evidence")
    reasons = []
    if snapshot is None or identity != snapshot["identity"]:
        reasons.append("brief_changed")
    # Same file selection and identity fields as incremental.source_binding, without
    # importing its geometry/validation stack or importing installed packages.
    paths = set(root.glob("*.py")) | set((root / "cadkit").rglob("*.py"))
    paths.add(root / "requirements.txt")
    current_files = {p.relative_to(root).as_posix(): sha256(p) for p in sorted(paths) if p.is_file()}
    if binding["files"] != current_files:
        reasons.append("source_changed")
    if (binding["python"] != str(Path(sys.executable).resolve())
            or binding["python_version"] != sys.version):
        reasons.append("python_changed")
    for package, recorded in binding["packages"].items():
        try:
            current = version(package)
        except PackageNotFoundError:
            reasons.append(f"package_unavailable:{package}")
        else:
            if recorded != current:
                reasons.append(f"package_changed:{package}")
    return {"status": "stale" if reasons else "current", "revision": identity, "reasons": reasons,
            "validation_status": _read(output / "validation.json")["status"]}


def collect_status(root=Path("."), output=Path("output")):
    """Return read-only diagnostics; invalid recorded evidence raises CadkitError."""
    root = Path(root).resolve()
    output = Path(output)
    output = output.resolve() if output.is_absolute() else (root / output).resolve()
    brief_path = root / "design_brief.json"
    if not brief_path.is_file():
        raise CadkitError("project_not_found", f"No design_brief.json in {root}",
                          remediation="Run status in an existing CAD project or pass --project.")
    brief = _read(brief_path)
    try:
        snapshot = make_snapshot(brief)
        blocked = [{"id": name, **decision} for name, decision in brief.get("decisions", {}).items()
                   if decision["blocks_modeling"] and decision["status"] == "awaiting_choice"]
        deliverable = brief.get("deliverable")
        deliverable_pending = bool(deliverable and deliverable["status"] == "awaiting_choice")
        qualification = {"status": "missing", "reasons": ["no_incremental_state"]}
        state_path = output / "incremental-state.json"
        last_path = output / "incremental-last.json"
        last = _read(last_path) if last_path.exists() else None
        if last is not None:
            _last_operation(last)
        if state_path.exists():
            qualification = _qualification(_read(state_path), snapshot, root, output)
            if last and last["status"] in ("failed", "invalidated"):
                raise ValueError("Qualification conflicts with failed/invalidated last-operation evidence")
        else:
            _inspect_unqualified(output)
            if last and last["status"] in ("failed", "invalidated"):
                qualification = {"status": last["status"], "reasons": [last.get("reason") or last["error"]],
                                 "last_operation": last}
            elif last:
                raise ValueError("Successful last-operation evidence has no qualification state")
        output_args = ("" if output == (root / "output").resolve()
                       else " " + list2cmdline(["--output", str(output)]))
        commands = ["python -m cadkit status --json" + output_args, "python -m cadkit doctor --json"]
        if snapshot is not None and not blocked and not deliverable_pending:
            if qualification["status"] == "current":
                commands.append("python -m cadkit.incremental verify" + output_args)
            elif qualification["status"] == "missing":
                commands.append("python -m cadkit.incremental qualify" + output_args)
        return {"schema_version": 1, "status": "ok", "project": str(root), "output": str(output),
                "revision": snapshot["identity"] if snapshot else None,
                "tracking": "tracked" if snapshot else "untracked",
                "qualification": qualification,
                "recorded_gates": {"blocking_decisions": blocked,
                                   "deliverable_awaiting_choice": deliverable_pending,
                                   "open_decisions": brief.get("revision", {}).get("open_decisions", []),
                                   "scope": "Recorded choices only; unrecorded language ambiguity is not detected."},
                "command_cwd": str(root), "next_commands": commands,
                "review_action": "No staging or Apply performed; only the user chooses Apply."}
    except CadkitError:
        raise
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise CadkitError("state_invalid", "Recorded project or qualification state is invalid",
                          details={"reason": str(error)},
                          remediation="Inspect the evidence before rebuilding; do not overwrite accepted exports.") from error


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise CadkitError("invalid_arguments", message, exit_code=2,
                          remediation="Use python -m cadkit status --help.")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _Parser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit machine-readable diagnostics")
    parser.add_argument("--compact", action="store_true",
                        help="Bounded read-only continuation including opt-in execution metadata")
    parser.add_argument("--execution", action="store_true",
                        help="Include local execution metadata diagnostics in the full report")
    parser.add_argument("--project", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, default=Path("output"))
    try:
        args = parser.parse_args(argv)
        result = collect_status(args.project, args.output)
        if args.compact or args.execution:
            from .execution import compact_json, inspect_execution
            result["execution"] = inspect_execution(args.project, status=result)
            if args.compact:
                compact = {key: result[key] for key in
                           ("status", "revision", "qualification", "recorded_gates", "execution",
                            "command_cwd", "review_action")}
                payload = compact_json(compact)
    except CadkitError as error:
        return emit_error(error, json_output="--json" in argv or "--compact" in argv)
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError) as error:
        return emit_error(CadkitError(
            "execution_state_invalid", str(error),
            remediation="Use status --json and inspect .cadkit-local/execution.json; nothing was repaired or truncated."),
            json_output="--json" in argv or "--compact" in argv)
    if args.compact:
        print(payload)
    elif args.json:
        print(json.dumps(result, allow_nan=False))
    else:
        identity = result["revision"]
        print(f"Revision: {identity['id'] if identity else 'untracked'}")
        print(f"Qualification: {result['qualification']['status']}")
        print(f"Recorded blocking choices: {len(result['recorded_gates']['blocking_decisions'])}")
        if args.execution:
            print("Execution metadata: " + json.dumps(result["execution"], allow_nan=False))
        print(result["recorded_gates"]["scope"])
        print(result["review_action"])
        print(f"Run next commands from: {result['command_cwd']}")
        print("Supported next commands:\n" + "\n".join(result["next_commands"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
