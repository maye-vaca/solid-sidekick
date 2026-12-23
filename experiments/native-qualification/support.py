"""Local experiment plumbing; no inference or user-interface automation."""

from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from tools import release

CANDIDATE_SHA256 = "be7a206d75b4f0a4a8170ceaa7c6de65c29dfd44858bd6ebff595ead9561c18a"
CODE_FILES = ("run.py", "support.py", "capture.py", "fixtures.py", "geometry.py")


def now():
    return datetime.now(timezone.utc)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return release.read_json(path)


def write(path, data):
    path = release.check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(release.json_bytes(data))


def acceptance(definitions):
    # A private harness instance scopes the two extra campaign contracts without
    # changing the repository's six-case default or its historical evidence.
    spec = importlib.util.spec_from_file_location(
        "tools._qualification_acceptance", ROOT / "tools" / "native_acceptance.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.SCENARIOS = definitions["scenarios"]
    return module


def inside(parent, path):
    path = release.check_path(path).resolve()
    parent = release.check_path(parent).resolve()
    if path == parent or not path.is_relative_to(parent):
        raise ValueError(f"Expected a child of {parent}: {path}")
    return path


def project_path(run, project):
    workspace = Path(run) / "workspace"
    project = Path(project)
    return inside(workspace, project if project.is_absolute() else workspace / project)


def kit_hashes():
    paths = {name: HERE / name for name in CODE_FILES}
    paths.update({f"tools/{name}": ROOT / "tools" / name
                  for name in ("release.py", "native_acceptance.py")})
    return {name: digest(path) for name, path in paths.items()}


def load(run):
    run = release.check_path(run).resolve()
    setup = read(run / "setup.json")
    definitions = read(run / "scenarios.json")
    if digest(run / "scenarios.json") != setup["scenarios_sha256"]:
        raise ValueError("Frozen experiment definitions changed; start a fresh run")
    if digest(run / "environment.json") != setup["environment_sha256"]:
        raise ValueError("Frozen environment changed; start a fresh run")
    if kit_hashes() != setup["kit_hashes"]:
        raise ValueError("Experiment tooling changed; start a fresh run")
    if release.package_binding(setup["package"]) != setup["package_binding"]:
        raise ValueError("Candidate changed; start a fresh run")
    workspace = run / "workspace"
    if digest(workspace / "opencode.json") != setup["config_sha256"]:
        raise ValueError("Local model configuration changed")
    for relative, expected in setup["installed_files"].items():
        if digest(workspace / relative) != expected:
            raise ValueError(f"Installed adapter/runtime changed: {relative}")
    return setup, definitions, read(run / "environment.json")


def extract_candidate(archive, destination):
    if digest(archive) != CANDIDATE_SHA256:
        raise ValueError("Bundled historical candidate archive hash mismatch")
    destination = release.fresh_directory(destination)
    with zipfile.ZipFile(archive) as zipped:
        names = zipped.namelist()
        if len(set(name.casefold() for name in names)) != len(names):
            raise ValueError("Case-colliding archive entries")
        for name in names:
            relative = release.relative_name(name)
            info = zipped.getinfo(name)
            if (info.external_attr >> 16) & 0o170000 not in (0, 0o100000):
                raise ValueError(f"Non-regular archive entry: {name}")
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(zipped.read(name))
    release.installer(destination)
    return destination


def file_maps(project, output):
    maps = {"source": {}, "exports": {}}
    for kind, parent in (("source", project), ("exports", output)):
        if not parent.is_dir():
            raise ValueError(f"Missing {kind} directory: {parent}")
        for path in sorted(parent.rglob("*")):
            relative = path.relative_to(parent)
            if any(part in (".git", ".venv", "__pycache__", "node_modules")
                   for part in relative.parts):
                continue
            release.check_path(path)
            if not path.is_file():
                continue
            if kind == "source" and (
                    path.is_relative_to(output) or "output" in relative.parts):
                continue
            maps[kind][relative.as_posix()] = digest(path)
    return maps


def snapshot(project, output, destination, phase):
    maps = file_maps(project, output)
    for kind, parent in (("source", project), ("exports", output)):
        target = destination / f"{kind}-{phase}.zip"
        with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as zipped:
            for name in sorted(maps[kind]):
                path = parent / release.relative_name(name)
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != maps[kind][name]:
                    raise ValueError(f"File changed during capture: {path}")
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zipped.writestr(info, data)
    result = {"project": str(project), "output": str(output), "files": maps,
              "origin": "evaluator_capture_not_native_success",
              "archives": {kind: digest(destination / f"{kind}-{phase}.zip")
                           for kind in maps}}
    write(destination / f"snapshot-{phase}.json", result)
    return result


def original_invocations(run):
    cases = Path(run) / "cases"
    return sorted([*cases.glob("*/invocation.json"),
                   *cases.glob("*/answer/invocation.json")])


def budget(run, scenario, continuation=False):
    setup, definitions, _ = load(run)
    limits = definitions["limits"]
    case = Path(run) / "cases" / scenario
    original = case / "invocation.json"
    if scenario not in definitions["scenarios"]:
        raise ValueError("Unknown scenario")
    if continuation:
        if scenario != "opening-choice" or not original.exists() or (case / "answer").exists():
            raise ValueError("Only one genuine opening-answer continuation is allowed")
        first = read(original)
        if first.get("timed_out") or len(first.get("native_session_ids", [])) != 1:
            raise ValueError("The opening did not establish a resumable genuine pause")
    elif (case / "launch.json").exists() or original.exists():
        raise ValueError("Scenario already attempted; no retry")
    invocations = [read(path) for path in original_invocations(run)]
    if any(item.get("cleanup", {}).get("active_after") != 0 for item in invocations):
        raise ValueError("Prior owned cleanup is incomplete")
    for launch in (Path(run) / "cases").glob("**/launch.json"):
        if not (launch.parent / "invocation.json").is_file():
            raise ValueError("A prior launch has no final invocation; inspect before proceeding")
    used = sum(item["elapsed_seconds"] for item in invocations)
    same = sum(item["elapsed_seconds"] for item in invocations if item["scenario"] == scenario)
    remaining = min(limits["seconds_per_scenario"] - same,
                    limits["active_client_seconds"] - used)
    if remaining <= limits["cleanup_reserve_seconds"]:
        raise ValueError("Insufficient remaining scenario/suite budget")
    deadline = datetime.fromisoformat(setup["deadline"])
    if (deadline - now()).total_seconds() < remaining:
        raise ValueError("Insufficient original run window; no deadline extension")
    return remaining
