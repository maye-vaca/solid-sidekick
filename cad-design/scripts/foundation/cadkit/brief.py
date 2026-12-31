"""Read-only recorded brief validation and bounded source advisories; no model imports."""

import argparse
import ast
import json
from pathlib import Path

from .errors import CadkitError, emit_error
from .revision import make_snapshot, require_modeling_ready, validate_brief


def _read(path):
    return Path(path).read_text(encoding="utf-8-sig")


def _tree(path, findings):
    try:
        return ast.parse(_read(path), filename=str(path))
    except (OSError, UnicodeError, SyntaxError) as error:
        findings.append({"code": "source_unreadable", "path": str(path),
                         "message": str(error), "advisory": True})
        return None


def static_advisories(brief, root, *, brief_path=None):
    """Inspect only simple source declarations; dynamic Python requires runtime checks."""
    findings = []

    def note(code, message, path):
        findings.append({"code": code, "path": str(path), "message": message, "advisory": True})

    model_path = root / "model.py"
    model = _tree(model_path, findings)
    if model is not None:
        builds = [node for node in model.body
                  if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "build"]
        if len(builds) != 1:
            note("build_unresolved", "Cannot statically identify one top-level build(); inspect dynamic definitions.",
                 model_path)
        else:
            build = builds[0]
            args = build.args
            required = len(args.posonlyargs) + len(args.args) - len(args.defaults)
            if (isinstance(build, ast.AsyncFunctionDef) or required
                    or any(default is None for default in args.kw_defaults)):
                note("build_signature", "Shared validation calls synchronous model.build() with no arguments; "
                     "use build(brief_path=DEFAULT_BRIEF), not build(d).", model_path)
            elif build.decorator_list:
                note("build_decorated", "Decorated build() call compatibility cannot be established statically.",
                     model_path)
        dimensions = brief.get("dimensions", {})
        if isinstance(dimensions, dict):
            for node in model.body:
                if not isinstance(node, ast.ClassDef) or node.name != "Dimensions":
                    continue
                if not any((isinstance(item, ast.Name) and item.id == "dataclass")
                           or (isinstance(item, ast.Call) and isinstance(item.func, ast.Name)
                               and item.func.id == "dataclass") for item in node.decorator_list):
                    continue
                names = {item.target.id for item in node.body
                         if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)}
                missing, extra = sorted(names - dimensions.keys()), sorted(dimensions.keys() - names)
                if missing or extra:
                    note("dimension_names", f"Simple Dimensions declaration differs from brief: "
                         f"missing={missing}, extra={extra}. Check the actual loader.", model_path)

    checks_path = root / "checks.py"
    checks = _tree(checks_path, findings)
    if checks is not None and isinstance(brief.get("dimensions"), dict):
        literals = {node.value for node in ast.walk(checks)
                    if isinstance(node, ast.Constant) and isinstance(node.value, str)}
        riser = {"width", "depth", "plate_thickness", "gap", "inset", "standoff_radius", "hole_diameter"}
        missing = sorted(riser - brief["dimensions"].keys())
        if riser <= literals and "Expected 2 parts / 6 instances" in literals and missing:
            note("stale_riser_checks", f"Riser-specific starter checks still reference absent dimensions: "
                 f"{missing}. Replace them with actual design requirements.", checks_path)

    dimensions = brief.get("dimensions", {})
    for name, entry in (dimensions.items() if isinstance(dimensions, dict) else ()):
        if not isinstance(entry, dict):
            continue
        expected = "deg" if name.endswith("_degrees") else "rad" if name.endswith("_radians") else None
        if expected and entry.get("unit") != expected:
            note("angle_unit", f"{name} names an angle in {expected}, but records {entry.get('unit')!r}; "
                 "do not convert angles as lengths.", brief_path or root / "design_brief.json")
    return findings


def inspect_brief(path, *, static=False):
    path = Path(path).resolve()
    try:
        brief = json.loads(_read(path))
        validate_brief(brief)
        snapshot = make_snapshot(brief)
    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as error:
        raise CadkitError("brief_invalid", f"Cannot validate brief: {error}",
                          details={"path": str(path)},
                          remediation="Correct the recorded brief; no model was imported or executed.") from error
    ready, blockers = True, []
    try:
        require_modeling_ready(brief)
    except ValueError as error:
        ready, blockers = False, [str(error)]
    findings = static_advisories(brief, path.parent, brief_path=path) if static else []
    return {
        "schema_version": 1, "modeling_contract_version": 1,
        "status": "blocked" if not ready else "attention_required" if findings else "passed",
        "brief": str(path), "brief_valid": True, "modeling_ready": ready,
        "tracking": "tracked" if snapshot else "untracked",
        "revision": snapshot["identity"] if snapshot else None,
        "blockers": blockers, "static_advisories": findings,
        "limits": "Recorded facts/choices only; source claims are not authenticated. Static advisories "
                  "are not a Python correctness proof, assembly/fit check or manufacturing approval. "
                  "Legacy untracked dimensions retain the existing validator's limited coverage.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", type=Path, default=Path("design_brief.json"))
    parser.add_argument("--static", action="store_true", help="Read sibling model.py/checks.py without executing them")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = inspect_brief(args.brief, static=args.static)
    except CadkitError as error:
        return emit_error(error, json_output=args.json)
    if args.json:
        print(json.dumps(result, allow_nan=False))
    else:
        print(f"Brief: {result['status']}; {result['tracking']}; modeling_ready={result['modeling_ready']}")
        for message in result["blockers"]:
            print(message)
        for item in result["static_advisories"]:
            print(f"Advisory {item['code']}: {item['message']}")
        print(result["limits"])
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
