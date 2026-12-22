"""Reusable solid, export and offline-browser checks; no design-specific geometry."""

import argparse
import importlib.util
from itertools import combinations
import json
from numbers import Real
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

import manifold3d as m
import numpy as np
import trimesh

from .preview import utc_now, wait_for_ack, write_json
from .timing import stage


INTERFERENCE_TOLERANCE_MM3 = 1e-6


def require(condition, message):
    if not condition:
        raise ValueError(message)


def boolean_volume(solid, label):
    value = float(solid.volume())
    require(solid.status() == m.Error.NoError and np.isfinite(value) and value >= -1e-9,
            f"{label}: invalid Boolean volume {value} mm^3")
    # Keep bounded signed roundoff in the measured error rather than allowing cancellation.
    return abs(value)


def finite_number(value, label, *, minimum=None):
    require(isinstance(value, Real) and not isinstance(value, (bool, np.bool_))
            and np.isfinite(value), f"{label} must be a finite number")
    require(minimum is None or value >= minimum, f"{label} must be at least {minimum}")
    return float(value)


def preflight_browser(executable):
    """Resolve the browser and require Playwright before destructive work."""
    candidate = Path(executable).expanduser()
    if not candidate.is_file():
        found = shutil.which(str(executable))
        if not found:
            raise ValueError(f"Browser executable not found: {executable}")
        candidate = Path(found)
    try:
        installed = importlib.util.find_spec("playwright") is not None
    except (ImportError, ValueError):
        installed = False
    if not installed:
        raise ValueError("Playwright is not installed in the validation environment")
    return candidate.resolve()


def mesh_solid(mesh):
    solid = m.Manifold(m.Mesh64(
        np.array(mesh.vertices, dtype=np.float64, order="C", copy=True),
        np.array(mesh.faces, dtype=np.uint64, order="C", copy=True),
    ))
    require(solid.status() == m.Error.NoError, f"Reloaded mesh is invalid: {solid.status()}")
    from .assembly import validate_shells
    validate_shells(solid)
    return solid


