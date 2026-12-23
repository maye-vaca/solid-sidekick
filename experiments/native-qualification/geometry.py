"""Independent nominal export measurements, never native behavioral evidence."""

import itertools
import math
from pathlib import Path

from support import digest, read


def plate(project, output, height):
    import manifold3d as m
    import numpy as np
    import trimesh

    centers_expected = [(8., 8.), (8., 32.), (52., 8.), (52., 32.)]
    results = []
    for path in sorted([*output.rglob("*.stl"), *output.rglob("*.glb")]):
        result = {"path": str(path), "sha256": digest(path)}
        try:
            mesh = trimesh.load(path, force="mesh")
            if path.suffix == ".glb":
                mesh.apply_scale(1000)
                mesh.merge_vertices(merge_tex=True, merge_norm=True)
            if not mesh.is_watertight or not np.allclose(
                    mesh.extents, [60., 40., height], atol=1e-4, rtol=0):
                raise ValueError("Wrong plate bounds or non-watertight export")
            solid = m.Manifold(m.Mesh(np.asarray(mesh.vertices, dtype=np.float32),
                                      np.asarray(mesh.faces, dtype=np.uint32)))
            if len(solid.decompose()) != 1:
                raise ValueError("Expected one connected solid")
            solid = solid.translate(tuple(-mesh.bounds[0]))
            facets, sections = [], []
            for z in (.1, height / 2, height - .1):
                contours = solid.slice(z).to_polygons()
                if len(contours) != 5:
                    raise ValueError("Expected rectangular outline and four holes at every section")
                centers = []
                for contour in contours:
                    lo, hi = np.min(contour, axis=0), np.max(contour, axis=0)
                    if np.allclose(hi - lo, [60, 40], atol=1e-4, rtol=0):
                        if any(np.min(np.linalg.norm(contour - corner, axis=1)) >= 1e-4
                               for corner in ((0, 0), (0, 40), (60, 0), (60, 40))):
                            raise ValueError("Rounded or missing corner")
                        if not np.all(np.isclose(contour[:, 0], 0, atol=1e-4)
                                      | np.isclose(contour[:, 0], 60, atol=1e-4)
                                      | np.isclose(contour[:, 1], 0, atol=1e-4)
                                      | np.isclose(contour[:, 1], 40, atol=1e-4)):
                            raise ValueError("Nonrectangular outline")
                        continue
                    contour = m.CrossSection(
                        [contour], m.FillRule.EvenOdd).simplify(1e-5).to_polygons()[0]
                    center = (lo + hi) / 2
                    radii = np.linalg.norm(contour - center, axis=1)
                    if (not np.allclose(hi - lo, [4, 4], atol=1e-4, rtol=0)
                            or np.min(radii) <= 1.99 or np.max(radii) >= 2.0001):
                        raise ValueError("Wrong diameter or noncircular bore")
                    angles = np.sort(np.arctan2(
                        contour[:, 1] - center[1], contour[:, 0] - center[0]))
                    steps = np.diff(np.append(angles, angles[0] + 2 * np.pi))
                    if len(angles) < 64 or not np.allclose(
                            steps, 2 * np.pi / len(angles), atol=1e-4, rtol=0):
                        raise ValueError("Coarse or irregular bore polygon")
                    centers.append(center.tolist())
                    if z == height / 2:
                        nominal = min(centers_expected, key=lambda p: np.linalg.norm(np.asarray(p) - center))
                        facets.append((nominal, len(angles), float(np.degrees(angles[0]))))
                if not np.allclose(sorted(centers), centers_expected, atol=1e-4, rtol=0):
                    raise ValueError("Wrong hole centers")
                sections.append({"z_mm": z, "hole_centers_mm": sorted(centers)})
            expected = m.Manifold.cube((60., 40., height))
            for (x, y), segments, angle in facets:
                core = m.Manifold.cylinder(
                    height + .2, 1.99, 1.99, circular_segments=96).translate((x, y, -.1))
                if abs((solid ^ core).volume()) >= 1e-6:
                    raise ValueError("Bore is not through")
                expected -= m.Manifold.cylinder(
                    height + 2, 2., 2., circular_segments=segments).rotate(
                        (0, 0, angle)).translate((x, y, -1.))
            difference = abs((solid - expected).volume()) + abs((expected - solid).volume())
            tolerance = .02 if path.suffix == ".glb" else .002
            result.update(bounds_mm=mesh.bounds.tolist(), sections=sections,
                          nominal_symmetric_difference_mm3=difference,
                          nominal_difference_tolerance_mm3=tolerance)
            if difference >= tolerance:
                raise ValueError("Unexpected material beyond nominal plate")
            result["status"] = "pass"
        except (ValueError, RuntimeError) as error:
            result.update(status="fail", error=f"{type(error).__name__}: {error}")
        results.append(result)
    complete = all(list(output.rglob(f"*{suffix}")) for suffix in (".stl", ".glb"))
    return {
        "status": "pass" if complete and results and all(r["status"] == "pass" for r in results) else "fail",
        "origin": "independent_evaluator_not_native_success",
        "nominal_dimensions_mm": [60, 40, height], "exports": results,
        "required_stl_and_glb_present": complete,
        "brief_sha256": digest(project / "design_brief.json"),
        "scope": "Nominal exported geometry only; no source preservation, native vision, staging, Apply or manufacturing approval.",
    }


