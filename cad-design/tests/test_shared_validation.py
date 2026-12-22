import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
import manifold3d as m
import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "foundation"))
from cadkit import Assembly, Instance, Part, Placement, VisualRegion
from cadkit.assembly import solid_mesh
from cadkit.geometry import box, cylinder
from cadkit.validation import (
    Context, boolean_volume, capture_evidence, check_exports, compare_solid, preflight_browser, publish_evidence,
)


def example():
    assembly = Assembly("Validation fixture", "+X right, +Y back, +Z up; mm",
                        assumptions=["Unrated fixture"], parameters={"width": 10})
    solid = box(10, 10, 2)-cylinder(1, 4).translate((3, 5, -1))
    assembly.add_part(Part("plate", solid, "Plate", "Illustrative", "#d9b079"))
    assembly.add_instance(Instance("base", "plate"))
    assembly.add_instance(Instance("top", "plate", Placement((0, 0, 12))))
    return assembly


class SharedValidationTests(unittest.TestCase):
    def test_alignment_measures_world_bounds_datums_and_signed_offset(self):
        context = Context(example())
        aligned = context.expect_alignment("base", "top", axis="x")
        self.assertEqual(aligned["offset_mm"], 0)
        gap = context.expect_alignment("base", "top", axis="z", first_at="max", second_at="min", offset=10)
        self.assertEqual((gap["first_mm"], gap["second_mm"], gap["offset_mm"]), (2, 12, 10))
        reverse = context.expect_alignment("top", "base", axis="z", first_at="min", second_at="max", offset=-10)
        self.assertEqual(reverse["offset_mm"], -10)
        with self.assertRaisesRegex(ValueError, "bounds alignment"):
            context.expect_alignment("base", "top", axis="z", first_at="max", second_at="min", offset=9)
        self.assertEqual(len(context.relationships), 3)

    def test_concentricity_transforms_local_datums_and_rejects_offset_or_tilt(self):
        def context(translation, rotation):
            assembly = Assembly("Datum axes", "+X right, +Y back, +Z up; mm")
            assembly.add_part(Part("pin", cylinder(1, 2), "Pin", "Fixture", "#70c7d7"))
            assembly.add_instance(Instance("first", "pin", Placement((0, 0, 0), (0, 90, 0))))
            assembly.add_instance(Instance("second", "pin", Placement(translation, rotation)))
            return Context(assembly)

        datums = {"first_origin": (0, 0, 1), "first_direction": (0, 0, 5),
                  "second_origin": (0, 0, 1), "second_direction": (0, 0, 2)}
        measured = context((10, 0, 0), (0, -90, 0)).expect_concentric("first", "second", **datums)
        self.assertAlmostEqual(measured["offset_mm"], 0)
        self.assertAlmostEqual(measured["angle_degrees"], 0)
        np.testing.assert_allclose(measured["first_origin_mm"], (1, 0, 0), atol=1e-12)
        np.testing.assert_allclose(measured["second_origin_mm"], (9, 0, 0), atol=1e-12)
        for translation, rotation in (((10, .1, 0), (0, -90, 0)), ((0, 0, 0), (0, -89, 0))):
            with self.subTest(translation=translation, rotation=rotation):
                with self.assertRaisesRegex(ValueError, "datum axes differ"):
                    context(translation, rotation).expect_concentric("first", "second", **datums)

    def test_gap_range_checks_both_limits_search_saturation_and_overlap(self):
        context = Context(example())
        measured = context.expect_gap_range("base", "top", 9.5, 10.5)
        self.assertEqual(measured["gap_mm"], 10)
        self.assertEqual(context.expect_gap_range("base", "top", 10, 10, tolerance=0)["gap_mm"], 10)
        for low, high in ((10.1, 11), (8, 9), (0, .1)):
            with self.subTest(low=low, high=high), self.assertRaisesRegex(ValueError, "outside"):
                context.expect_gap_range("base", "top", low, high)
        assembly = example()
        assembly.add_instance(Instance("overlap", "plate"))
        with self.assertRaisesRegex(ValueError, "overlapping material"):
            Context(assembly).expect_gap_range("base", "overlap", 0, 1)
        assembly.add_instance(Instance("touch", "plate", Placement((0, 0, 2))))
        with self.assertRaisesRegex(ValueError, "positive clearance"):
            Context(assembly).expect_gap_range("base", "touch", 1e-5, 1)
        self.assertEqual(Context(assembly).expect_gap_range("base", "touch", 0, 0)["gap_mm"], 0)

    def test_gap_range_retains_hardened_boolean_failure_checks(self):
        context = Context(example())
        first, second, overlap = MagicMock(), MagicMock(), MagicMock()
        context.solids.update(base=first, top=second)
        first.__xor__.return_value = overlap
        overlap.volume.return_value = -5e-10
        overlap.status.return_value = m.Error.NoError
        first.min_gap.return_value = 10
        self.assertEqual(context.expect_gap_range("base", "top", 10, 10)["intersection_mm3"], 5e-10)
        for volume, status in ((float("nan"), m.Error.NoError), (-1, m.Error.NoError),
                               (0, m.Error.NotManifold)):
            overlap.volume.return_value, overlap.status.return_value = volume, status
            with self.subTest(volume=volume, status=status), self.assertRaisesRegex(ValueError, "invalid Boolean"):
                context.expect_gap_range("base", "top", 10, 10)
        self.assertEqual(len(context.relationships), 1)

    def test_relationships_reject_invalid_contracts_before_recording_success(self):
        context = Context(example())
        for call in (
            lambda: context.expect_alignment("base", "top", axis="camera-left"),
            lambda: context.expect_alignment("base", "top", axis="x", tolerance=float("nan")),
            lambda: context.expect_alignment("base", "top", axis="x", offset=True),
            lambda: context.expect_alignment("base", "top", axis="x", first_at="hole"),
            lambda: context.expect_gap_range("base", "top", 2, 1),
            lambda: context.expect_gap_range("base", "top", 0, float("inf")),
            lambda: context.expect_gap_range("base", "top", 0, 1, tolerance=-1),
            lambda: context.expect_concentric(
                "base", "top", first_origin=(0, 0, 0), first_direction=(0, 0, 0),
                second_origin=(0, 0, 0), second_direction=(0, 0, 1)),
            lambda: context.expect_concentric(
                "base", "top", first_origin=(0, float("nan"), 0), first_direction=(0, 0, 1),
                second_origin=(0, 0, 0), second_direction=(0, 0, 1)),
            lambda: context.expect_concentric(
                "base", "top", first_origin=(0, 0), first_direction=(0, 0, 1),
                second_origin=(0, 0, 0), second_direction=(0, 0, 1)),
        ):
            with self.subTest(call=call), self.assertRaises(ValueError):
                call()
        self.assertEqual(context.relationships, [])

    def test_intersecting_or_incorrectly_nested_shells_are_not_valid_parts(self):
        def combined(solids):
            meshes = [solid.to_mesh64() for solid in solids]
            offsets = np.cumsum([0] + [len(mesh.vert_properties) for mesh in meshes[:-1]])
            return m.Manifold(m.Mesh64(
                np.concatenate([mesh.vert_properties for mesh in meshes]),
                np.concatenate([mesh.tri_verts + offset for mesh, offset in zip(meshes, offsets)])))

        for offset in ((5, 5, 5), (2, 2, 2)):
            other = box(10, 10, 10).translate(offset) if offset[0] == 5 else box(2, 2, 2).translate(offset)
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "shell"):
                Part("bad", combined([box(10, 10, 10), other]), "Bad", "Concept", "#ffffff")
        # Disconnected bodies and correctly oriented nested cavities/islands remain valid.
        hollow = box(10, 10, 10) - box(6, 6, 6).translate((2, 2, 2))
        for solid in (box(2, 2, 2) + box(2, 2, 2).translate((4, 0, 0)),
                      hollow, hollow + box(2, 2, 2).translate((4, 4, 4))):
            solid_mesh(solid)

    def test_impossible_boolean_difference_is_not_accepted(self):
        for volumes in ((-1, 0), (float("nan"), 0), (float("inf"), 0)):
            actual, expected = MagicMock(), MagicMock()
            expected.volume.return_value = 10
            (actual - expected).volume.return_value = volumes[0]
            (expected - actual).volume.return_value = volumes[1]
            (actual - expected).status.return_value = m.Error.NoError
            (expected - actual).status.return_value = m.Error.NoError
            with self.subTest(volumes=volumes), self.assertRaisesRegex(ValueError, "difference"):
                compare_solid(actual, expected, "Invalid comparison")

    def test_boolean_roundoff_is_measured_and_invalid_status_fails(self):
        solid = MagicMock()
        solid.volume.return_value = -5e-10
        solid.status.return_value = m.Error.NoError
        self.assertEqual(boolean_volume(solid, "Roundoff"), 5e-10)
        solid.status.return_value = m.Error.NotManifold
        with self.assertRaisesRegex(ValueError, "invalid Boolean"):
            boolean_volume(solid, "Invalid status")

    def test_small_functional_interference_is_not_hidden_by_part_volume(self):
        assembly = Assembly("Thin fit", "+Z up")
        assembly.add_part(Part("plate", box(4, 4, .1) -
                               cylinder(.48, .3).translate((2, 2, -.1)),
                               "Plate", "Concept", "#ffffff"))
        assembly.add_part(Part("pin", cylinder(.5, 1).translate((2, 2, -.45)),
                               "Pin", "Concept", "#ffffff"))
        assembly.add_instance(Instance("plate", "plate"))
        assembly.add_instance(Instance("pin", "pin"))
        context = Context(assembly)
        with self.assertRaisesRegex(ValueError, "interference"):
            context.check_interferences()
        with self.assertRaisesRegex(ValueError, "interference"):
            context.expect_gap("plate", "pin", 0)
        self.assertEqual(len(context.check_interferences([("plate", "pin")])["documented_overlaps"]), 1)

    def test_small_missing_hole_in_large_stl_is_rejected(self):
        assembly = Assembly("Large plate", "+Z up")
        stock = box(300, 300, 10)
        assembly.add_part(Part("plate", stock - cylinder(.5, 12).translate((150, 150, -1)),
                               "Plate", "Concept", "#ffffff"))
        assembly.add_instance(Instance("plate", "plate"))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            solid_mesh(stock).export(output / "parts" / "plate.stl", file_type="stl_ascii")
            with self.assertRaisesRegex(ValueError, "STL.*geometry"):
                check_exports(Context(assembly), output)

    def test_shallow_positive_overlap_is_not_pruned_as_contact(self):
        assembly = Assembly("Shallow overlap", "+Z up")
        assembly.add_part(Part("plate", box(300, 300, 1), "Plate", "Concept", "#ffffff"))
        assembly.add_instance(Instance("lower", "plate"))
        assembly.add_instance(Instance("upper", "plate", Placement((0, 0, 1-1e-8))))
        with self.assertRaisesRegex(ValueError, "Unexpected interference"):
            Context(assembly).check_interferences()

    def test_numerical_interference_residuals_are_reported(self):
        assembly = Assembly("Residual", "+Z up")
        assembly.add_part(Part("block", box(1, 1, 1), "Block", "Concept", "#ffffff"))
        assembly.add_instance(Instance("first", "block"))
        assembly.add_instance(Instance("second", "block", Placement((0, 0, 1-5e-7))))
        context = Context(assembly)
        result = context.check_interferences()
        self.assertEqual(result["documented_overlaps"], [])
        self.assertAlmostEqual(result["numerical_residuals"][0]["volume_mm3"], 5e-7)
        for expected, tolerance in ((float("inf"), .0002), (0, float("inf"))):
            with self.subTest(expected=expected, tolerance=tolerance):
                with self.assertRaisesRegex(ValueError, "finite"):
                    context.expect_gap("first", "second", expected, tolerance)

    def test_reexport_removes_only_obsolete_manifest_owned_stls(self):
        assembly = example()
        assembly.add_part(Part("spare", box(1, 1, 1), "Spare", "Concept", "#ffffff"))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            note = output / "assembled" / "notes.txt"
            note.write_text("User notes", encoding="utf-8")
            assembly.instances.pop()
            del assembly.parts["spare"]
            assembly.export(output)
            self.assertFalse((output / "assembled" / "top.stl").exists())
            self.assertFalse((output / "parts" / "spare.stl").exists())
            self.assertEqual(note.read_text(), "User notes")
            check_exports(Context(assembly), output)
            extra = output / "assembled" / "user.stl"
            extra.write_bytes((output / "assembled" / "base.stl").read_bytes())
            with self.assertRaisesRegex(ValueError, "Unexpected STL"):
                check_exports(Context(assembly), output)
            assembly.export(output)
            self.assertTrue(extra.exists())

    def test_stl_fidelity_accepts_face_reordering_and_cyclic_vertex_starts(self):
        assembly = example()
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            path = output / "parts" / "plate.stl"
            mesh = trimesh.load_mesh(path)
            mesh.faces = np.roll(mesh.faces[::-1], 1, axis=1)
            mesh.export(path, file_type="stl_ascii")
            check_exports(Context(assembly), output)

    def test_reexport_does_not_follow_obsolete_manifest_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assembly = example()
            output = assembly.export(root / "output")
            outside = root / "keep.stl"
            outside.write_text("User content", encoding="utf-8")
            path = output / "manifest.json"
            manifest = json.loads(path.read_text())
            manifest["instances"][1]["stl"] = "../keep.stl"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            assembly.instances.pop()
            with self.assertRaisesRegex(ValueError, "manifest STL"):
                assembly.export(output)
            self.assertEqual(outside.read_text(), "User content")

    def test_obsolete_linked_stl_is_refused_before_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for kind in ("hardlink", "symlink", "dangling", "directory"):
                with self.subTest(kind=kind):
                    assembly = example()
                    output = assembly.export(root / kind)
                    manifest = (output / "manifest.json").read_bytes()
                    target = output / "assembled" / "top.stl"
                    outside = root / f"{kind}.stl"
                    outside.write_bytes(target.read_bytes())
                    if kind == "hardlink":
                        target.unlink()
                        os.link(outside, target)
                    else:
                        if kind == "directory":
                            folder = root / "linked-assembled"
                            target.parent.rename(folder)
                            link, destination = target.parent, folder
                        else:
                            target.unlink()
                            link, destination = target, outside
                        try:
                            link.symlink_to(destination, target_is_directory=kind == "directory")
                        except OSError as error:
                            if getattr(error, "winerror", None) == 1314:
                                self.skipTest("Creating symlinks requires Windows developer mode or privilege")
                            raise
                        if kind == "dangling":
                            outside.unlink()
                    assembly.instances.pop()
                    with self.assertRaisesRegex(ValueError, "not a linked path"):
                        assembly.export(output)
                    self.assertEqual((output / "manifest.json").read_bytes(), manifest)
                    self.assertTrue(target.is_symlink() if kind in ("symlink", "dangling") else target.is_file())
                    if kind != "dangling":
                        self.assertTrue(outside.is_file())

    def test_failed_publication_does_not_publish_new_manifest_or_remove_old_stls(self):
        with tempfile.TemporaryDirectory() as directory:
            assembly = example()
            output = assembly.export(directory)
            manifest = (output / "manifest.json").read_bytes()
            assembly.instances.pop()
            original = Path.replace
            def locked_viewer(source, target):
                if source.name == "viewer.html":
                    raise PermissionError("Viewer is locked")
                return original(source, target)
            with patch.object(Path, "replace", locked_viewer):
                with self.assertRaisesRegex(PermissionError, "locked"):
                    assembly.export(output)
            self.assertEqual((output / "manifest.json").read_bytes(), manifest)
            self.assertTrue((output / "assembled" / "top.stl").is_file())

    def test_lightweight_viewer_checks_framing_and_metadata_with_and_without_regions(self):
        for regions in ((), (VisualRegion("finish", "Finish", "#ffffff", (0,)),)):
            with self.subTest(regions=bool(regions)), tempfile.TemporaryDirectory() as directory:
                assembly = example()
                part = assembly.parts["plate"]
                assembly.parts["plate"] = Part(part.id, part.solid, part.name, part.material,
                                               part.color, visual_regions=regions)
                output = assembly.export(directory)
                path = output / "viewer.html"
                html = path.read_text(encoding="utf-8")
                marker = '<script id="model" type="application/json">'
                payload = html.split(marker, 1)[1].split("</script>", 1)[0]
                for key, value in (("extent", [0, 0, 0]), ("bounds", []),
                                   ("title", "Stale title"), ("explicitMetadata", False),
                                   ("material", "Wrong material"), ("notes", "Wrong notes")):
                    data = json.loads(payload)
                    record = data["parts"][0] if key in ("material", "notes") else data
                    record[key] = value
                    path.write_text(html.replace(payload, json.dumps(data)), encoding="utf-8")
                    with self.subTest(key=key), self.assertRaisesRegex(ValueError, "[Vv]iewer"):
                        check_exports(Context(assembly), output)

    def test_plain_viewer_cannot_keep_stale_geometry_with_matching_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            first = example().export(Path(directory) / "first")
            assembly = example()
            original = assembly.parts["plate"]
            assembly.parts["plate"] = Part("plate", box(20, 10, 2), original.name,
                                          original.material, original.color)
            output = assembly.export(Path(directory) / "second")
            (output / "viewer.html").write_bytes((first / "viewer.html").read_bytes())
            with self.assertRaisesRegex(ValueError, "viewer.*geometry"):
                check_exports(Context(assembly), output)

    def test_glb_precision_failure_is_caught_before_serialization_or_output_replacement(self):
        shapes = (
            (box(125, 10, 10) - cylinder(1, 12).translate((60, 5, -1))).translate((125000000, 0, 0)),
            box(.00001, 10, 10).translate((1000, 0, 0)),
            (box(125, 125, 1) - box(124.96, 124.96, 3).translate((.02, .02, -1))
             ).translate((1000000, 1000000, 0)),
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = example().export(root / "accepted")
            before = {p.relative_to(output): p.read_bytes() for p in output.rglob("*") if p.is_file()}
            for solid in shapes:
                for regions in ((), (VisualRegion("finish", "Finish", "#ffffff", (0,)),)):
                    assembly = Assembly("GLB precision probe", "+Z up; mm")
                    assembly.add_part(Part("part", solid, "Part", "Concept", "#70c7d7",
                                           visual_regions=regions))
                    assembly.add_instance(Instance("part", "part"))
                    for target in (output, root / "new"):
                        with self.subTest(regions=bool(regions), bounds=solid.bounding_box(), target=target):
                            with patch("trimesh.Scene.export") as serialize:
                                with self.assertRaisesRegex(ValueError, "GLB.*precision.*before serialization"):
                                    assembly.export(target)
                                serialize.assert_not_called()
                            self.assertFalse((root / "new").exists())
                            self.assertEqual(before, {p.relative_to(output): p.read_bytes()
                                                      for p in output.rglob("*") if p.is_file()})

    def test_glb_same_bounds_and_volume_cannot_hide_a_moved_hole(self):
        assembly = example()
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            altered = solid_mesh(box(10, 10, 2) - cylinder(1, 4).translate((7, 5, -1)))
            altered.visual.vertex_colors = trimesh.visual.color.hex_to_rgba(assembly.parts["plate"].color)
            altered.apply_scale(.001)
            scene.geometry["plate"] = altered
            (output / "assembly.glb").write_bytes(scene.export(file_type="glb"))
            with self.assertRaisesRegex(ValueError, "GLB.*geometry"):
                check_exports(Context(assembly), output)

    def test_glb_serialized_geometry_is_checked_before_publication(self):
        assembly = example()
        original_export = trimesh.Scene.export

        def damaged_export(scene, *args, **kwargs):
            damaged = scene.copy()
            mesh = damaged.geometry["plate"]
            mesh.vertices[:, 2] = 0
            return original_export(damaged, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            before = {p.relative_to(output): p.read_bytes() for p in output.rglob("*") if p.is_file()}
            with patch("trimesh.Scene.export", damaged_export):
                with self.assertRaisesRegex(ValueError, "GLB.*geometry"):
                    assembly.export(output)
            self.assertEqual(before, {p.relative_to(output): p.read_bytes()
                                      for p in output.rglob("*") if p.is_file()})

    def test_local_detail_with_large_placements_stays_reusable_and_valid(self):
        assembly = Assembly("Local precision", "+Z up; mm")
        solid = box(125, 125, 1) - box(124.96, 124.96, 3).translate((.02, .02, -1))
        assembly.add_part(Part("frame", solid, "Frame", "Concept", "#70c7d7"))
        for name, placement in (("near", Placement()), ("far", Placement((1000000, 1000000, 0),
                                                                       (0, 0, 35)))):
            assembly.add_instance(Instance(name, "frame", placement))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            self.assertEqual(len(scene.geometry), 1)
            mesh = scene.geometry["frame"]
            self.assertTrue(mesh.is_volume)
            self.assertGreater(mesh.volume, 0)
            self.assertTrue(np.allclose(scene.graph["far"][0][:3, 3], [1000, 1000, 0]))

    def test_roundtrip_gap_and_interference(self):
        assembly = example()
        context = Context(assembly)
        context.expect_bounds("base", [[0, 0, 0], [10, 10, 2]])
        self.assertAlmostEqual(context.expect_gap("base", "top", 10), 10)
        with self.assertRaisesRegex(ValueError, "gap"):
            context.expect_gap("base", "top", 9)
        self.assertEqual(context.check_interferences()["pairs"], 1)
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            report = check_exports(context, output)
            self.assertEqual(report["stls_reloaded"], 3)
            self.assertEqual(report["max_solid_difference_mm3"], 0)

    def test_same_bounds_and_volume_do_not_hide_wrong_hole(self):
        assembly = example()
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            altered = box(10, 10, 2)-cylinder(1, 4).translate((7, 5, -1))
            solid_mesh(altered).export(output / "parts" / "plate.stl", file_type="stl_ascii")
            with self.assertRaisesRegex(ValueError, "exported solid changed"):
                check_exports(Context(assembly), output)

    def test_invalid_stl_reports_reload_facts_without_relaxing_checks(self):
        assembly = example()
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            mesh = solid_mesh(assembly.parts["plate"].solid)
            mesh.update_faces(list(range(len(mesh.faces) - 1)))
            mesh.export(output / "parts" / "plate.stl", file_type="stl_ascii")
            with self.assertRaisesRegex(ValueError, r"invalid reloaded STL .*watertight=False"):
                check_exports(Context(assembly), output)

    def test_stale_metadata_and_paths_fail(self):
        assembly = example()
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            manifest_path = output / "manifest.json"
            original = manifest_path.read_text(encoding="utf-8")
            for key, value in (("parameters", {}), ("assumptions", []),
                               ("coordinate_system", "different")):
                data = json.loads(original)
                data[key] = value
                manifest_path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(ValueError):
                    check_exports(Context(assembly), output)
            data = json.loads(original)
            data["parts"][0]["stl"] = "../outside.stl"
            manifest_path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unexpected manifest STL path"):
                check_exports(Context(assembly), output)

    def test_overlap_requires_explicit_allowance(self):
        assembly = example()
        assembly.add_instance(Instance("overlap", "plate"))
        context = Context(assembly)
        with self.assertRaisesRegex(ValueError, "Unexpected interference"):
            context.check_interferences()
        result = context.check_interferences([("base", "overlap")])
        self.assertEqual(len(result["documented_overlaps"]), 1)

    def test_browser_preflight_rejects_missing_executable(self):
        with self.assertRaisesRegex(ValueError, "Browser executable not found"):
            preflight_browser(Path("definitely-not-a-browser-executable"))

    def test_browser_preflight_requires_playwright(self):
        with patch("cadkit.validation.importlib.util.find_spec", return_value=None):
            with self.assertRaisesRegex(ValueError, "Playwright is not installed"):
                preflight_browser(sys.executable)

    def test_browser_preflight_returns_resolved_executable(self):
        with patch("cadkit.validation.importlib.util.find_spec", return_value=object()):
            self.assertEqual(preflight_browser(sys.executable), Path(sys.executable).resolve())

    def test_browser_evidence_is_staged_before_publication(self):
        class Page:
            def screenshot(self, path):
                Path(path).write_bytes(b"png")

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            temporary = capture_evidence(Page(), output)
            self.assertTrue(temporary.exists())
            self.assertFalse((output / "evidence" / "validated-preview.png").exists())
            publish_evidence(output, temporary)
            self.assertFalse(temporary.exists())
            self.assertEqual((output / "evidence" / "validated-preview.png").read_bytes(), b"png")

    def test_failed_browser_capture_removes_temporary_evidence(self):
        class Page:
            def screenshot(self, path):
                Path(path).write_bytes(b"partial")
                raise RuntimeError("render failed")

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            with self.assertRaisesRegex(RuntimeError, "render failed"):
                capture_evidence(Page(), output)
            self.assertFalse((output / "evidence" / "validated-preview.png").exists())
            self.assertEqual(list(output.glob(".validated-preview-*")), [])


if __name__ == "__main__":
    unittest.main()