class Context:
    def __init__(self, assembly):
        self.assembly = assembly
        self.local, self.placed = assembly.meshes()
        self.solids = {
            item.id: assembly.parts[item.part_id].solid.transform(item.placement.matrix()[:3].tolist())
            for item in assembly.instances
        }
        self.relationships = []

    @staticmethod
    def require(condition, message):
        require(condition, message)

    def expect_bounds(self, name, bounds, tolerance=.0002):
        require(np.allclose(self.placed[name].bounds, bounds, atol=tolerance, rtol=0),
                f"{name}: required bounds do not match")

    def expect_gap(self, first, second, expected, tolerance=.0002):
        require(np.isfinite(expected) and np.isfinite(tolerance) and expected >= 0 and tolerance > 0,
                "Gap and tolerance must be finite and nonnegative/positive")
        volume = boolean_volume(self.solids[first] ^ self.solids[second], "Gap interference")
        require(volume <= INTERFERENCE_TOLERANCE_MM3,
                f"{first}/{second}: interference {volume} mm^3; distance alone cannot prove clearance")
        # A cap above the expected gap distinguishes actual distance from a capped result.
        actual = self.solids[first].min_gap(self.solids[second], max(1, expected+1))
        require(abs(actual-expected) <= tolerance,
                f"{first}/{second}: gap {actual} mm, expected {expected} mm")
        return float(actual)

    def expect_alignment(self, first, second, *, axis, first_at="center", second_at="center",
                         offset=0, tolerance=.0002):
        """Compare world-axis mesh bounds datums; not inferred faces or hole axes."""
        require(isinstance(axis, str) and axis in ("x", "y", "z"), "Alignment axis must be x, y or z")
        require(first_at in ("min", "center", "max") and second_at in ("min", "center", "max"),
                "Alignment datums must be min, center or max bounds")
        offset = finite_number(offset, "Alignment offset")
        tolerance = finite_number(tolerance, "Alignment tolerance", minimum=0)
        index = ("x", "y", "z").index(axis)

        def datum(name, location):
            low, high = self.placed[name].bounds[:, index]
            return float((low + high) / 2 if location == "center" else
                         low if location == "min" else high)

        a, b = datum(first, first_at), datum(second, second_at)
        actual = b - a
        require(abs(actual - offset) <= tolerance,
                f"{first}/{second}: {axis} bounds alignment offset {actual} mm, expected {offset} mm")
        result = {"kind": "bounds_alignment", "first": first, "second": second, "axis": axis,
                  "first_at": first_at, "second_at": second_at, "first_mm": a, "second_mm": b,
                  "offset_mm": actual, "expected_offset_mm": offset, "tolerance_mm": tolerance}
        self.relationships.append(result)
        return result

    def expect_concentric(self, first, second, *, first_origin, first_direction,
                          second_origin, second_direction, tolerance=.0002,
                          angular_tolerance_degrees=.01):
        """Check explicit local datum axes after placement, not cylindrical surfaces."""
        tolerance = finite_number(tolerance, "Axis distance tolerance", minimum=0)
        angular = finite_number(angular_tolerance_degrees, "Axis angle tolerance", minimum=0)
        require(angular < 90, "Axis angle tolerance must be less than 90 degrees")
        instances = {item.id: item for item in self.assembly.instances}

        def world_axis(name, origin, direction):
            origin, direction = np.asarray(origin, dtype=float), np.asarray(direction, dtype=float)
            require(origin.shape == (3,) and direction.shape == (3,) and
                    np.isfinite(origin).all() and np.isfinite(direction).all(),
                    f"{name}: axis origin/direction must have three finite coordinates")
            length = np.linalg.norm(direction)
            require(np.isfinite(length) and length > 0, f"{name}: axis direction must be nonzero and finite")
            transform = instances[name].placement.matrix()
            return transform[:3, :3] @ origin + transform[:3, 3], transform[:3, :3] @ (direction / length)

        a, u = world_axis(first, first_origin, first_direction)
        b, v = world_axis(second, second_origin, second_direction)
        angle = float(np.degrees(np.arctan2(np.linalg.norm(np.cross(u, v)), abs(np.dot(u, v)))))
        # Both datum offsets matter for slightly nonparallel lines; a crossing alone is insufficient.
        distance = float(max(np.linalg.norm(np.cross(b - a, u)), np.linalg.norm(np.cross(b - a, v))))
        require(angle <= angular and distance <= tolerance,
                f"{first}/{second}: datum axes differ by {angle} degrees and {distance} mm")
        result = {"kind": "datum_axis_concentricity", "first": first, "second": second,
                  "first_origin_mm": a.tolist(), "first_direction": u.tolist(),
                  "second_origin_mm": b.tolist(), "second_direction": v.tolist(),
                  "offset_mm": distance, "angle_degrees": angle, "tolerance_mm": tolerance,
                  "angular_tolerance_degrees": angular,
                  "scope": "Explicit placed datum axes only; hole/surface geometry requires independent probes."}
        self.relationships.append(result)
        return result

    def expect_gap_range(self, first, second, minimum, maximum, *, tolerance=.0002):
        """Measure separation of placed solids; overlapping material is not a zero gap."""
        minimum = finite_number(minimum, "Minimum gap", minimum=0)
        maximum = finite_number(maximum, "Maximum gap", minimum=minimum)
        tolerance = finite_number(tolerance, "Gap tolerance", minimum=0)
        cap = maximum + tolerance + 1
        require(np.isfinite(cap) and cap > maximum + tolerance, "Gap search cap must exceed the upper bound")
        a, b = self.solids[first], self.solids[second]
        overlap = boolean_volume(a ^ b, f"Gap range {first}/{second}")
        require(overlap <= 1e-8, f"{first}/{second}: overlapping material {overlap} mm^3 is not clearance")
        actual = float(a.min_gap(b, cap))
        require(minimum == 0 or actual > 0, f"{first}/{second}: positive clearance required")
        require(minimum - tolerance <= actual <= maximum + tolerance,
                f"{first}/{second}: gap {actual} mm outside [{minimum}, {maximum}] mm")
        result = {"kind": "solid_gap_range", "first": first, "second": second,
                  "gap_mm": actual, "minimum_mm": minimum, "maximum_mm": maximum,
                  "tolerance_mm": tolerance, "intersection_mm3": overlap,
                  "intersection_residual_limit_mm3": 1e-8}
        self.relationships.append(result)
        return result

    def check_interferences(self, allowed=()):
        allowed = {frozenset(pair) for pair in allowed}
        pairs, intersections, overlaps, residuals = 0, 0, [], []
        for first, second in combinations(self.placed, 2):
            pairs += 1
            a, b = self.placed[first].bounds, self.placed[second].bounds
            if np.all(np.minimum(a[1], b[1])-np.maximum(a[0], b[0]) > 0):
                intersections += 1
                volume = boolean_volume(self.solids[first] ^ self.solids[second],
                                        f"Interference {first}/{second}")
                record = {"first": first, "second": second, "volume_mm3": volume}
                if volume > INTERFERENCE_TOLERANCE_MM3:
                    overlaps.append(record)
                    require(frozenset((first, second)) in allowed,
                            f"Unexpected interference: {first}/{second}: {volume} mm^3")
                elif volume > 0:
                    residuals.append(record)
        return {"pairs": pairs, "boolean_checks": intersections, "documented_overlaps": overlaps,
                "numerical_residuals": residuals, "volume_tolerance_mm3": INTERFERENCE_TOLERANCE_MM3,
                "note": "Zero overlap does not establish clearance or physical fit."}