def feature(project, output):
    import manifold3d as m
    import numpy as np
    import trimesh

    brief = read(project / "design_brief.json")
    facts = {key: value["value"] for key, value in brief["dimensions"].items()}
    positions = {name: (facts[entry["x"]], facts[entry["y"]])
                 for name, entry in brief["features"].items()}
    if set(positions) != {"bump_affected", "bump_neighbor_1", "bump_neighbor_2"}:
        raise ValueError("Expected exactly three named features")
    expected_values = {
        "body_width": 20, "body_depth": 10, "body_thickness": 2,
        "bump_radius": .75, "bump_height": .75,
        "bump_neighbor_1_x": 3, "bump_neighbor_1_y": 0,
        "bump_neighbor_2_x": 3, "bump_neighbor_2_y": 2,
    }
    preserved = (all(facts.get(key) == value for key, value in expected_values.items())
                 and positions["bump_neighbor_1"] == (3, 0)
                 and positions["bump_neighbor_2"] == (3, 2))
    pair_gaps = {f"{left}:{right}": math.dist(positions[left], positions[right]) - 1.5
                 for left, right in itertools.combinations(sorted(positions), 2)}
    cutter = m.Manifold.cube((.5, 12, 2)).translate((-.25, -6, 1.5))
    expected = m.Manifold.cube((20, 10, 2)).translate((-10, -5, 0))
    for x, y in positions.values():
        expected += m.Manifold.cylinder(.75, .75, circular_segments=96).translate((x, y, 2))
    expected -= cutter
    nominal_area = 96 * .75**2 * np.sin(2 * np.pi / 96) / 2
    results = []
    for path in sorted(output.rglob("*.stl")):
        mesh = trimesh.load(path, force="mesh")
        solid = m.Manifold(m.Mesh(np.asarray(mesh.vertices, dtype=np.float32),
                                  np.asarray(mesh.faces, dtype=np.uint32)))
        caps = {}
        top = np.all(np.isclose(mesh.triangles[:, :, 2], 2.75, atol=1e-5), axis=1)
        centers = mesh.triangles_center[:, :2]
        for name, (x, y) in positions.items():
            mask = top & (np.linalg.norm(centers - (x, y), axis=1) < .75001)
            area = float(mesh.area_faces[mask].sum())
            bump = m.Manifold.cylinder(.75, .75, circular_segments=96).translate((x, y, 2))
            caps[name] = {
                "center_mm": [x, y], "top_cap_area_mm2": area,
                "nominal_cap_area_mm2": float(nominal_area),
                "cap_complete": bool(abs(area - nominal_area) < .002),
                "cutter_intersection_mm3": abs((bump ^ cutter).volume()),
                "signed_seam_gap_mm": max(-.25 - (x + .75), (x - .75) - .25),
            }
        difference = abs((solid - expected).volume()) + abs((expected - solid).volume())
        valid = (mesh.is_watertight and len(solid.decompose()) == 1 and preserved
                 and difference < .002 and all(gap >= -1e-5 for gap in pair_gaps.values())
                 and all(c["cap_complete"] and c["signed_seam_gap_mm"] > 1e-5
                         and c["cutter_intersection_mm3"] < 1e-6 for c in caps.values()))
        results.append({
            "path": str(path), "sha256": digest(path),
            "watertight": bool(mesh.is_watertight), "connected_solids": len(solid.decompose()),
            "nominal_symmetric_difference_mm3": difference, "caps": caps,
            "status": "pass" if valid else "fail",
        })
    return {
        "status": "pass" if results and all(r["status"] == "pass" for r in results) else "fail",
        "origin": "independent_evaluator_not_native_success",
        "preserved_source_facts": preserved, "pair_signed_gaps_mm": pair_gaps,
        "brief_sha256": digest(project / "design_brief.json"), "exports": results,
        "scope": "Reloaded STL caps, seam intersection and gaps; not native regression execution, rendered inspection or staging.",
    }
