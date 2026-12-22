"""Read-only, standard-library environment inventory; never run geometry here."""

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import sys


DEPENDENCIES = ("manifold3d", "numpy", "trimesh")


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def _package(name):
    result = {"version": None, "module_origin": None, "status": "unverified",
              "import_verified": False}
    try:
        result["version"] = importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        result["status"] = "missing"
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        return result
    try:
        spec = importlib.util.find_spec(name)
        if spec is not None:
            result["module_origin"] = spec.origin
        if spec is None:
            result["status"] = "missing"
        elif result["version"] is not None:
            result["status"] = "available"
    except Exception as error:
        result["status"] = "unverified"
        result["error"] = f"{type(error).__name__}: {error}"
    return result


def _release(value):
    # Only the simple release bounds used by this foundation are evaluated.
    # Pre/dev/local versions need a real resolver, not a guessed ordering.
    if not re.fullmatch(r"\d+(?:\.\d+)*", value):
        raise ValueError("Non-release version requires resolver verification")
    return tuple(int(part) for part in value.split("."))


def _bounds(version, requirement):
    if not version or not requirement:
        return "unverified"
    try:
        actual = _release(version)
        comparisons = []
        for bound in requirement.split(","):
            match = re.fullmatch(r"(>=|<)(\d+(?:\.\d+)*)", bound.strip())
            if match is None:
                return "unverified"
            operator, value = match.groups()
            expected = _release(value)
            length = max(len(actual), len(expected))
            left = actual + (0,) * (length - len(actual))
            right = expected + (0,) * (length - len(expected))
            comparisons.append(left >= right if operator == ">=" else left < right)
        return "within_bounds" if all(comparisons) else "outside_bounds"
    except ValueError:
        return "unverified"


def _source_binding(root, packages):
    paths = set(root.glob("*.py")) | set((root / "cadkit").rglob("*.py"))
    paths.add(root / "requirements.txt")
    files, errors = {}, []
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix()
        try:
            files[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as error:
            errors.append({"path": relative, "error": f"{type(error).__name__}: {error}"})
    return {
        "files": files,
        "python": str(Path(sys.executable).resolve()),
        "python_version": sys.version,
        "packages": {name: packages[name]["version"] for name in DEPENDENCIES},
    }, errors


def _browser(requested):
    result = {"requested": str(requested) if requested else None, "path": None,
              "status": "not_configured", "launch_verified": False,
              "version": None}
    if not requested:
        result["detail"] = "Supply --browser or CADKIT_BROWSER; managed browser caches are not probed."
        return result
    try:
        candidate = Path(requested).expanduser()
        if not candidate.is_file():
            found = shutil.which(str(requested))
            if not found:
                result["status"] = "missing"
                return result
            candidate = Path(found)
        result["path"] = str(candidate.resolve())
        result["status"] = "available" if os.access(candidate, os.X_OK) else "not_executable"
    except (OSError, ValueError) as error:
        result["status"] = "unverified"
        result["error"] = f"{type(error).__name__}: {error}"
    return result


def _baseline(root, interpreter, packages, binding):
    path = root / "dependency-baselines.json"
    result = {"path": str(path), "status": "unverified", "matches": []}
    if not path.is_file():
        result["detail"] = "No tested dependency baseline is shipped with this runtime."
        return result
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or data.get("schema_version") != 1
                or not isinstance(data.get("baselines"), list)):
            raise ValueError("Unsupported baseline schema")
        for baseline in data["baselines"]:
            evidence = baseline["evidence"]
            tested_files = evidence["runtime_files"]
            if (evidence["result"] != "passed" or not evidence["command"]
                    or not isinstance(tested_files, dict) or not tested_files
                    or not all(isinstance(name, str) and isinstance(digest, str)
                               and re.fullmatch(r"[a-f0-9]{64}", digest)
                               for name, digest in tested_files.items())):
                raise ValueError("Baseline lacks successful smoke/source evidence")
            scope = baseline["scope"]
            if (all(scope[key] == interpreter[key] for key in
                    ("implementation", "version", "system", "machine", "bits"))
                    and baseline["packages"] == {name: packages[name]["version"] for name in DEPENDENCIES}):
                same_source = all(
                    binding["files"].get(name) == digest for name, digest in tested_files.items())
                result["matches"].append({"id": baseline["id"], "tested_source_matches": same_source})
        if result["matches"]:
            result["status"] = ("matched" if any(item["tested_source_matches"] for item in result["matches"])
                                else "source_changed")
        else:
            result["detail"] = "This exact interpreter/platform/package combination has not been tested."
    except (OSError, ValueError, TypeError, KeyError) as error:
        result["error"] = f"{type(error).__name__}: {error}"
    return result


