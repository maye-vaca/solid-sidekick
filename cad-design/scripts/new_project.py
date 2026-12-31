"""Create a self-contained CAD starter in a new directory without overwriting files."""

import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import uuid


SKILL_ROOT = Path(__file__).absolute().parents[1]

_SPEC = importlib.util.spec_from_file_location(
    "cadkit_workspace_preflight", SKILL_ROOT / "scripts" / "foundation" / "cadkit" / "workspace.py")
workspace = importlib.util.module_from_spec(_SPEC)
exec(compile(Path(_SPEC.origin).read_bytes(), _SPEC.origin, "exec"), workspace.__dict__)


def preflight_resources():
    foundation = SKILL_ROOT / "scripts" / "foundation"
    templates = SKILL_ROOT / "templates"
    required = [
        foundation / "cadkit" / name
        for name in ("__init__.py", "assembly.py", "geometry.py", "viewer.py", "scene.py",
                     "embedded.py", "validation.py", "preview.py", "revision.py", "timing.py", "review.py",
                     "regions.py", "incremental.py", "drawing.py", "checkpoint.py", "construction.py",
                     "manufacturing.py", "bambu.py", "execution.py", "workspace.py",
                     "review_server.py", "__main__.py", "brief.py", "status.py", "doctor.py", "errors.py", "fit.py")
    ] + [foundation / name for name in (
        "requirements.txt", "dependency-baselines.json",
        "constraints-cpython-3.12.10-windows-arm64.txt",
    )] + [
        templates / name for name in ("model.py", "design_brief.json", "test_model.py",
                                     "checks.py", "validate.py", "README.md", "PROJECT_GUIDE.md", "drawing-settings.json",
                                     "serve_review.py", ".gitignore")
    ]
    for source in required:
        workspace.checked_path(source)
        if not source.is_file():
            raise FileNotFoundError(f"Skill bundle is incomplete: {source}")
    return required


def create_project(destination, *, workspace_context=None):
    workspace.checked_path(__file__)
    context = workspace.for_skill(SKILL_ROOT) if workspace_context is None else workspace_context
    destination = workspace.preflight(destination, context=context)
    required = preflight_resources()
    staged = destination.parent / f".cad-starter-{uuid.uuid4().hex}"
    workspace.preflight(destination, context=context, temporary_paths=(staged,))
    destination.parent.mkdir(parents=True, exist_ok=True)
    staged.mkdir()
    try:
        for source in required:
            relative = Path("cadkit") / source.name if source.parent.name == "cadkit" else Path(source.name)
            target = staged / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        binding = workspace.pointer(context)
        if binding is not None:
            (staged / workspace.PROJECT_POINTER).write_text(
                json.dumps(binding, indent=2) + "\n", encoding="utf-8")
        # A competing creator must not turn this into an overwrite on POSIX.
        workspace.preflight(destination, context=context, temporary_paths=(staged,))
        destination.mkdir()
        for source in staged.iterdir():
            shutil.move(str(source), str(destination / source.name))
    finally:
        shutil.rmtree(staged, ignore_errors=True)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New project folder; must not already exist")
    args = parser.parse_args()
    try:
        destination = create_project(args.destination)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Created CAD starter: {destination}")
    print("This is an illustrative riser, not your design. Read README.md before adapting it.")
    print("No packages installed and no model code executed.")
    print("Workspace: " + json.dumps(workspace.for_skill(SKILL_ROOT)))


if __name__ == "__main__":
    main()