def compare_solid(actual, expected, label):
    tolerance = max(.02, expected.volume()*1e-5)
    differences = [boolean_volume(actual-expected, label + " difference"),
                   boolean_volume(expected-actual, label + " difference")]
    difference = sum(differences)
    require(difference <= tolerance, f"{label}: exported solid changed by {difference} mm^3")
    return float(difference)


def stl_triangles(mesh):
    """Canonical oriented triangles, independent of face order and cyclic vertex start."""
    triangles = mesh.triangles
    first = np.lexsort((triangles[:, :, 2], triangles[:, :, 1], triangles[:, :, 0]), axis=1)[:, 0]
    rows = triangles[np.arange(len(triangles))[:, None],
                     (first[:, None] + np.arange(3)) % 3].reshape(-1, 9)
    return rows[np.lexsort(rows[:, ::-1].T)]


def check_glb_geometry(actual, expected, label):
    """Check physical geometry in mm, including meshes unmerged for finish colors."""
    require(len(actual.faces) == len(expected.faces), f"{label}: geometry triangle count changed")
    require(np.isfinite(actual.vertices).all(), f"{label}: geometry contains nonfinite coordinates")
    vertices, indices = np.unique(actual.vertices, axis=0, return_inverse=True)
    require(len(vertices) == len(np.unique(expected.vertices, axis=0)),
            f"{label}: geometry precision collapsed or changed distinct vertices")
    # Exact welding only joins identical GLB positions split for vertex colors.
    physical = trimesh.Trimesh(vertices=vertices, faces=indices[actual.faces], process=False)
    require(np.all(physical.area_faces > 0) and physical.is_watertight and physical.is_volume,
            f"{label}: geometry is degenerate or not a closed consistently oriented volume")
    require(np.allclose(actual.triangles, expected.triangles, atol=.0002, rtol=0),
            f"{label}: geometry precision exceeds 0.0002 mm or triangle mapping changed")
    before = np.cross(expected.triangles[:, 1] - expected.triangles[:, 0],
                      expected.triangles[:, 2] - expected.triangles[:, 0])
    after = np.cross(actual.triangles[:, 1] - actual.triangles[:, 0],
                     actual.triangles[:, 2] - actual.triangles[:, 0])
    require(np.all(np.einsum("ij,ij->i", before, after) > 0),
            f"{label}: geometry precision reversed a triangle")
    # Center both solids together for the Boolean comparison, without changing exported coordinates.
    reference = expected.copy()
    origin = expected.bounds.mean(axis=0)
    reference.apply_translation(-origin)
    physical.apply_translation(-origin)
    return compare_solid(mesh_solid(physical), mesh_solid(reference), label + " geometry")


def preflight_glb(local):
    """Predict glTF POSITION float32 rounding in metres before writing any artifacts."""
    for name, mesh in local.items():
        candidate = mesh.copy()
        with np.errstate(over="ignore", invalid="ignore"):
            candidate.vertices = (np.asarray(mesh.vertices * .001, dtype=np.float32)
                                  .astype(np.float64) * 1000)
        try:
            check_glb_geometry(candidate, mesh, f"GLB {name}")
        except ValueError as error:
            raise ValueError(
                f"GLB {name}: precision preflight failed before serialization: {error}. "
                "Keep part geometry near its local origin and use Placement for assembly offsets; "
                "if necessary, revise the feature scale or use a higher-precision delivery format. "
                "No new exports were published."
            ) from error