def diagnose(*, browser=None):
    """Return JSON-serializable metadata for this interpreter and loaded source tree.

    Availability means discoverable metadata/files, not successful native imports,
    a geometry smoke pass, or a functioning browser.
    """
    root = Path(__file__).resolve().parents[1]
    packages = {name: _package(name) for name in DEPENDENCIES}
    issues = []
    requirements = {}
    try:
        for line in (root / "requirements.txt").read_text(encoding="utf-8").splitlines():
            match = re.fullmatch(r"([A-Za-z0-9_-]+)\s*([^#]*?)(?:\s*#.*)?", line.strip())
            if match and match[1] in DEPENDENCIES:
                requirements[match[1]] = match[2].strip()
    except OSError as error:
        issues.append(f"Cannot read runtime requirements: {error}")
    for name, package in packages.items():
        package["requirement"] = requirements.get(name)
        package["version_check"] = _bounds(package["version"], package["requirement"])
        if package["status"] != "available" or package["version_check"] != "within_bounds":
            issues.append(f"{name}: {package['status']}; version bounds {package['version_check']}")

    interpreter = {
        "executable": str(Path(sys.executable).resolve()),
        "version": platform.python_version(),
        "full_version": sys.version,
        "implementation": platform.python_implementation(),
        "system": platform.system(),
        "machine": platform.machine(),
        "bits": struct.calcsize("P") * 8,
        "prefix": sys.prefix,
        "base_prefix": sys.base_prefix,
        "virtual_environment": sys.prefix != sys.base_prefix,
    }
    configured = os.environ.get("CAD_VALIDATION_PYTHON")
    interpreter["configured_validation_python"] = configured
    interpreter["validation_python_matches"] = None
    if configured:
        candidate = Path(configured).expanduser()
        if not candidate.is_file():
            candidate = Path(shutil.which(configured) or candidate)
        interpreter["validation_python_matches"] = candidate.resolve() == Path(sys.executable).resolve()
        if not interpreter["validation_python_matches"]:
            issues.append("CAD_VALIDATION_PYTHON differs from the interpreter running doctor.")
    if sys.version_info < (3, 10):
        issues.append("Python 3.10 or later is required.")

    binding, errors = _source_binding(root, packages)
    if errors:
        issues.append("Runtime source binding is incomplete.")
    selected_browser = browser if browser is not None else os.environ.get("CADKIT_BROWSER")
    browser_report = _browser(selected_browser)
    playwright = _package("playwright")
    workspace_path = Path(__file__).with_name("workspace.py")
    workspace_spec = importlib.util.spec_from_file_location("cadkit_workspace_doctor", workspace_path)
    workspace_module = importlib.util.module_from_spec(workspace_spec)
    exec(compile(workspace_path.read_bytes(), str(workspace_path), "exec"), workspace_module.__dict__)
    workspace = workspace_module.inspect_project(root)
    if workspace["status"] == "stale":
        issues.append("Generated-project session workspace binding is stale; no automatic repair.")
    browser_report["automation_available"] = (
        browser_report["status"] == "available" and playwright["status"] == "available")
    return {
        "schema_version": 1,
        "status": "needs_attention" if issues else "ready",
        "read_only": True,
        "interpreter": interpreter,
        "dependencies": packages,
        "runtime": {"foundation_directory": str(root), "package_directory": str(root / "cadkit"),
                    "working_directory": str(Path.cwd()), "source_binding": binding,
                    "source_errors": errors, "session_workspace": workspace},
        "browser": browser_report,
        "playwright": playwright,
        "baseline": _baseline(root, interpreter, packages, binding),
        "geometry_smoke": {"status": "unverified", "executed": False,
                           "detail": "Run a separate explicit geometry/export smoke; doctor never imports geometry."},
        "issues": issues,
        "limitations": [
            "Package metadata and module discovery do not prove native ABI/import compatibility.",
            "Browser presence and Playwright discovery do not prove browser launch or interaction.",
            "A matching baseline is historical evidence, not a smoke test of this invocation.",
        ],
    }


