"""Run saved Python checks serially against one pinned installed CAD candidate.

This opt-in experiment path is not a sandbox and does not change ordinary
project-local runtime selection. No shell command strings are evaluated.
"""

import argparse
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")


def installation(receipt_path, receipt_sha256):
    """Verify installed bytes before executing even the workspace guard."""
    receipt_path = Path(receipt_path).absolute()
    if digest(receipt_path) != receipt_sha256:
        raise ValueError("Installed candidate receipt SHA256 mismatch")
    receipt = json.loads(receipt_path.read_bytes())
    root = receipt_path.parent.parent
    skill = Path(__file__).absolute().parents[1]
    if (receipt_path.parent.name != ".mechanical-design-toolkit"
            or receipt.get("schema_version") != 1
            or Path(receipt.get("session_workspace", "")).resolve() != root.resolve()
            or (root / receipt["skill"]).resolve() != skill.resolve()):
        raise ValueError("Receipt does not identify this installed candidate/workspace")
    prefix = receipt["skill"] + "/"
    required = ["scripts/run_checked.py", "scripts/workspace-binding.json"]
    foundation = skill / "scripts" / "foundation"
    expected = {name[len(prefix):] for name in receipt["files"]
                if name.startswith(prefix + "scripts/foundation/")}
    actual = set()
    for path in foundation.rglob("*"):
        if path.name == "__pycache__" or path.suffix == ".pyc":
            raise ValueError(f"Installed candidate bytecode cache is not verified: {path}")
        if path.is_file():
            actual.add(path.relative_to(skill).as_posix())
    if actual != expected or "scripts/foundation/cadkit/__init__.py" not in expected:
        raise ValueError("Installed candidate runtime is missing or has unlisted files")
    verified = {}
    for name in (*required, *sorted(expected)):
        actual_digest = digest(skill / name)
        if actual_digest != receipt["files"].get(prefix + name):
            raise ValueError(f"Installed candidate file changed: {name}")
        if name in expected:
            verified[name] = actual_digest
    guard = foundation / "cadkit" / "workspace.py"
    spec = importlib.util.spec_from_file_location("checked_workspace", guard)
    workspace = importlib.util.module_from_spec(spec)
    exec(compile(guard.read_bytes(), str(guard), "exec"), workspace.__dict__)
    context = workspace.for_skill(skill)
    if context["status"] != "bound" or Path(context["workspace"]) != root.resolve():
        raise ValueError("An intact installed workspace binding is required")
    workspace.checked_path(receipt_path)
    workspace.checked_path(__file__)
    runtime_sha256 = hashlib.sha256(
        json.dumps(verified, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return workspace, context, foundation.resolve(), runtime_sha256


def check_runtime(foundation, python, project):
    """Check this process, not a prior probe, before importing CAD-dependent code."""
    expected_python = Path(python).absolute()
    actual_python = Path(sys.executable).absolute()
    if actual_python != expected_python or actual_python.resolve() != expected_python.resolve():
        raise ValueError("Executing interpreter differs from --python")
    if Path.cwd().resolve() != Path(project).resolve():
        raise ValueError("Process cwd differs from --project")
    expected = Path(foundation).resolve() / "cadkit" / "__init__.py"
    spec = importlib.util.find_spec("cadkit")
    if spec is None or spec.origin is None:
        raise ValueError("cadkit is missing from this process import path")
    if (Path(spec.origin).resolve() != expected
            or list(spec.submodule_search_locations or ()) != [str(expected.parent)]):
        raise ValueError(f"cadkit resolved outside the installed candidate: {spec.origin}")
    package = importlib.import_module("cadkit")
    if (Path(package.__file__).resolve() != expected
            or list(package.__path__) != [str(expected.parent)]):
        raise ValueError("Loaded cadkit differs from the installed candidate")
    for name, module in tuple(sys.modules.items()):
        if name.startswith("cadkit.") and (
                not getattr(module, "__file__", None)
                or not Path(module.__file__).resolve().is_relative_to(expected.parent)):
            raise ValueError(f"Previously loaded module is outside the installed candidate: {name}")
    return {
        "python": str(actual_python), "python_resolved": str(actual_python.resolve()),
        "python_version": sys.version, "prefix": sys.prefix, "base_prefix": sys.base_prefix,
        "cwd": str(Path.cwd().resolve()), "cadkit": str(Path(package.__file__).resolve()),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--receipt-sha256", required=True, help="Frozen installed receipt SHA256")
    parser.add_argument("--python", type=Path, required=True, help="Actual approved executable, not a PATH alias")
    parser.add_argument("--project", type=Path, required=True, help="Expected current working directory")
    parser.add_argument("--evidence", type=Path, required=True, help="New directory for this attempt; never reused")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("scripts", nargs="+", help="Project-relative saved .py files, in check order; no shell syntax")
    args = parser.parse_args(argv)
    try:
        if not args.python.is_absolute() or not args.project.is_absolute() or not args.receipt.is_absolute():
            raise ValueError("--python, --project and --receipt must be absolute")
        workspace, context, foundation, runtime_sha256 = installation(args.receipt, args.receipt_sha256)
        project = workspace.checked_path(args.project)
        evidence = workspace.checked_path(args.evidence)
        root = Path(context["workspace"])
        if not project.is_dir() or not project.is_relative_to(root) or not evidence.is_relative_to(root):
            raise ValueError("Project and evidence must stay inside the installed workspace")
        if evidence == project or project.is_relative_to(evidence):
            raise ValueError("Evidence must not contain the project")
        project_context = workspace.inspect_project(project)
        if (project_context["status"] == "stale"
                or project_context["status"] == "bound"
                and Path(project_context["workspace"]) != root):
            raise ValueError("Project workspace binding is stale or belongs to another installation")
        if Path.cwd().resolve() != project:
            raise ValueError("Process cwd differs from --project")
        if Path(sys.executable).absolute() != args.python.absolute():
            raise ValueError("Executing interpreter differs from --python")
        scripts = []
        for name in args.scripts:
            path = Path(name)
            if path.is_absolute() or ".." in path.parts:
                raise ValueError("Scripts must be project-relative files without traversal")
            path = workspace.checked_path(project / path)
            if not path.is_relative_to(project) or not path.is_file() or path.suffix != ".py":
                raise ValueError(f"Expected a saved project Python script: {name}")
            scripts.append(path)
        if args.worker:
            if len(scripts) != 1:
                raise ValueError("Each worker executes exactly one script")
            # -I drops cwd/PYTHONPATH; sibling imports remain available after the
            # pinned foundation, so a scaffold's local cadkit cannot shadow it.
            sys.path[:0] = [str(foundation), str(project)]
            provenance = check_runtime(foundation, args.python, project)
            provenance.update(receipt_sha256=args.receipt_sha256, pid=os.getpid(),
                              expected_runtime=str(foundation / "cadkit"), runtime_sha256=runtime_sha256,
                              script=str(scripts[0]), script_sha256=digest(scripts[0]))
            write_json(evidence / "process.json", provenance)
        else:
            evidence.mkdir(parents=True, exist_ok=False)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"status": "failed", "error": str(error)}), file=sys.stderr)
        return 1
    if args.worker:
        sys.argv = [str(scripts[0])]
        runpy.run_path(str(scripts[0]), run_name="__main__")
        return 0

    result = {"status": "failed", "receipt_sha256": args.receipt_sha256, "steps": [],
              "scope": "Process completion only; not geometry, publication, delivery or native model qualification."}
    code = 1
    try:
        for index, script in enumerate(scripts, 1):
            step_dir = evidence / f"step-{index}"
            step_dir.mkdir()
            step = {"script": str(script), "exit_code": None, "status": "failed"}
            result["steps"].append(step)
            command = [str(args.python), "-I", "-B", str(Path(__file__).absolute()),
                       "--worker", "--receipt", str(args.receipt),
                       "--receipt-sha256", args.receipt_sha256, "--python", str(args.python),
                       "--project", str(project), "--evidence", str(step_dir),
                       str(script.relative_to(project))]
            with (step_dir / "stdout.txt").open("xb") as output, (step_dir / "stderr.txt").open("xb") as error:
                child = subprocess.run(command, cwd=project, stdout=output, stderr=error, check=False)
                step["exit_code"] = child.returncode
                code = child.returncode if child.returncode >= 0 else 128 - child.returncode
            for name in ("stdout.txt", "stderr.txt"):
                step[name + "_sha256"] = digest(step_dir / name)
            if code:
                break
            step["provenance_sha256"] = digest(step_dir / "process.json")
            step["status"] = "passed"
        else:
            result["status"] = "passed"
    except (OSError, ValueError) as error:
        result["error"] = str(error)
        code = code or 1
    try:
        write_json(evidence / "result.json", result)
    except OSError as error:
        print(f"Could not persist checked execution result: {error}", file=sys.stderr)
        return code or 1
    print(json.dumps(result), file=sys.stdout if result["status"] == "passed" else sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
