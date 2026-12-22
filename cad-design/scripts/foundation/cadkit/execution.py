"""Opt-in local execution observations; never execute a recorded action."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import sys
import uuid

from .errors import CadkitError, emit_error


STATE = ".cadkit-local/execution.json"
MAX_STATE_BYTES = 262144
MAX_FILE_BYTES = 8 * 1024 * 1024
NEXT_ACTIONS = ("inspect_status", "inspect_environment", "inspect_evidence",
                "edit_source", "run_checks", "qualify", "verify")
ACTIONS = ("source_edit", "check_run", "export_run", "visual_inspection")
BOUNDARY = ("Recorded observations are not independently verified execution, approval, "
            "Apply, geometry success or acceptance. Dimensions and choices stay in design_brief.json.")


def _encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _keys(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError("Unsupported execution metadata schema")


def _text(value, maximum):
    if (not isinstance(value, str) or not value.strip() or len(value) > maximum
            or any(ord(char) < 32 for char in value)):
        raise ValueError(f"Expected nonempty single-line text of at most {maximum} characters")


def _relative(value):
    _text(value, 240)
    if (PureWindowsPath(value).drive or value.startswith(("/", "\\"))
            or any(part in ("", ".", "..") or ":" in part or part.endswith((" ", "."))
                   for part in value.replace("\\", "/").split("/"))):
        raise ValueError("Paths must be relative, scoped and free of traversal/streams")
    return value.replace("\\", "/")


def _path(root, name):
    name = _relative(name)
    path = root
    for part in name.split("/"):
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0)
                & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
            raise ValueError(f"Linked/reparse paths are not execution evidence: {name}")
    if not path.resolve().is_relative_to(root):
        raise ValueError("Path escapes its selected root")
    return path


def _bytes(path, maximum=MAX_FILE_BYTES):
    if not path.is_file():
        raise ValueError(f"Expected an existing regular evidence file: {path}")
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError(f"File exceeds {maximum}-byte evidence limit: {path}")
    return data


def _project(project):
    root = Path(project).resolve(strict=True)
    if not root.is_dir() or not _path(root, "design_brief.json").is_file():
        raise ValueError("Select an existing CAD project containing design_brief.json")
    return root


def _object(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate metadata key: {key}")
            result[key] = value
        return result

    def invalid(value):
        raise ValueError(f"Non-finite metadata value: {value}")

    return json.loads(data, object_pairs_hook=unique, parse_constant=invalid)


def _validate_binding(binding):
    _keys(binding, ("project", "source_sha256", "brief_sha256", "revision_sha256",
                    "environment_sha256"))
    _text(binding["project"], 1024)
    if not all(_digest(binding[key]) for key in binding if key != "project"):
        raise ValueError("Execution identity requires SHA256 bindings")


def _validate(record):
    _keys(record, ("schema_version", "observations", "reads", "continuation"))
    if type(record["schema_version"]) is not int or record["schema_version"] != 1:
        raise ValueError("Unsupported execution metadata version")
    observations, reads = record["observations"], record["reads"]
    if not isinstance(observations, list) or len(observations) > 64:
        raise ValueError("At most 64 observations; preserve/archive evidence explicitly")
    if not isinstance(reads, list) or len(reads) > 128:
        raise ValueError("At most 128 content/range records; no automatic pruning")
    for observation in observations:
        _keys(observation, ("action", "outcome", "evidence", "binding", "recorded_at"))
        if observation["action"] not in ACTIONS or observation["outcome"] not in ("passed", "failed"):
            raise ValueError("Only completed, explicitly reported action results may be recorded")
        _validate_binding(observation["binding"])
        _text(observation["recorded_at"], 80)
        evidence = observation["evidence"]
        if not isinstance(evidence, list) or not 1 <= len(evidence) <= 8:
            raise ValueError("An observation requires 1-8 existing evidence pointers")
        for item in evidence:
            _keys(item, ("path", "sha256"))
            _relative(item["path"])
            if item["path"].replace("\\", "/").casefold().startswith(".cadkit-local/"):
                raise ValueError("Execution evidence must be outside local metadata")
            if not _digest(item["sha256"]):
                raise ValueError("Evidence requires a SHA256 digest")
    for coverage in reads:
        _keys(coverage, ("sha256", "start", "end"))
        if (not _digest(coverage["sha256"]) or type(coverage["start"]) is not int
                or type(coverage["end"]) is not int
                or not 1 <= coverage["start"] <= coverage["end"]
                or coverage["end"] - coverage["start"] >= 120):
            raise ValueError("Invalid content-hash read range")
    continuation = record["continuation"]
    if continuation is not None:
        _keys(continuation, ("binding", "observations_sha256", "next_action", "blocker"))
        _validate_binding(continuation["binding"])
        if not _digest(continuation["observations_sha256"]):
            raise ValueError("Continuation requires an observation-history digest")
        if continuation["next_action"] not in NEXT_ACTIONS:
            raise ValueError("Unknown next-action identifier; shell commands are not supported")
        if continuation["blocker"] is not None:
            _text(continuation["blocker"], 1200)


def _load(root):
    path = _path(root, STATE)
    try:
        path.stat()
    except FileNotFoundError:
        return {"schema_version": 1, "observations": [], "reads": [], "continuation": None}, None
    data = _bytes(path, MAX_STATE_BYTES)
    record = _object(data)
    _validate(record)
    return record, data


def _save(root, record, previous):
    from .workspace import inspect_project
    workspace = inspect_project(root)
    if workspace["status"] == "stale":
        raise ValueError("Workspace identity is stale; no execution metadata was written")
    _validate(record)
    data = (_encoded(record) + "\n").encode("utf-8")
    if len(data) > MAX_STATE_BYTES:
        raise ValueError("Execution metadata is full; preserve/archive it explicitly, never truncate")
    path = _path(root, STATE)
    path.parent.mkdir(exist_ok=True)
    lock = _path(root, ".cadkit-local/execution.lock")
    temporary = _path(root, f".cadkit-local/execution-{uuid.uuid4().hex}.tmp")
    with lock.open("x", encoding="utf-8"):
        pass
    try:
        current = _bytes(path, MAX_STATE_BYTES) if path.exists() else None
        if current != previous:
            raise ValueError("Execution metadata changed concurrently; read it again before writing")
        with temporary.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()
        lock.unlink()


def _sources(root):
    files = {}
    total_bytes = 0
    paths = list(root.glob("*.py")) + [root / "requirements.txt"]
    runtime = _path(root, "cadkit")
    if runtime.exists():
        directories = 0

        def refuse(error):
            raise error

        for directory, subdirs, names in os.walk(runtime, followlinks=False, onerror=refuse):
            directories += 1
            if directories > 512:
                raise ValueError("Execution source binding exceeds 512 directories")
            subdirs[:] = [name for name in subdirs if name != "__pycache__"]
            for name in subdirs:
                _path(root, (Path(directory) / name).relative_to(root).as_posix())
            paths.extend(Path(directory) / name for name in names if name.endswith(".py"))
            if len(paths) > 512:
                raise ValueError("Execution source binding exceeds 512 files")
    if len(paths) > 512:
        raise ValueError("Execution source binding exceeds 512 files")
    for path in sorted(paths):
        name = path.relative_to(root).as_posix()
        data = _bytes(_path(root, name))
        total_bytes += len(data)
        if total_bytes > 16 * 1024 * 1024:
            raise ValueError("Execution source binding exceeds 16 MiB")
        files[name] = _hash(data)
    return files


def _context(root, status=None):
    from .doctor import diagnose
    from .status import collect_status

    files = _sources(root)
    runtime_files = _sources(Path(__file__).resolve().parents[1])
    status = collect_status(root) if status is None else status
    doctor = diagnose()
    if (doctor["runtime"]["source_errors"]
            or runtime_files != doctor["runtime"]["source_binding"]["files"]):
        raise ValueError("Loaded runtime source binding is incomplete; inspect doctor --json")
    environment = {key: doctor[key] for key in ("interpreter", "dependencies", "browser", "playwright")}
    from .workspace import inspect_project
    environment["session_workspace"] = inspect_project(root)
    binding = {
        "project": str(root),
        "source_sha256": _hash(_encoded({"project": files, "runtime": runtime_files}).encode()),
        "brief_sha256": _hash(_bytes(_path(root, "design_brief.json"))),
        "revision_sha256": _hash(_encoded(status["revision"]).encode()),
        "environment_sha256": _hash(_encoded(environment).encode()),
    }
    return binding, status, doctor


def _eligible(action, blocker, status, doctor):
    if action in NEXT_ACTIONS[:3]:
        return True
    gates = status["recorded_gates"]
    if blocker or gates["blocking_decisions"] or gates["deliverable_awaiting_choice"] or gates["open_decisions"]:
        return False
    if action == "edit_source":
        return True
    if doctor["status"] != "ready":
        return False
    if action == "run_checks":
        return True
    return any(command.startswith(f"python -m cadkit.incremental {action}")
               for command in status["next_commands"])


def inspect_execution(project, *, status=None):
    """Read without creating or repairing local state; suppress stale next hints."""
    root = _project(project)
    record, data = _load(root)
    from .workspace import inspect_project
    workspace = inspect_project(root)
    result = {"status": "missing" if data is None else "unknown", "path": STATE,
              "observations": len(record["observations"]), "read_ranges": len(record["reads"]),
              "next_action": None, "blocker": None, "reasons": [], "last_observation": None,
              "scope": BOUNDARY, "workspace": workspace}
    if workspace["status"] == "stale":
        result.update(status="stale", reasons=["session_workspace_changed"])
        return result
    if data is None:
        return result
    binding, status, doctor = _context(root, status)
    reasons = []
    for observation in record["observations"]:
        for item in observation["evidence"]:
            path = _path(root, item["path"])
            if not path.is_file() or _hash(_bytes(path)) != item["sha256"]:
                reasons.append("evidence_missing_or_changed:" + item["path"])
    if record["observations"]:
        last = record["observations"][-1]
        result["last_observation"] = {
            "action": last["action"], "outcome": last["outcome"],
            "identity": "current" if last["binding"] == binding else "stale",
            "evidence": last["evidence"],
        }
    continuation = record["continuation"]
    if continuation is not None:
        result["blocker"] = continuation["blocker"]
        reasons.extend(key + "_changed" for key in binding
                       if binding[key] != continuation["binding"][key])
        if continuation["observations_sha256"] != _hash(_encoded(record["observations"]).encode()):
            reasons.append("observations_changed")
        if not _eligible(continuation["next_action"], continuation["blocker"], status, doctor):
            reasons.append("next_action_ineligible")
        if (record["observations"] and record["observations"][-1]["outcome"] == "failed"
                and continuation["next_action"] in ("qualify", "verify")):
            reasons.append("recorded_failure")
        if not reasons:
            result["status"] = "current"
            result["next_action"] = continuation["next_action"]
    result["reasons"] = sorted(set(reasons))
    if reasons:
        result["status"] = "stale"
    return result


def plan(project, next_action, *, blocker=None):
    """Explicitly save one hint; never add a completed observation."""
    if next_action not in NEXT_ACTIONS:
        raise ValueError("Unknown next-action identifier; shell commands are not supported")
    if blocker is not None:
        _text(blocker, 1200)
    root = _project(project)
    record, previous = _load(root)
    binding, status, doctor = _context(root)
    if not _eligible(next_action, blocker, status, doctor):
        raise ValueError("Next action is not eligible; inspect recorded gates/environment/blocker")
    if (record["observations"] and record["observations"][-1]["outcome"] == "failed"
            and next_action in ("qualify", "verify")):
        raise ValueError("Recorded failure must be investigated, not promoted to qualification/verification")
    record["continuation"] = {"binding": binding, "next_action": next_action, "blocker": blocker,
                              "observations_sha256": _hash(_encoded(record["observations"]).encode())}
    _save(root, record, previous)
    return {"status": "recorded_plan", "next_action": next_action, "completed": False, "path": STATE}


def record_observation(project, action, outcome, evidence):
    """Record an explicit external observation, not an inferred execution claim."""
    if action not in ACTIONS or outcome not in ("passed", "failed"):
        raise ValueError("Only allowed action identifiers and completed passed/failed outcomes are supported")
    if not isinstance(evidence, list) or not 1 <= len(evidence) <= 8:
        raise ValueError("Supply 1-8 project-relative evidence files")
    root = _project(project)
    record, previous = _load(root)
    binding, _status, _doctor = _context(root)
    pointers = [{"path": _relative(name), "sha256": _hash(_bytes(_path(root, name)))} for name in evidence]
    record["observations"].append({"action": action, "outcome": outcome, "evidence": pointers,
                                    "binding": binding, "recorded_at": datetime.now(timezone.utc).isoformat()})
    _save(root, record, previous)
    return {"status": "recorded_observation", "action": action, "outcome": outcome,
            "independently_verified": False, "path": STATE}


def document(project, filename, *, reference_root=None, start=1, end=120, record=False):
    """Bounded explicit read; identical canonical/copied bytes share coverage."""
    root = _project(project)
    base = Path(reference_root).resolve(strict=True) if reference_root is not None else root
    data = _bytes(_path(base, filename))
    lines = data.decode("utf-8").splitlines()
    if (type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(lines)
            or end - start >= 120):
        raise ValueError("Select an existing 1-based inclusive range of at most 120 lines")
    content = "\n".join(lines[start - 1:end])
    if len(content) > 5000:
        raise ValueError("Read exceeds 5000 characters; select a smaller explicit range")
    state, previous = _load(root)
    digest = _hash(data)
    ranges = [{"start": item["start"], "end": item["end"]} for item in state["reads"]
              if item["sha256"] == digest]
    result = {"sha256": digest, "start": start, "end": end, "previously_read": ranges,
              "recorded": record, "content": content}
    compact_json(result, limit=5000)
    if record:
        coverage = {"sha256": digest, "start": start, "end": end}
        if coverage not in state["reads"]:
            state["reads"].append(coverage)
            _save(root, state, previous)
    return result


def compact_json(value, *, limit=4000):
    """Refuse overflow rather than silently drop blockers, failures or limitations."""
    payload = _encoded(value)
    if len(payload) + 1 > limit:
        raise ValueError(f"Compact report exceeds {limit} characters; use --json for full evidence; nothing truncated")
    return payload


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    for name in ("show", "plan", "record", "read", "record-read"):
        command = commands.add_parser(name)
        command.add_argument("--project", type=Path, default=Path("."))
        command.add_argument("--json", action="store_true")
        if name == "plan":
            command.add_argument("--next", required=True, choices=NEXT_ACTIONS)
            command.add_argument("--blocker")
        elif name == "record":
            command.add_argument("--action", required=True, choices=ACTIONS)
            command.add_argument("--outcome", required=True, choices=("passed", "failed"))
            command.add_argument("--evidence", nargs="+", required=True)
        elif name in ("read", "record-read"):
            command.add_argument("--file", required=True)
            command.add_argument("--reference-root", type=Path)
            command.add_argument("--start", type=int, required=True)
            command.add_argument("--end", type=int, required=True)
        elif name == "show":
            command.add_argument("--full", action="store_true", help="Include complete retained local records")
    try:
        args = parser.parse_args(argv)
        if args.command == "show":
            result = inspect_execution(args.project)
            if args.full:
                result["record"], _previous = _load(args.project.resolve(strict=True))
        elif args.command == "plan":
            result = plan(args.project, args.next, blocker=args.blocker)
        elif args.command == "record":
            result = record_observation(args.project, args.action, args.outcome, args.evidence)
        else:
            result = document(args.project, args.file, reference_root=args.reference_root,
                              start=args.start, end=args.end, record=args.command == "record-read")
        print(_encoded(result))
        return 0
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError) as error:
        return emit_error(CadkitError("execution_state_invalid", str(error),
                          remediation="Inspect full local evidence; no automatic repair, execution or approval."),
                          json_output=True)


if __name__ == "__main__":
    raise SystemExit(main())