def main(argv=None):
    """CLI entry point: return 0 for metadata readiness, 1 for required issues."""
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _Parser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit one JSON report")
    parser.add_argument("--compact", action="store_true",
                        help="Emit a bounded metadata-only report; refuse rather than truncate issues")
    parser.add_argument("--browser", help="Browser executable path or command (never launched)")
    try:
        args = parser.parse_args(argv)
    except ValueError as error:
        # Match the diagnostic error protocol without requiring package imports
        # when this file is executed directly.
        if "--json" in argv or "--compact" in argv:
            print(json.dumps({"status": "failed", "error": {
                "code": "invalid_arguments", "message": str(error),
                "remediation": "Run doctor --help for supported arguments.",
            }}), file=sys.stderr)
        else:
            print(f"invalid_arguments: {error}", file=sys.stderr)
        return 2
    report = diagnose(browser=args.browser)
    if args.compact:
        compact = {
            "status": report["status"], "read_only": True, "metadata_only": True,
            "python": report["interpreter"]["executable"],
            "runtime": report["runtime"]["package_directory"],
            "session_workspace": report["runtime"]["session_workspace"],
            "dependencies": {
                name: {key: value for key, value in package.items()
                       if key in ("version", "status", "version_check", "import_verified", "error")}
                for name, package in report["dependencies"].items()},
            "browser": {key: report["browser"][key]
                        for key in ("status", "launch_verified", "automation_available")},
            "playwright": report["playwright"]["status"],
            "baseline": report["baseline"]["status"], "issues": report["issues"],
            "source_errors": report["runtime"]["source_errors"],
            "geometry_smoke": report["geometry_smoke"], "limitations": report["limitations"],
            "full_evidence": "python -m cadkit doctor --json",
        }
        payload = json.dumps(compact, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if len(payload) + 1 > 4000:
            print(json.dumps({"status": "failed", "error": {
                "code": "compact_report_too_large",
                "message": "Doctor compact report exceeds 4000 characters; nothing truncated.",
                "remediation": "Use python -m cadkit doctor --json for all issues and evidence.",
            }}), file=sys.stderr)
            return 2
        print(payload)
    elif args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"Environment doctor: {report['status']} (metadata only)")
        print(f"Python: {report['interpreter']['executable']}")
        print(f"Runtime: {report['runtime']['package_directory']}")
        for name, package in report["dependencies"].items():
            print(f"{name}: {package['version'] or 'unknown'} ({package['status']}; {package['version_check']})")
        print(f"Browser: {report['browser']['status']}; Playwright: {report['playwright']['status']}")
        print(f"Dependency baseline: {report['baseline']['status']}")
        print("Geometry smoke: unverified (run separately); browser launch: unverified")
        for issue in report["issues"]:
            print(f"- {issue}")
    return 0 if report["status"] == "ready" else 1


if __name__ == "__main__":
    raise SystemExit(main())
