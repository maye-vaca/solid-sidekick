"""Opt-in source-only generator for one explicitly specified drilled plate."""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import uuid

ROOT = Path(__file__).absolute().parents[1]
ASSETS = ROOT / "recipes" / "drilled-plate"


def generate(input_path, destination):
    sources = {"model.py": "model.py", "checks.py": "checks.py", "plate_spec.py": "plate_spec.py",
               "README.md": "PROJECT_README.md"}
    for name in (*sources.values(), "input.schema.json"):
        if not (ASSETS / name).is_file():
            raise FileNotFoundError(f"Incomplete recipe resource: {name}")
    def load(name, path):
        loader = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(loader)
        exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
        return module
    scaffold = load("drilled_plate_scaffold", ROOT / "scripts" / "new_project.py")
    scaffold.workspace.checked_path(__file__)
    context = scaffold.workspace.for_skill(ROOT)
    temporary = Path(destination).absolute().parent / f".plate-recipe-{uuid.uuid4().hex}"
    destination = scaffold.workspace.preflight(destination, context=context, input_path=input_path,
                                              temporary_paths=(temporary, temporary / "project"))
    # Validate all scaffold resources before even creating the recipe staging parent.
    scaffold.preflight_resources()
    for name in (*sources.values(), "input.schema.json"):
        scaffold.workspace.checked_path(ASSETS / name)
    contract = load("drilled_plate_spec", ASSETS / "plate_spec.py")
    with Path(input_path).open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Recipe input exceeds 65536 bytes")
    spec = contract.object_json(raw.decode("utf-8"))
    brief = contract.make_brief(spec)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary.mkdir()
    try:
        staged = scaffold.create_project(temporary / "project", workspace_context=context)
        for target, source in sources.items():
            shutil.copyfile(ASSETS / source, staged / target)
        readme = staged / "README.md"
        readme.write_text(readme.read_text(encoding="utf-8").replace(
            "../../templates/PROJECT_GUIDE.md", "PROJECT_GUIDE.md"), encoding="utf-8")
        (staged / "design_brief.json").write_text(json.dumps(brief, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        (staged / "recipe-input.json").write_text(json.dumps(spec, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        scaffold.workspace.preflight(destination, context=context, input_path=input_path,
                                     temporary_paths=(temporary, staged))
        destination.mkdir()
        for source in staged.iterdir():
            shutil.move(str(source), str(destination / source.name))
    finally:
        shutil.rmtree(temporary)
    return {"status": "source_generated_not_built", "project": str(destination),
            "recipe": "drilled-plate-v1", "geometry_executed": False, "approved": False,
            "workspace": context,
            "files": {name: hashlib.sha256((destination / name).read_bytes()).hexdigest()
                      for name in (*sources, "design_brief.json", "recipe-input.json")},
            "next": "Use the approved interpreter and generated README; qualify/verify actual exports separately"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = generate(args.input, args.destination)
    except (OSError, UnicodeError, ValueError, TypeError, OverflowError) as error:
        print(json.dumps({"status": "failed", "error": str(error), "approved": False}), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
