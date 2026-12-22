"""Independent direct-solid and bore/material requirements, not model helper calls."""

from pathlib import Path

import manifold3d as m

from cadkit.validation import boolean_volume
from plate_spec import from_brief, object_json


def check(context):
    brief = object_json(Path(__file__).with_name("design_brief.json").read_text(encoding="utf-8"))
    width, depth, thickness, holes = from_brief(brief)
    context.require(set(context.local) == {"plate"} and set(context.placed) == {"plate"},
                    "Expected exactly one part and one plate instance")
    context.expect_bounds("plate", [[0, 0, 0], [width, depth, thickness]])
    actual = context.solids["plate"]
    context.require(actual.genus() == len(holes), "Wrong through-hole count or topology")
    nominal = m.Manifold.cube((width, depth, thickness))
    for index, (x, y, diameter) in enumerate(holes, 1):
        radius = diameter / 2
        nominal -= m.Manifold.cylinder(thickness + 2, radius, circular_segments=96).translate((x, y, -1))
        probe = m.Manifold.cylinder(thickness, radius * .9999, circular_segments=96).translate((x, y, 0))
        context.require(boolean_volume(actual ^ probe, f"hole {index} full-thickness probe") < 1e-7,
                        f"Hole {index}: required through bore is blocked, undersized or misplaced")
    difference = boolean_volume((actual - nominal) + (nominal - actual), "Independent plate/material difference")
    context.require(difference < 1e-5,
                    "Plate shape, sharp corners, hole size/position or retained material differs from brief")
    return {"requirements": "One sharp rectangular plate; explicit circular through holes and retained material",
            "holes": len(holes), "through_bore_probes": len(holes),
            "nominal_solid_difference_mm3": difference, "manufacturing_approval": False}