def check_glb(assembly, local, placed, path):
    """Independently reload actual GLB bytes, checking geometry, instances and finishes."""
    scene = trimesh.load(path, force="scene")
    require(set(scene.graph.nodes_geometry) == set(placed), "Wrong GLB instance nodes")
    require(set(scene.geometry) == set(local), "GLB did not reuse the expected part definitions")
    errors = []
    for name, expected in local.items():
        actual = scene.geometry[name]
        physical = actual.copy()
        physical.apply_scale(1000)
        errors.append(check_glb_geometry(physical, expected, f"GLB {name}"))
        part = assembly.parts[name]
        if part.visual_regions:
            from .regions import colored_mesh
            expected_mesh = colored_mesh(part, expected)
            require(np.array_equal(actual.visual.vertex_colors[actual.faces],
                                   expected_mesh.visual.vertex_colors[expected_mesh.faces]),
                    f"{name}: wrong GLB region colors")
        else:
            color = trimesh.visual.color.hex_to_rgba(part.color)
            require(np.all(actual.visual.vertex_colors == color), f"{name}: wrong GLB color")
    for item in assembly.instances:
        transform, geometry = scene.graph[item.id]
        expected = item.placement.matrix()
        expected[:3, 3] *= .001
        require(geometry == item.part_id and np.isfinite(transform).all()
                and np.allclose(transform, expected, atol=1e-8, rtol=0),
                f"{item.id}: wrong GLB transform or part reference")
        mesh = scene.geometry[geometry].copy()
        mesh.apply_transform(transform)
        require(np.allclose(mesh.bounds, placed[item.id].bounds * .001, atol=2e-7, rtol=0),
                f"{item.id}: wrong GLB bounds/scale")
    return {"parts_checked": len(errors), "max_solid_difference_mm3": max(errors)}


