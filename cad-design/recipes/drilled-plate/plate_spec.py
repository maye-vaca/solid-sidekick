"""Strict, standard-library input and authoritative brief contract for one recipe."""

import hashlib
import json
import math
import re


STATUSES = ("measured", "confirmed", "assumed", "estimated")


def text(value, name, maximum):
    if (not isinstance(value, str) or not value.strip() or len(value) > maximum
            or any(ord(char) < 32 for char in value)):
        raise ValueError(f"{name} must be nonempty single-line text <= {maximum} characters")
    return value


def positive(value, name):
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be a finite positive number, not bool/string")
    try:
        valid = math.isfinite(value) and value > 0
    except OverflowError as error:
        raise ValueError(f"{name} is too large") from error
    if not valid:
        raise ValueError(f"{name} must be a finite positive number")
    return value


def object_json(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate input key: {key}")
            result[key] = value
        return result

    def invalid(value):
        raise ValueError(f"Nonfinite JSON number: {value}")

    return json.loads(data, object_pairs_hook=unique, parse_constant=invalid)


def layout(width, depth, thickness, holes):
    for name, value in (("width", width), ("depth", depth), ("thickness", thickness)):
        positive(value, name)
    if not isinstance(holes, list) or not 1 <= len(holes) <= 64:
        raise ValueError("Provide 1-64 explicit separate circular through holes")
    for index, (x, y, diameter) in enumerate(holes):
        for name, value in (("x", x), ("y", y), ("diameter", diameter)):
            positive(value, f"hole {index + 1} {name}")
        radius = diameter / 2
        if not (radius < x < width - radius and radius < y < depth - radius):
            raise ValueError(f"Hole {index + 1} must fit strictly inside plate edges")
        for previous in holes[:index]:
            if math.hypot(x - previous[0], y - previous[1]) <= (diameter + previous[2]) / 2:
                raise ValueError("Holes must be separate, not overlapping or tangent")
    return width, depth, thickness, holes


def validate_spec(spec):
    keys = {"name", "source", "status", "unit", "width", "depth", "thickness", "hole_type", "holes"}
    if not isinstance(spec, dict) or set(spec) != keys:
        raise ValueError("Input must contain exactly the documented drilled-plate schema keys")
    text(spec["name"], "name", 160)
    text(spec["source"], "source", 1000)
    if spec["status"] not in STATUSES or spec["unit"] not in ("mm", "in"):
        raise ValueError("Explicit supported status and mm/in unit required")
    if spec["hole_type"] != "through":
        raise ValueError("Only explicit circular through holes are supported; no blind/clamp recipe")
    if not isinstance(spec["holes"], list):
        raise ValueError("holes must be a list")
    for hole in spec["holes"]:
        if not isinstance(hole, dict) or set(hole) != {"x", "y", "diameter"}:
            raise ValueError("Each hole needs exactly x, y and diameter")
    factor = 25.4 if spec["unit"] == "in" else 1
    values = [positive(spec[name], name) * factor for name in ("width", "depth", "thickness")]
    holes = [tuple(positive(hole[name], name) * factor for name in ("x", "y", "diameter"))
             for hole in spec["holes"]]
    return layout(*values, holes)


def make_brief(spec):
    validate_spec(spec)
    values = {"width": spec["width"], "depth": spec["depth"], "plate_thickness": spec["thickness"]}
    for index, hole in enumerate(spec["holes"], 1):
        values.update({f"hole_{index}_{name}": hole[name] for name in ("x", "y", "diameter")})
    dimensions = {name: {"value": value, "unit": spec["unit"], "status": spec["status"],
                         "source": spec["source"]} for name, value in values.items()}
    return {
        "schema_version": 1, "name": spec["name"],
        "intent": "One sharp rectangular plate with explicitly sourced circular through holes.",
        "stage": "concept", "decisions": {},
        "deliverable": {"status": "selected", "target": spec["name"],
                        "outputs": ["Source", "STL", "GLB", "Tracked offline review"],
                        "sequence": ["Check sourced requirements", "Qualify actual exports", "Review"],
                        "source": spec["source"]},
        "coordinate_system": "Millimetres; lower-front-left origin. +X width/right, +Y depth/back, +Z thickness/up.",
        "recipe": {"id": "drilled-plate-v1", "hole_count": len(spec["holes"]), "hole_type": "through",
                   "input_sha256": hashlib.sha256(json.dumps(spec, sort_keys=True, allow_nan=False).encode()).hexdigest()},
        "revision": {"schema_version": 1, "id": "initial", "parent_id": None, "ancestors": [],
                     "delta": "Initial opt-in drilled-plate source; no approval claimed",
                     "preserve": [], "dependencies": {name: ["parts.plate"] for name in dimensions},
                     "superseded_facts": [], "open_decisions": [], "user_approval": None},
        "dimensions": dimensions,
        "assumptions": ["Nominal sharp plate and circular through holes only; no fit, strength or fabrication approval.",
                        "Display material is unspecified; it is not an engineering material specification."],
    }


def from_brief(brief):
    recipe = brief.get("recipe")
    if (not isinstance(recipe, dict)
            or set(recipe) != {"id", "hole_count", "hole_type", "input_sha256"}
            or recipe["id"] != "drilled-plate-v1" or recipe["hole_type"] != "through"
            or type(recipe["hole_count"]) is not int or not 1 <= recipe["hole_count"] <= 64
            or not isinstance(recipe["input_sha256"], str)
            or re.fullmatch(r"[a-f0-9]{64}", recipe["input_sha256"]) is None):
        raise ValueError("Unsupported drilled-plate recipe metadata; topology changes require source/check review")
    count = recipe["hole_count"]
    names = {"width", "depth", "plate_thickness"} | {
        f"hole_{index}_{name}" for index in range(1, count + 1) for name in ("x", "y", "diameter")}
    entries = brief.get("dimensions")
    if not isinstance(entries, dict) or set(entries) != names:
        raise ValueError("Authoritative brief dimension set does not match recipe topology")
    values = {}
    for name, entry in entries.items():
        if (not isinstance(entry, dict) or set(entry) != {"value", "unit", "status", "source"}
                or entry["unit"] not in ("mm", "in") or entry["status"] not in STATUSES):
            raise ValueError(f"Invalid sourced dimension: {name}")
        text(entry["source"], name + " source", 1000)
        values[name] = positive(entry["value"], name) * (25.4 if entry["unit"] == "in" else 1)
    holes = [tuple(values[f"hole_{index}_{name}"] for name in ("x", "y", "diameter"))
             for index in range(1, count + 1)]
    return layout(values["width"], values["depth"], values["plate_thickness"], holes)
