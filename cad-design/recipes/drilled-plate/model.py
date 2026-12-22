"""Tracked plate geometry from the authoritative sourced brief, not recipe defaults."""

import argparse
from pathlib import Path
import sys
import webbrowser

from cadkit import Assembly, Instance, Part
from cadkit.geometry import plate_with_holes
from cadkit.preview import export_preview
from cadkit.revision import make_snapshot, require_modeling_ready
from plate_spec import from_brief, object_json


ROOT = Path(__file__).resolve().parent
DEFAULT_BRIEF = ROOT / "design_brief.json"


def load_brief(path=DEFAULT_BRIEF):
    brief = object_json(Path(path).read_text(encoding="utf-8"))
    if not isinstance(brief, dict) or type(brief.get("schema_version")) is not int or brief["schema_version"] != 1:
        raise ValueError("Brief schema_version must be integer 1")
    require_modeling_ready(brief)
    dimensions = from_brief(brief)
    if not isinstance(brief.get("assumptions"), list) or not all(
            isinstance(item, str) and item.strip() for item in brief["assumptions"]):
        raise ValueError("Brief assumptions must be explicit nonempty strings")
    return brief, dimensions


def build(brief_path=DEFAULT_BRIEF):
    brief, (width, depth, thickness, holes) = load_brief(brief_path)
    assumptions = list(brief["assumptions"])
    assumptions += [f"{name}: {fact['value']} {fact['unit']} ({fact['status']}; {fact['source']})."
                    for name, fact in sorted(brief["dimensions"].items())
                    if fact["status"] in ("assumed", "estimated")]
    assembly = Assembly(
        brief["name"], brief["coordinate_system"], assumptions=assumptions,
        parameters={"stage": brief["stage"], "intent": brief["intent"], "dimensions": brief["dimensions"],
                    "dimensions_mm": {"width": width, "depth": depth, "plate_thickness": thickness},
                    "recipe": brief["recipe"]},
        revision=make_snapshot(brief),
    )
    assembly.add_part(Part("plate", plate_with_holes(width, depth, thickness, holes),
                           "Drilled plate", "Unspecified", "#a9c5db",
                           notes="Nominal circular through holes; no fabrication approval."))
    assembly.add_instance(Instance("plate", "plate"))
    return assembly


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", type=Path, default=DEFAULT_BRIEF)
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--viewer-backend", choices=("lightweight", "embedded"), default="lightweight")
    parser.add_argument("--viewer-assets", type=Path)
    parser.add_argument("--previous-output", type=Path)
    args = parser.parse_args()
    try:
        _assembly, result = export_preview(lambda: build(args.brief), args.output,
            viewer_backend=args.viewer_backend, viewer_assets=args.viewer_assets,
            previous_output=args.previous_output, brief_path=args.brief)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Exported tracked preview to {result}; preview is not validation or approval.")
    if args.open and not webbrowser.open((result / "review.html").as_uri()):
        print(f"Browser did not open; use {result / 'review.html'}", file=sys.stderr)


if __name__ == "__main__":
    main()