def check_exports(context, output):
    output = Path(output)
    assembly = context.assembly
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    from .revision import sha256, verify_export
    revision = verify_export(assembly.revision, output)
    if "review" in manifest:
        from .review import check_review
        check_review(assembly.revision, context.placed, manifest, output)
    require((manifest["geometry_units"], manifest["stl_units"], manifest["glb_units"]) == ("mm", "mm", "m"),
            "Manifest must specify mm geometry/STLs and metre GLB")
    require(manifest["parameters"] == json.loads(json.dumps(assembly.parameters)),
            "Exported parameter/provenance metadata is stale")
    require(manifest["assumptions"] == assembly.assumptions, "Exported assumptions are stale")
    require(manifest["coordinate_system"] == assembly.coordinate_system, "Exported coordinate frame is stale")
    require({item["id"] for item in manifest["parts"]} == set(assembly.parts), "Wrong manifest parts")
    require(len(manifest["parts"]) == len(assembly.parts), "Duplicate manifest parts")
    require({item["id"] for item in manifest["instances"]} == set(context.placed), "Wrong manifest instances")
    require(len(manifest["instances"]) == len(context.placed), "Duplicate manifest instances")
    for entry in manifest["parts"]:
        part = assembly.parts[entry["id"]]
        require(entry.get("visual_regions", []) == [r.record() for r in part.visual_regions],
                f"{part.id}: stale visual region mapping")
        require(all(entry[key] == getattr(part, key) for key in ("name", "color", "material", "notes")),
                f"{part.id}: stale physical part metadata")
    errors = []
    for entries, meshes, folder in ((manifest["parts"], context.local, "parts"),
                                     (manifest["instances"], context.placed, "assembled")):
        require({path.name for path in (output / folder).iterdir() if path.suffix.lower() == ".stl"}
                == {f"{entry['id']}.stl" for entry in entries},
                f"Unexpected STL file set in {folder}; move unrelated STLs outside generated folders")
        for entry in entries:
            require(entry["stl"] == f"{folder}/{entry['id']}.stl", "Unexpected manifest STL path")
            path = output / entry["stl"]
            require(path.read_bytes().startswith(b"solid "), f"{entry['id']}: expected ASCII STL")
            mesh = trimesh.load_mesh(path)
            require(mesh.is_volume and mesh.is_watertight and np.isfinite(mesh.vertices).all(),
                    f"{entry['id']}: invalid reloaded STL "
                    f"(vertices={len(mesh.vertices)}, faces={len(mesh.faces)}, "
                    f"watertight={mesh.is_watertight}, volume={mesh.is_volume}, "
                    f"finite={bool(np.isfinite(mesh.vertices).all())})")
            require(np.allclose(mesh.bounds, meshes[entry["id"]].bounds, atol=.0002, rtol=0),
                    f"{entry['id']}: STL bounds mismatch")
            require(np.allclose(mesh.bounds, entry["bounds_mm"], atol=.0002, rtol=0),
                    f"{entry['id']}: stale manifest bounds")
            errors.append(compare_solid(mesh_solid(mesh), mesh_solid(meshes[entry["id"]]), entry["id"]))
            require(len(mesh.faces) == len(meshes[entry["id"]].faces) and
                    np.allclose(stl_triangles(mesh), stl_triangles(meshes[entry["id"]]), atol=.0002, rtol=0),
                    f"{entry['id']}: STL triangle geometry changed; aggregate volume is insufficient")
            if folder == "parts" and assembly.parts[entry["id"]].visual_regions:
                require(np.allclose(mesh.triangles, meshes[entry["id"]].triangles, atol=.0002, rtol=0),
                        f"{entry['id']}: STL triangle order no longer binds visual regions")
    by_id = {item.id: item for item in assembly.instances}
    for entry in manifest["instances"]:
        item = by_id[entry["id"]]
        require(entry["part_id"] == item.part_id and
                np.allclose(entry["transform_mm"], item.placement.matrix(), atol=1e-8, rtol=0),
                f"{item.id}: wrong manifest part reference or transform")
    glb = check_glb(assembly, context.local, context.placed, output / "assembly.glb")
    html = (output / "viewer.html").read_text(encoding="utf-8")
    backend = manifest.get("viewer", {}).get("backend", "lightweight")
    require(backend in ("lightweight", "embedded"), "Unknown exported viewer backend")
    if backend == "embedded":
        from .embedded import read_assets
        from .scene import script_json

        require(manifest["viewer"]["scene"] == "viewer-scene.json" and
                manifest["viewer"]["assets"] == "viewer-assets", "Unexpected viewer companion paths")
        runtime, _ = read_assets(output / "viewer-assets")
        require(manifest["viewer"]["runtime_version"] == runtime["version"] and
                manifest["viewer"]["api_version"] == runtime["api_version"] and
                manifest["viewer"]["renderer"] == runtime["renderer"], "Stale viewer runtime metadata")
        expected = assembly._viewer_scene(context.placed)
        require((output / "viewer-scene.json").read_text(encoding="utf-8") == script_json(expected),
                "Viewer scene does not match model geometry/identity/metadata")
        marker = '<script id="scene" type="application/json">'
        require(marker in html, "Embedded viewer has no inline scene")
        payload = html.split(marker, 1)[1].split("</script>", 1)[0]
        require(payload == script_json(expected), "Standalone scene differs from module scene")
        return {"stls_reloaded": len(errors), "glb_instances": len(context.placed),
                "shared_geometries": len(context.local), "max_solid_difference_mm3": max(errors),
                "viewer_backend": backend, "scene_schema_version": 1,
                "glb": glb, "revision": revision, "manifest_sha256": sha256(output / "manifest.json")}
    payload = html.split('<script id="model" type="application/json">')[1].split("</script>")[0]
    viewer = json.loads(payload)
    require(viewer["units"] == "mm" and viewer["coordinateSystem"] == assembly.coordinate_system,
            "Viewer units/axes mismatch")
    require(viewer["assumptions"] == assembly.assumptions, "Viewer dropped uncertainty")
    from .viewer import viewer_data
    title = assembly.name
    if any(part.visual_regions for part in assembly.parts.values()):
        from .regions import render_surfaces
        components, metadata, sources = render_surfaces(list(context.placed.items()), manifest)
        expected = viewer_data(components)
        title += f" / {len(assembly.instances)} physical instances; finish surfaces are not parts"
        require(len(viewer["parts"]) == len(expected["parts"]), "Wrong finish surface count")
        for record, wanted in zip(viewer["parts"], expected["parts"]):
            key = wanted["name"]
            require(all(record.get(k) == wanted[k] for k in ("name", "vertices", "triangles", "bounds")) and
                    all(record.get(k) == metadata[key][k] for k in ("color", "material", "notes")) and
                    all(record.get(k) == sources[key][k] for k in ("part_id", "physical_instance_id", "region_id")),
                    "Wrong viewer region geometry, finish or physical mapping")
    else:
        expected = viewer_data(list(context.placed.items()))
        require(len(viewer["parts"]) == len(expected["parts"]), "Wrong viewer geometry component count")
        for record, wanted in zip(viewer["parts"], expected["parts"]):
            require(all(record.get(key) == wanted[key] for key in ("name", "vertices", "triangles", "bounds")),
                    "Wrong viewer geometry")
            part = assembly.parts[by_id[wanted["name"]].part_id]
            require(record.get("color") == part.color and record.get("material") == part.material and
                    record.get("notes") == f"{part.name}. {part.notes}".strip(), "Wrong viewer metadata")
    require(all(viewer.get(key) == expected[key] for key in ("extent", "bounds")),
            "Wrong viewer geometry framing")
    require(viewer.get("title") == title and viewer.get("explicitMetadata") is True,
            "Wrong viewer metadata")
    return {"stls_reloaded": len(errors), "glb_instances": len(context.placed),
            "shared_geometries": len(context.local), "max_solid_difference_mm3": max(errors),
            "glb": glb, "revision": revision, "manifest_sha256": sha256(output / "manifest.json")}


