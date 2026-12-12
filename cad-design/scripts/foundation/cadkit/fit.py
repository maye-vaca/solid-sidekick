"""Local empirical fit observations; never a geometry edit or fit certification."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import stat

from .errors import CadkitError, emit_error
from .revision import canonical, identifier, text, validate_snapshot, verify_export


LOCAL_DIRECTORY = ".cadkit-local"
TRIAL_FIELDS = {
    "id", "printer", "process", "material", "orientation", "interface", "source", "observed_fit",
}


def validate_trial(trial):
    if (not isinstance(trial, dict) or not TRIAL_FIELDS <= trial.keys()
            or not trial.keys() <= TRIAL_FIELDS | {"measurements"}):
        raise ValueError("Trial requires id, printer, process, material, orientation, interface, "
                         "source and observed_fit; only measurements is optional")
    identifier(trial["id"], "Trial id")
    if len(trial["id"]) > 80 or trial["id"].endswith("."):
        raise ValueError("Trial id must be at most 80 characters and must not end with a dot")
    for field in TRIAL_FIELDS - {"id"}:
        text(trial[field], f"Trial {field}")
    measurements = trial.get("measurements", [])
    if not isinstance(measurements, list):
        raise ValueError("Trial measurements must be a list")
    names = set()
    for measurement in measurements:
        if not isinstance(measurement, dict) or set(measurement) != {"name", "value", "unit", "source"}:
            raise ValueError("Each measurement requires exactly name, value, unit and source")
        for field in ("name", "unit", "source"):
            text(measurement[field], f"Measurement {field}")
        if measurement["name"] in names:
            raise ValueError("Measurement names must be unique within a trial")
        names.add(measurement["name"])
        value = measurement["value"]
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Measurement value must be finite and numeric, not a bool")
    canonical(trial)


def local_directory(project):
    project = Path(project).resolve(strict=True)
    if not project.is_dir():
        raise ValueError("Project must be an existing directory")
    directory = project / LOCAL_DIRECTORY / "fit-trials"
    for path in (directory.parent, directory):
        if path.exists() or path.is_symlink():
            info = path.lstat()
            if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                    or getattr(info, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
                raise ValueError(f"Local trial directory must not be a link or non-directory: {path}")
    return directory


def trial_filename(trial_id):
    return f"trial-{trial_id.casefold()}.json"


def validate_record(record):
    if (not isinstance(record, dict)
            or set(record) != {"schema_version", "kind", "recorded_at", "trial", "evidence"}
            or type(record["schema_version"]) is not int or record["schema_version"] != 1
            or record["kind"] != "empirical_fit_observation"):
        raise ValueError("Invalid local fit record schema")
    validate_trial(record["trial"])
    text(record["recorded_at"], "Recorded time")
    evidence = record["evidence"]
    if not isinstance(evidence, dict) or set(evidence) != {
            "revision", "manifest_sha256", "files_sha256"}:
        raise ValueError("Fit evidence requires revision, manifest_sha256 and files_sha256")
    revision = evidence["revision"]
    if (not isinstance(revision, dict)
            or set(revision) != {"schema_version", "id", "parent_id", "brief_sha256"}
            or type(revision["schema_version"]) is not int or revision["schema_version"] != 1):
        raise ValueError("Invalid tested revision identity")
    identifier(revision["id"], "Tested revision id")
    if revision["parent_id"] is not None:
        identifier(revision["parent_id"], "Tested parent revision id")
    hashes = evidence["files_sha256"]
    if (not isinstance(hashes, dict)
            or not all(isinstance(name, str) for name in hashes)
            or not {"assembly.glb", "viewer.html", "revision-state.json"} <= hashes.keys()
            or not any(name.startswith("parts/") and name.endswith(".stl") for name in hashes)):
        raise ValueError("Fit evidence must include tracked model file hashes")
    for value in (revision["brief_sha256"], evidence["manifest_sha256"], *hashes.values()):
        if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
            raise ValueError("Fit evidence requires SHA256 hashes")
    canonical(record)


def read_trials(project):
    directory = local_directory(project)
    records = []
    for path in sorted(directory.glob("trial-*.json")):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Trial record must be a regular file: {path}")
        record = json.loads(path.read_text(encoding="utf-8"))
        validate_record(record)
        if path.name != trial_filename(record["trial"]["id"]):
            raise ValueError(f"Trial filename does not match its id: {path}")
        records.append(record)
    return records


def record_trial(project, trial, *, output=None):
    validate_trial(trial)
    directory = local_directory(project)
    project = directory.parent.parent
    output = Path(output) if output is not None else Path("output")
    output = (project / output).resolve(strict=True)
    if directory.is_relative_to(output):
        raise ValueError("Local trial log must be outside generated output")
    manifest_path = output / "manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("viewer", {}), dict):
        raise ValueError("Tested export manifest and viewer metadata must be objects")
    snapshot = json.loads((output / "revision-state.json").read_text(encoding="utf-8"))
    identity = validate_snapshot(snapshot)
    verify_export(snapshot, output)
    if manifest_path.read_bytes() != manifest_bytes:
        raise ValueError("Export manifest changed while binding the trial; retry with stable evidence")
    record = {
        "schema_version": 1,
        "kind": "empirical_fit_observation",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "trial": json.loads(canonical(trial)),
        "evidence": {
            "revision": identity,
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "files_sha256": manifest["files_sha256"],
        },
    }
    validate_record(record)
    read_trials(project)
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / trial_filename(trial["id"])
    # Exclusive creation preserves earlier observations, including competing writers.
    with destination.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(record, indent=2, allow_nan=False) + "\n")
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("record", "list"):
        command = commands.add_parser(name)
        command.add_argument("--project", type=Path, default=Path.cwd())
        if name == "record":
            command.add_argument("trial", type=Path, help="Sourced empirical observation JSON")
            command.add_argument("--output", type=Path, default=Path("output"),
                                 help="Exact tested tracked export, relative to project or absolute")
    args = parser.parse_args(argv)
    try:
        if args.command == "record":
            trial = json.loads(args.trial.read_text(encoding="utf-8"))
            result = record_trial(args.project, trial, output=args.output)
        else:
            result = read_trials(args.project)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return emit_error(CadkitError(
            "fit_log_failed", str(error),
            remediation="Keep accepted designs intact; check trial JSON and exact tested export."))
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