def capture_evidence(page, output):
    """Screenshot to a private temporary file until browser checks complete."""
    descriptor, name = tempfile.mkstemp(prefix=".validated-preview-", suffix=".png", dir=output)
    os.close(descriptor)
    path = Path(name)
    try:
        page.screenshot(path=str(path))
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def publish_evidence(output, temporary):
    """Atomically replace the published browser evidence image."""
    evidence = Path(output) / "evidence"
    evidence.mkdir(exist_ok=True)
    os.replace(temporary, evidence / "validated-preview.png")


def rendered_pixels(page):
    """Compare rendered geometry with the same framebuffer cleared of geometry."""
    return page.evaluate("""()=>{
        const read=()=>{
            const bytes=new Uint8Array(canvas.width*canvas.height*4);
            gl.readPixels(0,0,canvas.width,canvas.height,gl.RGBA,gl.UNSIGNED_BYTE,bytes);
            return bytes;
        };
        draw();
        const rendered=read();
        try {
            gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
            const background=read();
            let count=0;
            for(let i=0;i<rendered.length;i+=4)
                if(Math.max(Math.abs(rendered[i]-background[i]),
                    Math.abs(rendered[i+1]-background[i+1]),Math.abs(rendered[i+2]-background[i+2]))>8)count++;
            return count;
        } finally { draw(); }
    }""")


def check_browser(output, count, executable):
    output = Path(output).resolve()
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    backend = manifest.get("viewer", {}).get("backend", "lightweight")
    require(backend in ("lightweight", "embedded"), "Unknown exported viewer backend")
    if any(p.get("visual_regions") for p in manifest["parts"]):
        require(count == len(manifest["instances"]), "Wrong physical instance count")
        if backend == "embedded":
            count = len(json.loads((output / "viewer-scene.json").read_text(encoding="utf-8"))["parts"])
        else:
            html = (output / "viewer.html").read_text(encoding="utf-8")
            count = len(json.loads(html.split('<script id="model" type="application/json">')[1].split("</script>")[0])["parts"])
    if backend == "embedded":
        return check_embedded_browser(output, count, executable)
    from playwright.sync_api import sync_playwright

    output = Path(output).resolve()
    errors, remote, pixels = [], [], {}
    temporary = None
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=str(executable), headless=True,
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
        )
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1050})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
            page.on("request", lambda request: remote.append(request.url)
                    if request.url.startswith(("http://", "https://")) else None)
            page.route("http://**/*", lambda route: route.abort())
            page.route("https://**/*", lambda route: route.abort())
            page.goto((output / "viewer.html").as_uri(), wait_until="load")
            page.wait_for_function(
                "(n)=>document.getElementById('status').textContent.startsWith(`${n} / ${n}`)", arg=count)
            require(page.locator("#components .part").count() == count, "Viewer component count mismatch")
            require(page.locator("#error").is_hidden(), "Viewer reports an error")
            for preset in ("top", "under", "front", "side", "iso"):
                page.locator("#"+preset).click()
                pixels[preset] = rendered_pixels(page)
                require(pixels[preset] > 1000, f"{preset}: no meaningful raster geometry")
            temporary = capture_evidence(page, output)
            components_toggle = page.locator("#toggle-components")
            if components_toggle.count() and components_toggle.get_attribute("aria-expanded") == "false":
                components_toggle.click()
            name = page.locator("#components .part button").first.inner_text()
            page.locator("#search").fill(name)
            require(page.locator("#components .part:visible").count() >= 1, "Search failed")
            page.locator("#components .part:visible button").first.click()
            require(bool(page.locator("#selected").inner_text()), "Selection failed")
            page.locator("#isolate").click()
            require(page.locator("#status").inner_text().startswith(f"1 / {count}"), "Isolate failed")
            page.locator("#search").fill("")
            page.locator("#hideAll").click()
            page.locator("#fit").click()
            require(page.evaluate("Number.isFinite(span)"), "Empty-view fit failed")
            page.locator("#showAll").click()
            page.locator("#components input").first.uncheck()
            require(page.locator("#status").inner_text().startswith(f"{count-1} / {count}"), "Visibility failed")
            page.locator("#focus").click()
            require(page.evaluate("parts[selected].visible"), "Fit selected failed")
            bounds = page.locator("#view").bounding_box()
            x, y = bounds["x"]+50, bounds["y"]+50
            before = page.evaluate("yaw")
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x+50, y+20)
            page.mouse.up()
            require(page.evaluate("yaw") != before, "Orbit failed")
            page.mouse.wheel(0, -100)
            page.wait_for_function("zoom>1")
            page.keyboard.down("Shift")
            page.mouse.down()
            page.mouse.move(x+80, y+50)
            page.mouse.up()
            page.keyboard.up("Shift")
            require(page.evaluate("pan") != [0, 0], "Pan failed")
            require(page.evaluate("gl.getError()") == 0 and not errors, f"Rendering errors: {errors}")
            require(not remote, f"Offline viewer requested remote resources: {remote}")
            publish_evidence(output, temporary)
            temporary = None
        finally:
            try:
                browser.close()
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
    return {"status": "passed", "raster_method": "rendered_vs_cleared_framebuffer",
            "pixels_by_view": pixels, "errors": errors, "remote_requests": remote}


def check_embedded_browser(output, count, executable):
    from playwright.sync_api import sync_playwright

    errors, remote, pixels = [], [], {}
    temporary = None
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=str(executable), headless=True,
                                    args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        try:
            page = browser.new_page(viewport={"width": 1500, "height": 1050})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
            page.on("request", lambda request: remote.append(request.url)
                    if request.url.startswith(("http://", "https://")) else None)
            page.route("http://**/*", lambda route: route.abort())
            page.route("https://**/*", lambda route: route.abort())
            page.goto((output / "viewer.html").as_uri())
            require(page.evaluate("()=>window.cadReady") is True, "Embedded viewer did not become ready")
            state = page.evaluate("()=>cadViewer.getState()")
            require(len(state["parts"]) == count and len(state["visible"]) == count, "Embedded component count mismatch")
            frame = page.frame_locator("iframe")
            require(frame.locator(".parts button").count() == count, "Embedded list count mismatch")
            require(page.get_by_role("alert").is_hidden(), "Embedded viewer reports an error")
            for preset in ("iso", "top", "front", "right", "bottom"):
                page.evaluate("(name)=>cadViewer.preset(name)", preset)
                sample = page.evaluate("()=>cadViewer.pixels()")
                pixels[preset] = sample["colored"]
                require(sample["colored"] > 1000, f"{preset}: no meaningful embedded raster geometry")
            filtered = page.evaluate("()=>cadViewer.filter('no-such-instance-!@#')")
            require(filtered["matched"] == 0 and len(filtered["state"]["visible"]) == count,
                    "Embedded filter altered visibility")
            page.evaluate("()=>cadViewer.filter('')")
            frame.locator(".parts button").first.click()
            require(page.evaluate("()=>cadViewer.getState().then(s=>s.selected)") == state["parts"][0]["id"],
                    "Embedded list selection failed")
            frame.get_by_role("button", name="Isolate", exact=True).click()
            require(len(page.evaluate("()=>cadViewer.getState()")["visible"]) == 1, "Embedded isolate failed")
            frame.get_by_role("button", name="Hide all", exact=True).click()
            require(page.evaluate("()=>cadViewer.fit()")["fitted"] is False, "Empty embedded fit failed")
            require(page.evaluate("()=>cadViewer.pixels()")["colored"] == 0, "Hidden meshes still render")
            frame.get_by_role("button", name="Show all", exact=True).click()
            require(page.evaluate("()=>cadViewer.fit('selected')")["fitted"], "Embedded fit selected failed")
            page.evaluate("()=>cadViewer.fit()")
            page.evaluate("()=>cadViewer.preset('iso')")
            canvas = frame.locator("canvas").bounding_box()
            x, y = canvas["x"]+canvas["width"]*.35, canvas["y"]+canvas["height"]*.4
            before = page.evaluate("()=>cadViewer.getState().then(s=>s.camera)")
            page.mouse.move(x, y); page.mouse.down()
            page.mouse.move(x+60, y+30, steps=4); page.mouse.up()
            after = page.evaluate("()=>cadViewer.getState().then(s=>s.camera)")
            require(before != after, "Embedded pointer orbit failed")
            page.mouse.wheel(0, -180)
            page.wait_for_function("async(z)=>(await cadViewer.getState()).camera.zoom!==z", arg=after["zoom"])
            before = page.evaluate("()=>cadViewer.getState().then(s=>s.camera.target)")
            page.mouse.down(button="right")
            page.mouse.move(x+100, y+65, steps=4); page.mouse.up(button="right")
            require(page.evaluate("()=>cadViewer.getState().then(s=>s.camera.target)") != before,
                    "Embedded pointer pan failed")
            temporary = capture_evidence(page, output)
            disposal = page.evaluate("()=>cadViewer.dispose()")
            require(disposal["after"]["total"] == 0 and disposal["remainingCanvas"] == 0,
                    "Embedded tracked GPU resources remained after disposal")
            require(page.locator("iframe").count() == 0, "Embedded frame remained after disposal")
            require(not errors and not remote, f"Embedded browser errors/network: {errors}/{remote}")
            publish_evidence(output, temporary)
            temporary = None
        finally:
            try:
                browser.close()
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
    return {"status": "passed", "backend": "embedded", "pixels_by_view": pixels,
            "errors": errors, "remote_requests": remote, "disposal": disposal}


@stage("validation")
def main(*, _assembly_provider=None):
    parser = argparse.ArgumentParser(description=__doc__)
    root = Path(sys.argv[0]).resolve().parent
    parser.add_argument("--output", type=Path, default=root / "output")
    parser.add_argument("--browser", type=Path, default=os.environ.get("CADKIT_BROWSER"))
    args = parser.parse_args()
    started = time.monotonic()
    report_path = args.output / "validation.json"
    brief_path = root / "design_brief.json"
    if brief_path.is_file():
        from .revision import require_modeling_ready
        try:
            require_modeling_ready(json.loads(brief_path.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError) as error:
            parser.exit(1, json.dumps({"status": "blocked", "error": str(error)})+"\n")
    if args.browser:
        try:
            args.browser = preflight_browser(args.browser)
        except (OSError, ValueError) as error:
            parser.exit(1, json.dumps({"status": "blocked", "error": str(error)})+"\n")
    try:
        from .revision import retire_qualification
        retire_qualification(args.output, "Validation is being rerun; qualify to renew the source-bound handoff")
        with stage("preview_ack"):
            preview = wait_for_ack(args.output)
        validation_started_at = utc_now()
        if _assembly_provider is None:
            with stage("validation_rebuild"):
                context = Context(importlib.import_module("model").build())
        else:
            # Private same-process handoff; standalone validation always rebuilds.
            with stage("validation_context"):
                context = Context(_assembly_provider())
        from .revision import validate_snapshot
        with stage("project_checks"):
            project = importlib.import_module("checks").check(context)
        allowed = getattr(importlib.import_module("checks"), "ALLOWED_OVERLAPS", ())
        with stage("export_checks"):
            exports = check_exports(context, args.output)
        with stage("interference_checks"):
            interference = context.check_interferences(allowed)
        if args.browser:
            with stage("browser_checks"):
                browser = check_browser(args.output, len(context.placed), args.browser)
        else:
            browser = {"status": "not_run", "reason": "No browser executable supplied"}
        report = {
            "status": "passed" if args.browser else "geometry_passed_browser_not_run",
            "revision": validate_snapshot(context.assembly.revision) if context.assembly.revision is not None else None,
            "project": project, "relationships": context.relationships,
            "parts": len(context.local), "instances": len(context.placed),
            "preview": preview, "validation_started_at": validation_started_at,
            "exports": exports, "interference": interference, "browser": browser,
            "limits": "Mesh/static-pose checks, not manufacturing fit, strength or motion certification.",
        }
    except (OSError, ValueError, AssertionError, KeyError) as error:
        report = {"status": "failed", "error": str(error)}
        write_json(report_path, report)
        parser.exit(1, json.dumps(report)+"\n")
    report["elapsed_seconds"] = time.monotonic()-started
    report["completed_at"] = utc_now()
    with stage("validation_report"):
        write_json(report_path, report)
    print(json.dumps({key: report[key] for key in ("status", "parts", "instances", "elapsed_seconds")},
                     separators=(",", ":")))


if __name__ == "__main__":
    main()
