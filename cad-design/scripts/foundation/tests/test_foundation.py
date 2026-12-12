import base64
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
import manifold3d as m
import trimesh

from cadkit import Assembly, Instance, Part, Placement
from cadkit.geometry import (
    annular_groove_tool, blind_bore_tool, bolt_circle_positions, box, counterbore_tool,
    countersink_tool, cylinder, drill_point_bore_tool,
    enclosure_lip, enclosure_shell,
    gusset_rib, hex_nut_pocket_tool,
    internal_thread_tool, mounting_boss, plate_with_holes, rectangular_grid_positions,
    rounded_rect_pocket_tool, slot_tool,
)
from cadkit.validation import Context, check_exports, mesh_solid
from cadkit.viewer import load_components, viewer_data, write_mesh_viewer, write_viewer
from example import Dimensions, build


ROOT = Path(__file__).resolve().parents[1]


class MountingHoleAssertions:
    def assert_hole_section(self, solid, z, width, depth, centers, diameter, segments):
        radius = diameter / 2
        hole_area = segments * radius ** 2 * math.sin(2 * math.pi / segments) / 2
        section = solid.slice(z)
        self.assertAlmostEqual(section.area(), width * depth - len(centers) * hole_area, delta=.002)
        holes = []
        for polygon in section.to_polygons():
            following = np.roll(polygon, -1, axis=0)
            cross = polygon[:, 0] * following[:, 1] - following[:, 0] * polygon[:, 1]
            signed_area = cross.sum() / 2
            if signed_area < 0:
                center = ((polygon + following) * cross[:, None]).sum(axis=0) / (6 * signed_area)
                holes.append((center, polygon))
        self.assertEqual(len(holes), len(centers))
        angles = np.arange(segments) * (2 * math.pi / segments)
        vertices = radius * np.column_stack((np.cos(angles), np.sin(angles)))
        normals = np.column_stack((np.cos(angles + math.pi / segments),
                                   np.sin(angles + math.pi / segments)))
        for center in centers:
            actual_center, polygon = min(holes, key=lambda item: np.linalg.norm(item[0] - center))
            self.assertTrue(np.allclose(actual_center, center, atol=.0002, rtol=0))
            relative = polygon - center
            distances = np.linalg.norm(vertices[:, None, :] - relative[None, :, :], axis=2)
            self.assertLess(distances.min(axis=1).max(), .0002)
            planes = relative @ normals.T - radius * math.cos(math.pi / segments)
            self.assertLessEqual(planes.max(), .0002)


class AnnularGrooveTests(unittest.TestCase):
    def assert_annular_groove(self, solid, inner, outer, thickness, depth, segments=96):
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (0, 0, 0, 32, 28, thickness),
                                    atol=.0002, rtol=0))
        floor = thickness - depth
        factor = segments / 2 * math.sin(math.tau / segments)
        ring_area = factor * ((outer / 2) ** 2 - (inner / 2) ** 2)
        self.assertAlmostEqual(solid.volume(), 32 * 28 * thickness - ring_area * depth, delta=.002)
        for z in (.001, floor - .001):
            self.assertAlmostEqual(solid.slice(z).area(), 32 * 28, delta=.002)
            self.assertEqual(len(solid.slice(z).to_polygons()), 1)
        angles = np.arange(segments) * math.tau / segments
        unit = np.column_stack((np.cos(angles), np.sin(angles)))
        normals = np.column_stack((np.cos(angles + math.pi / segments), np.sin(angles + math.pi / segments)))
        for z in (floor + .001, (floor + thickness) / 2, thickness - .001):
            section = solid.slice(z)
            self.assertAlmostEqual(section.area(), 32 * 28 - ring_area, delta=.002)
            contours = []
            for polygon in section.to_polygons():
                following = np.roll(polygon, -1, axis=0)
                cross = polygon[:, 0] * following[:, 1] - following[:, 0] * polygon[:, 1]
                area = cross.sum() / 2
                center = ((polygon + following) * cross[:, None]).sum(axis=0) / (6 * area)
                contours.append((area, center, polygon))
            self.assertEqual(len(contours), 3)
            holes = [item for item in contours if item[0] < 0]
            material = [item for item in contours if item[0] > 0]
            self.assertEqual(len(holes), 1)
            self.assertEqual(len(material), 2)
            for diameter, contour, sign in ((outer, holes[0], -1), (inner, min(material, key=lambda p: p[0]), 1)):
                area, center, polygon = contour
                self.assertAlmostEqual(area, sign * factor * (diameter / 2) ** 2, delta=.002)
                self.assertTrue(np.allclose(center, (16, 14), atol=.0002, rtol=0))
                relative = polygon - (16, 14)
                vertices = diameter / 2 * unit
                distances = np.linalg.norm(vertices[:, None, :] - relative[None, :, :], axis=2)
                self.assertLess(distances.min(axis=1).max(), .0002)
                self.assertLessEqual((relative @ normals.T - diameter / 2 * math.cos(math.pi / segments)).max(),
                                     .0002)
        ring_x = (inner + outer) / 4
        floor_probe = box(.02, .02, floor - .002).translate((16 + ring_x, 13.99, .001))
        groove_void = box(.02, .02, depth + 2).translate((16 + ring_x, 13.99, floor + .001))
        island = box(.05, .05, thickness - .002).translate((15.975, 13.975, .001))
        wall = box(.05, .05, thickness - .002).translate((16 + outer / 2 + .5, 13.975, .001))
        for probe, volume in ((floor_probe, floor_probe.volume()), (groove_void, 0),
                              (island, island.volume()), (wall, wall.volume())):
            self.assertAlmostEqual((solid ^ probe).volume(), volume, delta=1e-8)

    def test_ring_diameters_floor_facets_and_top_only_overrun(self):
        for inner, outer, thickness, depth, segments in ((8, 14, 8, 3, 96), (10, 14, 8, 3, 96),
                (8, 16, 10, 5, 96), (8, 14, 8, 5, 96), (8, 14, 8, 3, 3), (8, 14, 8, 3, 24)):
            reference = None
            for overrun in (.1, 1, 7):
                with self.subTest(inner=inner, outer=outer, thickness=thickness, depth=depth,
                                  segments=segments, overrun=overrun):
                    tool = annular_groove_tool(inner, outer, stock_thickness=thickness,
                                               groove_depth=depth, overrun=overrun, segments=segments)
                    angles = np.arange(segments) * math.tau / segments
                    vertices = outer / 2 * np.column_stack((np.cos(angles), np.sin(angles)))
                    floor = thickness - depth
                    self.assertTrue(np.allclose(tool.bounding_box(),
                        (*vertices.min(axis=0), floor, *vertices.max(axis=0), thickness + overrun),
                        atol=.0002, rtol=0))
                    area = segments / 2 * math.sin(math.tau / segments) * ((outer / 2) ** 2 - (inner / 2) ** 2)
                    for z in (floor + .001, thickness - .001, thickness + .001):
                        self.assertAlmostEqual(tool.slice(z).area(), area, delta=.002)
                    for z in (floor - .001, thickness + overrun + .001):
                        self.assertAlmostEqual(tool.slice(z).area(), 0, delta=.002)
                    solid = box(32, 28, thickness) - tool.translate((16, 14, 0))
                    self.assert_annular_groove(solid, inner, outer, thickness, depth, segments)
                    if reference is not None:
                        self.assertAlmostEqual((solid - reference).volume() + (reference - solid).volume(),
                                               0, delta=1e-7)
                    reference = solid

    def test_ring_rejects_reversed_diameters_through_invalid_and_collapsed_inputs(self):
        valid = dict(inner_diameter=8, outer_diameter=14, stock_thickness=8, groove_depth=3, overrun=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, True, None, "3", float("nan"), float("inf"))]
        cases += [{"inner_diameter": 14}, {"inner_diameter": 15}, {"groove_depth": 8},
                  {"groove_depth": 9}, {"groove_depth": 1e-20}, {"inner_diameter": 5e-324},
                  {"outer_diameter": 10 ** 400}, {"stock_thickness": 1e20},
                  {"overrun": 1e20}, {"overrun": 1e-20},
                  {"stock_thickness": 1e308, "groove_depth": 9e307, "overrun": 1e308},
                  {"segments": 2}, {"segments": True}, {"segments": 12.5}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                annular_groove_tool(**(valid | changes))

    def test_ring_oracle_rejects_missing_island_floor_wrong_profiles_and_capped_top(self):
        stock = box(32, 28, 8)
        tool = annular_groove_tool(8, 14, stock_thickness=8, groove_depth=3)
        controls = [stock, stock - cylinder(7, 4).translate((16, 14, 5)),
                    stock - (cylinder(7, 10) - cylinder(4, 10)).translate((16, 14, -1)),
                    stock - tool.translate((16.5, 14, 0)),
                    stock - tool.rotate((0, 0, 1.875)).translate((16, 14, 0)),
                    stock - (cylinder(7, 2.5) - cylinder(4, 2.5)).translate((16, 14, 5))]
        for changes in ({"inner_diameter": 10}, {"outer_diameter": 16}, {"groove_depth": 4}):
            wrong = annular_groove_tool(**(dict(inner_diameter=8, outer_diameter=14,
                stock_thickness=8, groove_depth=3) | changes))
            controls.append(stock - wrong.translate((16, 14, 0)))
        for index, solid in enumerate(controls):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_annular_groove(solid, 8, 14, 8, 3)

    def test_annular_grooves_survive_actual_stl_and_glb_profiles(self):
        assembly = Assembly("Annular groove trial", "+Z up; mm",
                            assumptions=["Explicit ring geometry; seal/hardware fit and manufacturing unverified."])
        for index, inner in enumerate((8, 10)):
            key = f"inner_{inner}"
            solid = box(32, 28, 8) - annular_groove_tool(inner, 14, stock_thickness=8,
                groove_depth=3).translate((16, 14, 0))
            self.assert_annular_groove(solid, inner, 14, 8, 3)
            assembly.add_part(Part(key, solid, key, "Concept", "#70c7d7"))
            assembly.add_instance(Instance(key, key, Placement((index * 44, 0, 0))))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            for inner in (8, 10):
                key = f"inner_{inner}"
                glb = scene.geometry[key].copy()
                self.assertTrue(np.allclose(glb.bounds, np.array([[0, 0, 0], [32, 28, 8]]) * .001,
                                            atol=2e-7, rtol=0))
                glb.apply_scale(1000)
                for label, mesh in (("STL", trimesh.load_mesh(output / "parts" / f"{key}.stl")), ("GLB", glb)):
                    with self.subTest(inner=inner, format=label):
                        self.assert_annular_groove(mesh_solid(mesh), inner, 14, 8, 3)


class RectangularGridTests(MountingHoleAssertions, unittest.TestCase):
    def assert_grid_coupon(self, solid, columns, rows):
        if (columns, rows) == (2, 3):
            centers = np.array(((-7, -10), (7, -10), (-7, 0), (7, 0), (-7, 10), (7, 10)))
        elif (columns, rows) == (3, 2):
            centers = np.array(((-12, -7), (0, -7), (12, -7), (-12, 7), (0, 7), (12, 7)))
        else:
            raise AssertionError("This independent oracle declares only the two regression grids")
        centers = centers + (24, 20)
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (0, 0, 0, 48, 40, 8), atol=.0002, rtol=0))
        for z, diameter in ((.001, 3.4), (4.999, 3.4), (5.001, 6.4), (7.999, 6.4)):
            self.assert_hole_section(solid, z, 48, 40, centers, diameter, 96)
        for x, y in centers:
            passage = box(.05, .05, 10).translate((x - .025, y - .025, -1))
            shoulder = box(.02, .02, 4.998).translate((x + 2.4, y - .01, .001))
            self.assertAlmostEqual((solid ^ passage).volume(), 0, delta=1e-8)
            self.assertAlmostEqual((solid ^ shoulder).volume(), shoulder.volume(), delta=1e-8)
        ligament = box(.05, .05, 7.998).translate((23.975, 19.975, .001))
        self.assertAlmostEqual((solid ^ ligament).volume(), ligament.volume(), delta=1e-8)

    def test_grid_centered_extents_pitches_order_and_single_axes(self):
        for columns, rows, pitch_x, pitch_y in ((2, 3, 14, 10), (3, 2, 12, 14),
                (4, 5, 6, 8), (1, 4, 7, 9), (4, 1, 7, 9), (1, 1, 7, 9)):
            with self.subTest(columns=columns, rows=rows, pitch_x=pitch_x, pitch_y=pitch_y):
                points = rectangular_grid_positions(columns, rows, pitch_x=pitch_x, pitch_y=pitch_y)
                self.assertIsInstance(points, tuple)
                self.assertTrue(all(isinstance(point, tuple) and len(point) == 2 for point in points))
                self.assertEqual(len(points), columns * rows)
                self.assertEqual(len(set(points)), columns * rows)
                values = np.array(points)
                half = np.array(((columns - 1) * pitch_x / 2, (rows - 1) * pitch_y / 2))
                self.assertTrue(np.allclose(values.mean(axis=0), (0, 0), atol=1e-12, rtol=0))
                self.assertTrue(np.allclose(values.min(axis=0), -half, atol=1e-12, rtol=0))
                self.assertTrue(np.allclose(values.max(axis=0), half, atol=1e-12, rtol=0))
                grid = values.reshape((rows, columns, 2))
                if columns > 1:
                    self.assertTrue(np.allclose(np.diff(grid, axis=1), (pitch_x, 0), atol=1e-12, rtol=0))
                if rows > 1:
                    self.assertTrue(np.allclose(np.diff(grid, axis=0), (0, pitch_y), atol=1e-12, rtol=0))
        self.assertEqual(rectangular_grid_positions(2, 3, pitch_x=14, pitch_y=10),
            ((-7, -10), (7, -10), (-7, 0), (7, 0), (-7, 10), (7, 10)))

    def test_grid_rejects_invalid_counts_pitches_and_overflow(self):
        valid = dict(columns=2, rows=3, pitch_x=14, pitch_y=10)
        cases = [{name: value} for name in ("columns", "rows")
                 for value in (0, -1, True, None, "3", 3.0, 2.5)]
        cases += [{name: value} for name in ("pitch_x", "pitch_y")
                  for value in (0, -1, True, None, "3", float("nan"), float("inf"), 10 ** 400)]
        cases += [{"columns": 10 ** 400}, {"rows": 10 ** 400},
                  {"columns": 3, "pitch_x": 1e308}, {"rows": 3, "pitch_y": 1e308},
                  {"pitch_x": 5e-324}, {"rows": 2, "pitch_y": 5e-324}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                rectangular_grid_positions(**(valid | changes))

    def test_grid_oracle_rejects_missing_extra_swapped_pitch_offset_and_stagger(self):
        points = list(rectangular_grid_positions(2, 3, pitch_x=14, pitch_y=10))
        controls = [points[:-1], points + [(0, 0)],
                    rectangular_grid_positions(3, 2, pitch_x=14, pitch_y=10),
                    rectangular_grid_positions(2, 3, pitch_x=10, pitch_y=14),
                    [(x + .5, y) for x, y in points],
                    [(x + (1 if y == 0 else 0), y) for x, y in points]]
        tool = counterbore_tool(3.4, 6.4, stock_thickness=8, counterbore_depth=3)
        for index, positions in enumerate(controls):
            solid = box(48, 40, 8)
            for x, y in positions:
                solid -= tool.translate((x + 24, y + 20, 0))
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_grid_coupon(solid, 2, 3)

    def test_grid_counterbores_survive_actual_stl_and_glb(self):
        assembly = Assembly("Rectangular grid trial", "+Z up; mm",
                            assumptions=["Explicit grid/feature dimensions; fit/load unverified."])
        cases = ((2, 3, 14, 10), (3, 2, 12, 14))
        for index, (columns, rows, pitch_x, pitch_y) in enumerate(cases):
            key = f"grid_{columns}_{rows}"
            solid = box(48, 40, 8)
            tool = counterbore_tool(3.4, 6.4, stock_thickness=8, counterbore_depth=3)
            for x, y in rectangular_grid_positions(columns, rows, pitch_x=pitch_x, pitch_y=pitch_y):
                solid -= tool.translate((x + 24, y + 20, 0))
            self.assert_grid_coupon(solid, columns, rows)
            assembly.add_part(Part(key, solid, key, "Concept", "#70c7d7"))
            assembly.add_instance(Instance(key, key, Placement((index * 60, 0, 0))))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            for columns, rows, pitch_x, pitch_y in cases:
                key = f"grid_{columns}_{rows}"
                glb = scene.geometry[key].copy()
                self.assertTrue(np.allclose(glb.bounds, np.array([[0, 0, 0], [48, 40, 8]]) * .001,
                                            atol=2e-7, rtol=0))
                glb.apply_scale(1000)
                for label, mesh in (("STL", trimesh.load_mesh(output / "parts" / f"{key}.stl")), ("GLB", glb)):
                    with self.subTest(columns=columns, rows=rows, format=label):
                        self.assert_grid_coupon(mesh_solid(mesh), columns, rows)


class BoltCircleTests(MountingHoleAssertions, unittest.TestCase):
    def assert_patterned_coupon(self, solid, count, start):
        if count == 4 and start == 0:
            centers = np.array(((12, 0), (0, 12), (-12, 0), (0, -12))) + 20
        elif count == 6 and start == 30:
            x = 6 * math.sqrt(3)
            centers = np.array(((x, 6), (0, 12), (-x, 6), (-x, -6), (0, -12), (x, -6))) + 20
        else:
            raise AssertionError("This independent coupon oracle only covers the two declared specimens")
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (0, 0, 0, 40, 40, 8), atol=.0002, rtol=0))
        for z, diameter in ((.001, 3.4), (4.999, 3.4), (5.001, 6.4), (7.999, 6.4)):
            self.assert_hole_section(solid, z, 40, 40, centers, diameter, 96)
        for x, y in centers:
            passage = box(.05, .05, 10).translate((x - .025, y - .025, -1))
            shoulder = box(.02, .02, 4.998).translate((x + 2.4, y - .01, .001))
            self.assertAlmostEqual((solid ^ passage).volume(), 0, delta=1e-8)
            self.assertAlmostEqual((solid ^ shoulder).volume(), shoulder.volume(), delta=1e-8)
        retained = box(.1, .1, 7.998).translate((19.95, 19.95, .001))
        self.assertAlmostEqual((solid ^ retained).volume(), retained.volume(), delta=1e-8)

    def test_positions_count_radius_spacing_order_start_and_periodicity(self):
        for diameter, count, start in ((24, 4, 0), (24, 6, 30), (10, 2, -90),
                                       (18, 7, 37), (30, 12, 720), (24, 6, -330)):
            with self.subTest(diameter=diameter, count=count, start=start):
                points = bolt_circle_positions(diameter, count, start_angle_deg=start)
                self.assertIsInstance(points, tuple)
                self.assertTrue(all(isinstance(point, tuple) and len(point) == 2 for point in points))
                self.assertEqual(len(points), count)
                self.assertEqual(len(set(points)), count)
                values = np.array(points)
                self.assertTrue(np.allclose(np.linalg.norm(values, axis=1), diameter / 2, atol=1e-12, rtol=0))
                self.assertTrue(np.allclose(values.mean(axis=0), (0, 0), atol=1e-12, rtol=0))
                expected_start = diameter / 2 * np.array((math.cos(math.radians(start)),
                                                         math.sin(math.radians(start))))
                self.assertTrue(np.allclose(values[0], expected_start, atol=1e-12, rtol=0))
                following = np.roll(values, -1, axis=0)
                chord = diameter * math.sin(math.pi / count)
                self.assertTrue(np.allclose(np.linalg.norm(following - values, axis=1), chord,
                                            atol=1e-12, rtol=0))
                if count > 2:
                    self.assertTrue(np.all(values[:, 0] * following[:, 1] - values[:, 1] * following[:, 0] > 0))
                self.assertTrue(np.allclose(points, bolt_circle_positions(diameter, count,
                    start_angle_deg=start + 360), atol=1e-12, rtol=0))
        self.assertTrue(np.allclose(bolt_circle_positions(24, 4),
            ((12, 0), (0, 12), (-12, 0), (0, -12)), atol=1e-12, rtol=0))
        self.assertTrue(np.isfinite(bolt_circle_positions(24, 4, start_angle_deg=1e308)).all())

    def test_positions_reject_invalid_diameter_count_and_angle(self):
        valid = dict(diameter=24, count=4, start_angle_deg=0)
        cases = [{"diameter": value} for value in (0, -1, float("nan"), float("inf"),
                                                  True, None, "24", 5e-324, 10 ** 400)]
        cases += [{"count": value} for value in (0, 1, -2, True, None, "4", 4.0, 4.5)]
        cases += [{"start_angle_deg": value} for value in (float("nan"), float("inf"),
                                                          True, None, "30", 10 ** 400)]
        cases += [{"diameter": 1e-323, "count": 96}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                bolt_circle_positions(**(valid | changes))

    def test_pattern_oracle_rejects_missing_extra_wrong_circle_angle_and_uneven_holes(self):
        points = list(bolt_circle_positions(24, 4))
        controls = [points[:-1], points + [(0, 0)], bolt_circle_positions(20, 4),
                    bolt_circle_positions(24, 4, start_angle_deg=15),
                    [points[0], points[1], points[2], (1, -12)]]
        tool = counterbore_tool(3.4, 6.4, stock_thickness=8, counterbore_depth=3)
        for index, positions in enumerate(controls):
            solid = box(40, 40, 8)
            for x, y in positions:
                solid -= tool.translate((x + 20, y + 20, 0))
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_patterned_coupon(solid, 4, 0)

    def test_bolt_circle_counterbores_survive_actual_stl_and_glb(self):
        assembly = Assembly("Bolt circle trial", "+Z up; mm",
                            assumptions=["Explicit pattern and bore dimensions; fit/load unverified."])
        for index, (count, start) in enumerate(((4, 0), (6, 30))):
            key = f"count_{count}"
            solid = box(40, 40, 8)
            tool = counterbore_tool(3.4, 6.4, stock_thickness=8, counterbore_depth=3)
            for x, y in bolt_circle_positions(24, count, start_angle_deg=start):
                solid -= tool.translate((x + 20, y + 20, 0))
            self.assert_patterned_coupon(solid, count, start)
            assembly.add_part(Part(key, solid, key, "Concept", "#70c7d7"))
            assembly.add_instance(Instance(key, key, Placement((index * 50, 0, 0))))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            for count, start in ((4, 0), (6, 30)):
                key = f"count_{count}"
                glb = scene.geometry[key].copy()
                self.assertTrue(np.allclose(glb.bounds, np.array([[0, 0, 0], [40, 40, 8]]) * .001,
                                            atol=2e-7, rtol=0))
                glb.apply_scale(1000)
                for label, mesh in (("STL", trimesh.load_mesh(output / "parts" / f"{key}.stl")), ("GLB", glb)):
                    with self.subTest(count=count, format=label):
                        self.assert_patterned_coupon(mesh_solid(mesh), count, start)


class BlindBoreTests(MountingHoleAssertions, unittest.TestCase):
    def assert_blind_bore(self, solid, diameter, thickness, depth, segments=96):
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (0, 0, 0, 32, 24, thickness),
                                    atol=.0002, rtol=0))
        floor = thickness - depth
        for z in (.001, floor - .001):
            section = solid.slice(z)
            self.assertAlmostEqual(section.area(), 32 * 24, delta=.002)
            self.assertEqual(len(section.to_polygons()), 1)
        for z in (floor + .001, (floor + thickness) / 2, thickness - .001):
            self.assert_hole_section(solid, z, 32, 24, [(16, 12)], diameter, segments)
        retained = box(.1, .1, floor - .002).translate((15.95, 11.95, .001))
        opening = box(.1, .1, depth + 2).translate((15.95, 11.95, floor + .001))
        wall = box(.05, .05, thickness - .002).translate((16 + diameter / 2 + .5, 11.975, .001))
        self.assertAlmostEqual((solid ^ retained).volume(), retained.volume(), delta=1e-8)
        self.assertAlmostEqual((solid ^ opening).volume(), 0, delta=1e-8)
        self.assertAlmostEqual((solid ^ wall).volume(), wall.volume(), delta=1e-8)

    def test_blind_bore_depth_floor_facets_and_top_only_overrun(self):
        for diameter, thickness, depth, segments in ((8, 8, 3, 96), (10, 8, 3, 96),
                (8, 10, 3, 96), (8, 8, 5, 96), (8, 8, 3, 3), (8, 8, 3, 24)):
            stock = box(32, 24, thickness)
            reference = None
            for overrun in (.1, 1, 7):
                with self.subTest(diameter=diameter, thickness=thickness, depth=depth,
                                  segments=segments, overrun=overrun):
                    tool = blind_bore_tool(diameter, stock_thickness=thickness, bore_depth=depth,
                                           overrun=overrun, segments=segments)
                    floor = thickness - depth
                    angles = np.arange(segments) * math.tau / segments
                    vertices = diameter / 2 * np.column_stack((np.cos(angles), np.sin(angles)))
                    self.assertTrue(np.allclose(tool.bounding_box(),
                        (*vertices.min(axis=0), floor, *vertices.max(axis=0), thickness + overrun),
                        atol=.0002, rtol=0))
                    area = segments / 2 * math.sin(math.tau / segments) * (diameter / 2) ** 2
                    for z in (floor + .001, thickness - .001, thickness + .001):
                        self.assertAlmostEqual(tool.slice(z).area(), area, delta=.002)
                    for z in (floor - .001, thickness + overrun + .001):
                        self.assertAlmostEqual(tool.slice(z).area(), 0, delta=.002)
                    part = stock - tool.translate((16, 12, 0))
                    self.assert_blind_bore(part, diameter, thickness, depth, segments)
                    if reference is not None:
                        self.assertAlmostEqual((part - reference).volume() + (reference - part).volume(),
                                               0, delta=1e-7)
                    reference = part
        socket = (box(24, 24, 3) + cylinder(7, 10).translate((12, 12, 2.8))
                  + box(2, 12, 7).translate((11, 0, 2.8)))
        existing = socket - cylinder(4, 8).translate((12, 12, 5.8))
        promoted = socket - blind_bore_tool(8, stock_thickness=12.8, bore_depth=7).translate((12, 12, 0))
        self.assertAlmostEqual((promoted - existing).volume() + (existing - promoted).volume(), 0, delta=1e-7)

    def test_blind_bore_rejects_invalid_through_and_collapsed_dimensions(self):
        valid = dict(diameter=8, stock_thickness=8, bore_depth=3, overrun=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, float("nan"), float("inf"), True, None, "4")]
        cases += [{"bore_depth": 8}, {"bore_depth": 9}, {"bore_depth": 1e-20},
                  {"diameter": 5e-324}, {"diameter": 10 ** 400}, {"stock_thickness": 1e20},
                  {"overrun": 1e20}, {"overrun": 1e-20},
                  {"stock_thickness": 1e308, "bore_depth": 9e307, "overrun": 1e308},
                  {"segments": 2}, {"segments": True}, {"segments": 12.5}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                blind_bore_tool(**(valid | changes))

    def test_blind_bore_oracle_rejects_filled_through_wrong_face_and_floor_controls(self):
        stock = box(32, 24, 8)
        wrong = (stock,
                 stock - cylinder(3, 4).translate((16, 12, 5)),
                 stock - cylinder(4, 3).translate((16, 12, 6)),
                 stock - cylinder(4, 10).translate((16, 12, -1)),
                 stock - cylinder(4, 4).translate((16, 12, -1)),
                 stock - cylinder(4, 4).translate((16.5, 12, 5)),
                 stock - cylinder(4, 4).rotate((0, 0, 1.875)).translate((16, 12, 5)),
                 stock - cylinder(4, 2.5).translate((16, 12, 5)))
        for index, part in enumerate(wrong):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_blind_bore(part, 8, 8, 3)

    def test_blind_bores_survive_actual_stl_and_glb_floor_sections(self):
        assembly = Assembly("Blind bore trial", "+Z up; mm",
                            assumptions=["Explicit flat-bottom geometry; hardware fit/manufacturing unverified."])
        for index, depth in enumerate((3, 5)):
            key = f"depth_{depth}"
            part = box(32, 24, 8) - blind_bore_tool(8, stock_thickness=8, bore_depth=depth).translate((16, 12, 0))
            self.assert_blind_bore(part, 8, 8, depth)
            assembly.add_part(Part(key, part, key, "Concept", "#70c7d7"))
            assembly.add_instance(Instance(key, key, Placement((index * 44, 0, 0))))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            for depth in (3, 5):
                key = f"depth_{depth}"
                glb = scene.geometry[key].copy()
                self.assertTrue(np.allclose(glb.bounds, np.array([[0, 0, 0], [32, 24, 8]]) * .001,
                                            atol=2e-7, rtol=0))
                glb.apply_scale(1000)
                for label, mesh in (("STL", trimesh.load_mesh(output / "parts" / f"{key}.stl")), ("GLB", glb)):
                    with self.subTest(depth=depth, format=label):
                        self.assert_blind_bore(mesh_solid(mesh), 8, 8, depth)


class DrillPointBoreTests(MountingHoleAssertions, unittest.TestCase):
    def assert_drill_point(self, solid, diameter, thickness, depth, angle, segments=96):
        radius = diameter / 2
        shoulder = thickness - depth
        point_depth = radius / math.tan(math.radians(angle / 2))
        tip = shoulder - point_depth
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (0, 0, 0, 32, 24, thickness),
                                    atol=.0002, rtol=0))
        area = segments * radius ** 2 * math.sin(math.tau / segments) / 2
        self.assertAlmostEqual(solid.volume(), 32 * 24 * thickness - area * (depth + point_depth / 3),
                               delta=.002)
        for z in (.001, tip - .001):
            self.assertAlmostEqual(solid.slice(z).area(), 32 * 24, delta=.002)
            self.assertEqual(len(solid.slice(z).to_polygons()), 1)
        for fraction in (.1, .5, .9):
            self.assert_hole_section(solid, tip + fraction * point_depth, 32, 24,
                                     [(16, 12)], diameter * fraction, segments)
        self.assert_hole_section(solid, shoulder - .001, 32, 24, [(16, 12)],
                                 diameter * (1 - .001 / point_depth), segments)
        for z in (shoulder + .001, thickness - .001):
            self.assert_hole_section(solid, z, 32, 24, [(16, 12)], diameter, segments)
        retained = box(.05, .05, tip - .002).translate((15.975, 11.975, .001))
        opening = box(.05, .05, depth + 2).translate((15.975, 11.975, shoulder + .001))
        taper_material = box(.02, .02, .02).translate((16 + radius * .75, 11.99, tip + point_depth * .5))
        taper_void = box(.02, .02, .02).translate((15.99, 11.99, tip + point_depth * .5))
        self.assertAlmostEqual((solid ^ retained).volume(), retained.volume(), delta=1e-8)
        self.assertAlmostEqual((solid ^ opening).volume(), 0, delta=1e-8)
        self.assertAlmostEqual((solid ^ taper_material).volume(), taper_material.volume(), delta=1e-8)
        self.assertAlmostEqual((solid ^ taper_void).volume(), 0, delta=1e-8)

    def test_point_angle_cylindrical_depth_facets_and_top_only_overrun(self):
        for diameter, thickness, depth, angle, segments in (
                (8, 10, 4, 118, 96), (8, 10, 4, 135, 96), (10, 12, 4, 90, 96),
                (6, 10, 3, 118, 96), (8, 12, 5, 118, 24), (8, 10, 4, 118, 3)):
            reference = None
            for overrun in (.1, 1, 7):
                with self.subTest(diameter=diameter, thickness=thickness, depth=depth,
                                  angle=angle, segments=segments, overrun=overrun):
                    tool = drill_point_bore_tool(diameter, stock_thickness=thickness,
                        cylindrical_depth=depth, included_angle_deg=angle, segments=segments, overrun=overrun)
                    tip = thickness - depth - diameter / 2 / math.tan(math.radians(angle / 2))
                    angles = np.arange(segments) * math.tau / segments
                    vertices = diameter / 2 * np.column_stack((np.cos(angles), np.sin(angles)))
                    self.assertTrue(np.allclose(tool.bounding_box(),
                        (*vertices.min(axis=0), tip, *vertices.max(axis=0), thickness + overrun),
                        atol=.0002, rtol=0))
                    solid = box(32, 24, thickness) - tool.translate((16, 12, 0))
                    self.assert_drill_point(solid, diameter, thickness, depth, angle, segments)
                    if reference is not None:
                        self.assertAlmostEqual((solid - reference).volume() + (reference - solid).volume(),
                                               0, delta=1e-7)
                    reference = solid

    def test_point_rejects_breakthrough_invalid_angles_and_collapsed_dimensions(self):
        valid = dict(diameter=8, stock_thickness=10, cylindrical_depth=4, included_angle_deg=118, overrun=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, float("nan"), float("inf"), True, None, "4")]
        cases += [{"included_angle_deg": 180}, {"included_angle_deg": 181},
                  {"included_angle_deg": 1e-320}, {"included_angle_deg": 30},
                  {"cylindrical_depth": 10}, {"cylindrical_depth": 8},
                  {"stock_thickness": 8, "included_angle_deg": 90},
                  {"cylindrical_depth": 1e-20}, {"diameter": 5e-324}, {"diameter": 10 ** 400},
                  {"stock_thickness": 1e20}, {"overrun": 1e20}, {"overrun": 1e-20},
                  {"stock_thickness": 1e308, "cylindrical_depth": 9e307, "overrun": 1e308},
                  {"segments": 2}, {"segments": True}, {"segments": 12.5}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                drill_point_bore_tool(**(valid | changes))

    def test_point_oracle_rejects_flat_through_wrong_angle_depth_and_position(self):
        stock = box(32, 24, 10)
        point = drill_point_bore_tool(8, stock_thickness=10, cylindrical_depth=4, included_angle_deg=118)
        controls = [stock,
                    stock - cylinder(4, 5).translate((16, 12, 6)),
                    stock - cylinder(4, 12).translate((16, 12, -1)),
                    stock - point.translate((16.5, 12, 0)),
                    stock - point.rotate((0, 0, 1.875)).translate((16, 12, 0))]
        for changes in ({"included_angle_deg": 135}, {"cylindrical_depth": 5}, {"diameter": 6}):
            tool = drill_point_bore_tool(**(dict(diameter=8, stock_thickness=10,
                cylindrical_depth=4, included_angle_deg=118) | changes))
            controls.append(stock - tool.translate((16, 12, 0)))
        for index, solid in enumerate(controls):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_drill_point(solid, 8, 10, 4, 118)

    def test_drill_points_survive_actual_stl_and_glb_sections(self):
        assembly = Assembly("Drill point trial", "+Z up; mm",
                            assumptions=["Ideal cone geometry; actual drilling and physical fit unverified."])
        for index, angle in enumerate((118, 135)):
            key = f"angle_{angle}"
            solid = box(32, 24, 10) - drill_point_bore_tool(8, stock_thickness=10,
                cylindrical_depth=4, included_angle_deg=angle).translate((16, 12, 0))
            assembly.add_part(Part(key, solid, key, "Concept", "#70c7d7"))
            assembly.add_instance(Instance(key, key, Placement((index * 44, 0, 0))))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            for angle in (118, 135):
                key = f"angle_{angle}"
                glb = scene.geometry[key].copy()
                self.assertTrue(np.allclose(glb.bounds, np.array([[0, 0, 0], [32, 24, 10]]) * .001,
                                            atol=2e-7, rtol=0))
                glb.apply_scale(1000)
                for label, mesh in (("STL", trimesh.load_mesh(output / "parts" / f"{key}.stl")), ("GLB", glb)):
                    with self.subTest(angle=angle, format=label):
                        self.assert_drill_point(mesh_solid(mesh), 8, 10, 4, angle)


class CounterboreTests(MountingHoleAssertions, unittest.TestCase):
    def assert_counterbore(self, solid, width, depth, thickness, centers,
                          through_diameter, counterbore_diameter, recess_depth, segments=96):
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (0, 0, 0, width, depth, thickness),
                                    atol=.0002, rtol=0))
        shoulder = thickness - recess_depth
        for z, diameter in ((.001, through_diameter), (shoulder - .001, through_diameter),
                            (shoulder + .001, counterbore_diameter),
                            (thickness - .001, counterbore_diameter)):
            self.assert_hole_section(solid, z, width, depth, centers, diameter, segments)
        for x, y in centers:
            passage = box(.1, .1, thickness + 2).translate((x - .05, y - .05, -1))
            self.assertAlmostEqual((solid ^ passage).volume(), 0, delta=1e-8)
            radial_point = (through_diameter + counterbore_diameter) / 4
            retained = box(.02, .02, shoulder - .002).translate(
                (x + radial_point - .01, y - .01, .001))
            self.assertAlmostEqual((solid ^ retained).volume(), retained.volume(), delta=1e-8)

    def test_counterbore_dimensions_facets_and_overrun(self):
        for through, head, thickness, recess, segments in (
                (4.4, 8.4, 8, 3, 96), (3.4, 8.4, 8, 3, 96),
                (4.4, 10.4, 8, 3, 96), (4.4, 8.4, 8, 2, 96),
                (4.4, 8.4, 9, 3, 96), (4.4, 8.4, 8, 3, 3),
                (4.4, 8.4, 8, 3, 24)):
            reference = None
            for overrun in (.1, 1, 7):
                with self.subTest(through=through, head=head, thickness=thickness,
                                  recess=recess, segments=segments, overrun=overrun):
                    tool = counterbore_tool(through, head, stock_thickness=thickness,
                                           counterbore_depth=recess, overrun=overrun,
                                           segments=segments)
                    self.assertTrue(np.allclose(np.array(tool.bounding_box())[[2, 5]],
                                                [-overrun, thickness + overrun],
                                                atol=.0002, rtol=0))
                    solid = box(24, 22, thickness) - tool.translate((12, 11, 0))
                    self.assert_counterbore(solid, 24, 22, thickness, [(12, 11)],
                                            through, head, recess, segments)
                    if reference is not None:
                        difference = (solid - reference).volume() + (reference - solid).volume()
                        self.assertAlmostEqual(difference, 0, delta=1e-7)
                    reference = solid

    def test_counterbore_rejects_invalid_and_collapsed_dimensions(self):
        valid = dict(through_diameter=4.4, counterbore_diameter=8.4,
                     stock_thickness=8, counterbore_depth=3, overrun=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, float("nan"), float("inf"), True, None, "4")]
        cases += [
            {"counterbore_diameter": 4.4}, {"counterbore_diameter": 4},
            {"counterbore_depth": 8}, {"counterbore_depth": 9},
            {"segments": 2}, {"segments": True}, {"segments": 12.5},
            {"stock_thickness": 1e20}, {"overrun": 1e308},
            {"through_diameter": 5e-324}, {"through_diameter": 10 ** 400},
        ]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                counterbore_tool(**(valid | changes))

    def test_counterbore_oracle_rejects_missing_shoulder_and_wrong_face(self):
        stock = box(24, 22, 8)
        passage = cylinder(2.2, 10).translate((12, 11, -1))
        wrong = (
            stock - passage,
            stock - cylinder(4.2, 10).translate((12, 11, -1)),
            stock - passage - cylinder(4.2, 4).translate((12, 11, -1)),
        )
        for index, solid in enumerate(wrong):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_counterbore(solid, 24, 22, 8, [(12, 11)], 4.4, 8.4, 3)

    def test_counterbore_mounting_interfaces_survive_stl_and_glb(self):
        for name, width, depth, thickness, through, head, recess, centers in (
                ("bracket", 40, 24, 8, 4.4, 8.4, 3, [(10, 12), (30, 12)]),
                ("lid", 40, 30, 3, 3.4, 6.8, 1.2, [(8, 15), (32, 15)])):
            with self.subTest(interface=name), tempfile.TemporaryDirectory() as directory:
                tool = counterbore_tool(through, head, stock_thickness=thickness,
                                       counterbore_depth=recess)
                solid = box(width, depth, thickness)
                for x, y in centers:
                    solid -= tool.translate((x, y, 0))
                self.assert_counterbore(solid, width, depth, thickness, centers, through, head, recess)
                assembly = Assembly("Mounting interface trial", "+Z up; mm",
                                    assumptions=["Explicit dimensions; physical fit/load unverified."])
                assembly.add_part(Part(name, solid, name, "Concept", "#70c7d7"))
                assembly.add_instance(Instance(name, name, Placement((0, 0, 5 if name == "lid" else 0))))
                if name == "lid":
                    base = plate_with_holes(width, depth, 5, [(x, y, through) for x, y in centers])
                    self.assert_hole_section(base, 2.5, width, depth, centers, through, 96)
                    assembly.add_part(Part("base", base, "Base", "Concept", "#a9cd78"))
                    assembly.add_instance(Instance("base", "base"))
                context = Context(assembly)
                context.check_interferences()
                output = assembly.export(directory)
                check_exports(context, output)
                stl = trimesh.load_mesh(output / "parts" / f"{name}.stl")
                scene = trimesh.load(output / "assembly.glb", force="scene")
                glb = scene.geometry[name].copy()
                self.assertTrue(np.allclose(glb.bounds, np.array([[0, 0, 0], [width, depth, thickness]])
                                            * .001, atol=2e-7, rtol=0))
                glb.apply_scale(1000)
                for label, mesh in (("STL", stl), ("GLB", glb)):
                    with self.subTest(format=label):
                        self.assert_counterbore(mesh_solid(mesh), width, depth, thickness,
                                                centers, through, head, recess)
                if name == "lid":
                    for label, mesh in (
                            ("STL", trimesh.load_mesh(output / "parts" / "base.stl")),
                            ("GLB", scene.geometry["base"].copy().apply_scale(1000))):
                        with self.subTest(base_format=label):
                            self.assert_hole_section(mesh_solid(mesh), 2.5, width, depth,
                                                     centers, through, 96)


class CountersinkTests(MountingHoleAssertions, unittest.TestCase):
    def assert_countersink(self, solid, width, depth, thickness, centers,
                          through_diameter, head_diameter, angle, segments=96):
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (0, 0, 0, width, depth, thickness),
                                    atol=.0002, rtol=0))
        slope = math.tan(math.radians(angle / 2))
        recess = (head_diameter - through_diameter) / (2 * slope)
        shoulder = thickness - recess
        for z in (.001, shoulder - .001, shoulder + .001,
                  thickness - recess * .75, thickness - recess * .25, thickness - .001):
            diameter = max(through_diameter, head_diameter - 2 * (thickness - z) * slope)
            self.assert_hole_section(solid, z, width, depth, centers, diameter, segments)
        for x, y in centers:
            passage = box(.1, .1, thickness + 2).translate((x - .05, y - .05, -1))
            self.assertAlmostEqual((solid ^ passage).volume(), 0, delta=1e-8)
            radius = (through_diameter + head_diameter) / 4
            retained = box(.02, .02, shoulder - .002).translate(
                (x + radius - .01, y - .01, .001))
            self.assertAlmostEqual((solid ^ retained).volume(), retained.volume(), delta=1e-8)

    def test_countersink_dimensions_angle_facets_and_overrun(self):
        for through, head, thickness, angle, segments in (
                (4.4, 8.4, 8, 90, 96), (3.4, 8.4, 8, 90, 96),
                (4.4, 10.4, 8, 90, 96), (4.4, 8.4, 8, 82, 96),
                (4.4, 8.4, 9, 90, 96), (4.4, 8.4, 8, 120, 96),
                (4.4, 8.4, 8, 90, 3), (4.4, 8.4, 8, 90, 24)):
            reference = None
            for overrun in (.1, 1, 7):
                with self.subTest(through=through, head=head, thickness=thickness,
                                  angle=angle, segments=segments, overrun=overrun):
                    tool = countersink_tool(through, head, stock_thickness=thickness,
                                           included_angle_deg=angle, segments=segments, overrun=overrun)
                    self.assertTrue(np.allclose(np.array(tool.bounding_box())[[2, 5]],
                                                [-overrun, thickness + overrun], atol=.0002, rtol=0))
                    solid = box(24, 22, thickness) - tool.translate((12, 11, 0))
                    self.assert_countersink(solid, 24, 22, thickness, [(12, 11)],
                                            through, head, angle, segments)
                    if reference is not None:
                        difference = (solid - reference).volume() + (reference - solid).volume()
                        self.assertAlmostEqual(difference, 0, delta=1e-7)
                    reference = solid

    def test_countersink_rejects_invalid_and_collapsed_dimensions(self):
        valid = dict(through_diameter=4.4, countersink_diameter=8.4,
                     stock_thickness=8, included_angle_deg=90, overrun=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, float("nan"), float("inf"), True, None, "4")]
        cases += [
            {"countersink_diameter": 4.4}, {"countersink_diameter": 4},
            {"included_angle_deg": 180}, {"included_angle_deg": 181},
            {"included_angle_deg": 5e-324}, {"included_angle_deg": 1},
            {"stock_thickness": 1}, {"stock_thickness": 1e20},
            {"overrun": 1e308}, {"through_diameter": 5e-324},
            {"through_diameter": 10 ** 400},
            {"segments": 2}, {"segments": True}, {"segments": 12.5},
        ]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                countersink_tool(**(valid | changes))

    def test_countersink_oracle_rejects_straight_step_wrong_angle_and_wrong_face(self):
        stock = box(24, 22, 8)
        passage = cylinder(2.2, 10).translate((12, 11, -1))
        wrong = (
            stock - passage,
            stock - passage - cylinder(4.2, 3).translate((12, 11, 6)),
            stock - passage - m.Manifold.cylinder(4, 2.2, 4.2, circular_segments=96).translate((12, 11, 4)),
            stock - passage - m.Manifold.cylinder(2, 4.2, 2.2, circular_segments=96).translate((12, 11, 0)),
        )
        for index, solid in enumerate(wrong):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_countersink(solid, 24, 22, 8, [(12, 11)], 4.4, 8.4, 90)

    def test_countersink_coupons_survive_stl_and_glb(self):
        for name, thickness, through, head, angle in (
                ("bracket", 8, 4.4, 8.4, 90), ("lid", 3, 3.4, 6.8, 82)):
            with self.subTest(coupon=name), tempfile.TemporaryDirectory() as directory:
                centers = [(10, 12), (30, 12)]
                solid = box(40, 24, thickness)
                tool = countersink_tool(through, head, stock_thickness=thickness, included_angle_deg=angle)
                for x, y in centers:
                    solid -= tool.translate((x, y, 0))
                self.assert_countersink(solid, 40, 24, thickness, centers, through, head, angle)
                assembly = Assembly("Countersink trial", "+Z up; mm",
                                    assumptions=["Explicit dimensions/angle; physical fit/load unverified."])
                assembly.add_part(Part(name, solid, name, "Concept", "#70c7d7"))
                assembly.add_instance(Instance(name, name))
                output = assembly.export(directory)
                check_exports(Context(assembly), output)
                stl = trimesh.load_mesh(output / "parts" / f"{name}.stl")
                glb = trimesh.load(output / "assembly.glb", force="scene").geometry[name].copy()
                self.assertTrue(np.allclose(glb.bounds, np.array([[0, 0, 0], [40, 24, thickness]])
                                            * .001, atol=2e-7, rtol=0))
                glb.apply_scale(1000)
                for label, mesh in (("STL", stl), ("GLB", glb)):
                    with self.subTest(format=label):
                        self.assert_countersink(mesh_solid(mesh), 40, 24, thickness,
                                                centers, through, head, angle)


class RoundedPocketTests(unittest.TestCase):
    def assert_rounded_pocket(self, solid, width, depth, radius, thickness, pocket_depth,
                              angle=0, segments=96):
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (-20, -16, 0, 20, 16, thickness),
                                    atol=.0002, rtol=0))
        expected = []
        for quadrant, center in enumerate(((width / 2 - radius, depth / 2 - radius),
                (-width / 2 + radius, depth / 2 - radius),
                (-width / 2 + radius, -depth / 2 + radius),
                (width / 2 - radius, -depth / 2 + radius))):
            angles = np.arange(segments // 4 + 1) * math.tau / segments + quadrant * math.pi / 2
            expected.extend(np.column_stack((np.cos(angles), np.sin(angles))) * radius + center)
        expected = np.array(expected)
        edges = np.roll(expected, -1, axis=0) - expected
        area = width * depth - 4 * radius ** 2 + segments * radius ** 2 * math.sin(math.tau / segments) / 2
        floor = thickness - pocket_depth
        self.assertAlmostEqual(solid.volume(), 40 * 32 * thickness - area * pocket_depth, delta=.002)
        aligned = solid.rotate((0, 0, -angle))
        for z in (.001, floor - .001):
            self.assertAlmostEqual(aligned.slice(z).area(), 40 * 32, delta=.002)
            self.assertEqual(len(aligned.slice(z).to_polygons()), 1)
        for z in (floor + .001, (floor + thickness) / 2, thickness - .001):
            section = aligned.slice(z)
            self.assertAlmostEqual(section.area(), 40 * 32 - area, delta=.002)
            holes = []
            for polygon in section.to_polygons():
                following = np.roll(polygon, -1, axis=0)
                cross = polygon[:, 0] * following[:, 1] - following[:, 0] * polygon[:, 1]
                signed_area = cross.sum() / 2
                if signed_area < 0:
                    holes.append((((polygon + following) * cross[:, None]).sum(axis=0) / (6 * signed_area),
                                  polygon))
            self.assertEqual(len(holes), 1)
            center, polygon = holes[0]
            self.assertTrue(np.allclose(center, (0, 0), atol=.0002, rtol=0))
            distances = np.linalg.norm(expected[:, None, :] - polygon[None, :, :], axis=2)
            self.assertLess(distances.min(axis=1).max(), .0002)
            delta = polygon[None, :, :] - expected[:, None, :]
            outside = -(edges[:, None, 0] * delta[:, :, 1] - edges[:, None, 1] * delta[:, :, 0])
            self.assertLessEqual((outside / np.linalg.norm(edges, axis=1)[:, None]).max(), .0002)
            self.assertTrue(np.allclose(polygon.min(axis=0), (-width / 2, -depth / 2), atol=.0002, rtol=0))
            self.assertTrue(np.allclose(polygon.max(axis=0), (width / 2, depth / 2), atol=.0002, rtol=0))
        retained = box(.05, .05, floor - .002).translate((-.025, -.025, .001))
        opening = box(.05, .05, pocket_depth + 2).translate((-.025, -.025, floor + .001))
        corner = box(.02, .02, thickness - .002).translate((width / 2 - .03, depth / 2 - .03, .001))
        wall = box(.05, .05, thickness - .002).translate((width / 2 + .5, -.025, .001))
        for probe, volume in ((retained, retained.volume()), (opening, 0),
                              (corner, corner.volume()), (wall, wall.volume())):
            self.assertAlmostEqual((solid ^ probe.rotate((0, 0, angle))).volume(), volume, delta=1e-8)

    def test_rounded_pocket_envelope_radius_floor_rotation_and_overrun(self):
        for width, depth, radius, thickness, pocket_depth, segments in (
                (18, 10, 1, 8, 4, 96), (18, 10, 3, 8, 4, 96),
                (20, 12, 2, 10, 6, 96), (18, 10, 1, 8, 4, 4), (18, 10, 1, 8, 4, 24)):
            for angle in (0, 37, 90):
                reference = None
                for overrun in (.1, 1, 7):
                    with self.subTest(width=width, depth=depth, radius=radius, angle=angle,
                                      thickness=thickness, pocket_depth=pocket_depth,
                                      segments=segments, overrun=overrun):
                        tool = rounded_rect_pocket_tool(width, depth, corner_radius=radius,
                            stock_thickness=thickness, pocket_depth=pocket_depth,
                            overrun=overrun, segments=segments)
                        self.assertTrue(np.allclose(tool.bounding_box(),
                            (-width / 2, -depth / 2, thickness - pocket_depth,
                             width / 2, depth / 2, thickness + overrun), atol=.0002, rtol=0))
                        solid = box(40, 32, thickness).translate((-20, -16, 0)) - tool.rotate((0, 0, angle))
                        self.assert_rounded_pocket(solid, width, depth, radius, thickness,
                                                   pocket_depth, angle, segments)
                        if reference is not None:
                            self.assertAlmostEqual((solid - reference).volume() + (reference - solid).volume(),
                                                   0, delta=1e-7)
                        reference = solid

    def test_rounded_pocket_rejects_closed_straight_sides_through_and_collapsed_dimensions(self):
        valid = dict(width=18, depth=10, corner_radius=2, stock_thickness=8, pocket_depth=4, overrun=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, float("nan"), float("inf"), True, None, "4")]
        cases += [{"corner_radius": 5}, {"corner_radius": 6}, {"width": 4}, {"depth": 4},
                  {"pocket_depth": 8}, {"pocket_depth": 9}, {"pocket_depth": 1e-20},
                  {"corner_radius": 5e-324}, {"width": 10 ** 400}, {"width": 1e20},
                  {"stock_thickness": 1e20}, {"overrun": 1e20}, {"overrun": 1e-20},
                  {"stock_thickness": 1e308, "pocket_depth": 9e307, "overrun": 1e308},
                  {"segments": 3}, {"segments": 6}, {"segments": True}, {"segments": 12.5}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                rounded_rect_pocket_tool(**(valid | changes))

    def test_rounded_pocket_oracle_rejects_square_wrong_radius_floor_size_and_placement(self):
        stock = box(40, 32, 8).translate((-20, -16, 0))
        tool = rounded_rect_pocket_tool(18, 10, corner_radius=2, stock_thickness=8, pocket_depth=4)
        controls = [stock,
                    stock - box(18, 10, 5).translate((-9, -5, 4)),
                    stock - tool.translate((.5, 0, 0)),
                    stock - tool.rotate((0, 0, 10)),
                    stock - rounded_rect_pocket_tool(18, 10, corner_radius=2,
                        stock_thickness=10, pocket_depth=9).translate((0, 0, -2)),
                    stock - tool.translate((0, 0, -1))]
        for changes in ({"corner_radius": 3}, {"pocket_depth": 3}, {"width": 20}, {"depth": 12}):
            wrong = rounded_rect_pocket_tool(**(dict(width=18, depth=10, corner_radius=2,
                stock_thickness=8, pocket_depth=4) | changes))
            controls.append(stock - wrong)
        for index, solid in enumerate(controls):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_rounded_pocket(solid, 18, 10, 2, 8, 4)

    def test_rounded_pockets_survive_actual_stl_and_glb_sections(self):
        assembly = Assembly("Rounded pocket trial", "+Z up; mm",
                            assumptions=["Explicit profile geometry; component fit and manufacturing unverified."])
        for index, (radius, angle) in enumerate(((1, 0), (3, 37))):
            key = f"radius_{radius}"
            solid = (box(40, 32, 8).translate((-20, -16, 0))
                     - rounded_rect_pocket_tool(18, 10, corner_radius=radius, stock_thickness=8,
                                                pocket_depth=4).rotate((0, 0, angle)))
            assembly.add_part(Part(key, solid, key, "Concept", "#70c7d7"))
            assembly.add_instance(Instance(key, key, Placement((index * 50, 0, 0))))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            for radius, angle in ((1, 0), (3, 37)):
                key = f"radius_{radius}"
                glb = scene.geometry[key].copy()
                self.assertTrue(np.allclose(glb.bounds, np.array([[-20, -16, 0], [20, 16, 8]]) * .001,
                                            atol=2e-7, rtol=0))
                glb.apply_scale(1000)
                for label, mesh in (("STL", trimesh.load_mesh(output / "parts" / f"{key}.stl")), ("GLB", glb)):
                    with self.subTest(radius=radius, angle=angle, format=label):
                        self.assert_rounded_pocket(mesh_solid(mesh), 18, 10, radius, 8, 4, angle)


class SlotTests(unittest.TestCase):
    def assert_slot(self, solid, length, width, thickness, angle=0, segments=96):
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (-20, -16, 0, 20, 16, thickness),
                                    atol=.0002, rtol=0))
        radius, offset = width / 2, (length - width) / 2
        angles = np.arange(segments // 2 + 1) * math.tau / segments - math.pi / 2
        right = radius * np.column_stack((np.cos(angles), np.sin(angles))) + (offset, 0)
        left = radius * np.column_stack((np.cos(angles + math.pi), np.sin(angles + math.pi))) - (offset, 0)
        expected = np.concatenate((right, left))
        edges = np.roll(expected, -1, axis=0) - expected
        area = (length - width) * width + segments / 2 * radius ** 2 * math.sin(math.tau / segments)
        aligned = solid.rotate((0, 0, -angle))
        for z in (.001, thickness / 2, thickness - .001):
            section = aligned.slice(z)
            self.assertAlmostEqual(section.area(), 40 * 32 - area, delta=.002)
            holes = []
            for polygon in section.to_polygons():
                following = np.roll(polygon, -1, axis=0)
                cross = polygon[:, 0] * following[:, 1] - following[:, 0] * polygon[:, 1]
                signed_area = cross.sum() / 2
                if signed_area < 0:
                    holes.append((((polygon + following) * cross[:, None]).sum(axis=0) / (6 * signed_area),
                                  polygon))
            self.assertEqual(len(holes), 1)
            center, polygon = holes[0]
            self.assertTrue(np.allclose(center, (0, 0), atol=.0002, rtol=0))
            distances = np.linalg.norm(expected[:, None, :] - polygon[None, :, :], axis=2)
            self.assertLess(distances.min(axis=1).max(), .0002)
            delta = polygon[None, :, :] - expected[:, None, :]
            outside = -(edges[:, None, 0] * delta[:, :, 1] - edges[:, None, 1] * delta[:, :, 0])
            self.assertLessEqual((outside / np.linalg.norm(edges, axis=1)[:, None]).max(), .0002)
        passage = box(length - width, .1, thickness + 2).translate((-offset, -.05, -1))
        retained = box(.05, .05, thickness - .002).translate((-.025, width / 2 + .1, .001))
        for probe, volume in ((passage, 0), (retained, retained.volume())):
            self.assertAlmostEqual((solid ^ probe.rotate((0, 0, angle))).volume(), volume, delta=1e-8)

    def test_slot_end_to_end_dimensions_rotations_facets_and_overrun(self):
        for length, width, thickness, segments in (
                (16, 5.4, 6, 96), (20, 5.4, 6, 96), (16, 7.4, 6, 96),
                (16, 5.4, 8, 96), (16, 5.4, 6, 4), (16, 5.4, 6, 24)):
            for angle in (0, 37, 90):
                reference = None
                for overrun in (.1, 1, 7):
                    with self.subTest(length=length, width=width, thickness=thickness,
                                      segments=segments, angle=angle, overrun=overrun):
                        tool = slot_tool(length, width, stock_thickness=thickness,
                                         overrun=overrun, segments=segments)
                        self.assertTrue(np.allclose(tool.bounding_box(),
                            (-length / 2, -width / 2, -overrun, length / 2, width / 2, thickness + overrun),
                            atol=.0002, rtol=0))
                        solid = box(40, 32, thickness).translate((-20, -16, 0)) - tool.rotate((0, 0, angle))
                        self.assert_slot(solid, length, width, thickness, angle, segments)
                        if reference is not None:
                            difference = (solid - reference).volume() + (reference - solid).volume()
                            self.assertAlmostEqual(difference, 0, delta=1e-7)
                        reference = solid

    def test_slot_rejects_invalid_and_collapsed_dimensions(self):
        valid = dict(length=16, width=5.4, stock_thickness=6, overrun=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, float("nan"), float("inf"), True, None, "4")]
        cases += [
            {"length": 5.4}, {"length": 5}, {"length": 10 ** 400},
            {"width": 5e-324}, {"length": 1e20, "width": 1},
            {"stock_thickness": 1e20}, {"overrun": 1e308},
            {"segments": 3}, {"segments": 6}, {"segments": True}, {"segments": 12.5},
        ]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                slot_tool(**(valid | changes))

    def test_slot_oracle_rejects_circle_rectangle_disconnected_ends_and_blind_cut(self):
        stock = box(40, 32, 6).translate((-20, -16, 0))
        cap = cylinder(2.7, 8).translate((0, 0, -1))
        wrong = (
            (stock - cap, 0),
            (stock - box(16, 5.4, 8).translate((-8, -2.7, -1)), 0),
            (stock - cap.translate((-5.3, 0, 0)) - cap.translate((5.3, 0, 0)), 0),
            (stock - m.Manifold.batch_hull([cap.translate((-8, 0, 0)), cap.translate((8, 0, 0))]), 0),
            (stock - slot_tool(16, 5.4, stock_thickness=3).translate((0, 0, 4)), 0),
            (stock - slot_tool(16, 5.4, stock_thickness=6), 37),
            (stock - slot_tool(16, 5.4, stock_thickness=6).translate((.5, 0, 0)), 0),
        )
        for index, (solid, angle) in enumerate(wrong):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_slot(solid, 16, 5.4, 6, angle)

    def test_slot_horizontal_and_rotated_coupons_survive_stl_and_glb(self):
        assembly = Assembly("Slot trial", "+Z up; mm",
                            assumptions=["Explicit dimensions; physical fit/load unverified."])
        for index, (name, angle) in enumerate((("horizontal", 0), ("diagonal", 37))):
            solid = (box(40, 32, 6).translate((-20, -16, 0))
                     - slot_tool(16, 5.4, stock_thickness=6).rotate((0, 0, angle)))
            self.assert_slot(solid, 16, 5.4, 6, angle)
            assembly.add_part(Part(name, solid, name, "Concept", "#70c7d7"))
            assembly.add_instance(Instance(name, name, Placement((index * 50, 0, 0))))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            for name, angle in (("horizontal", 0), ("diagonal", 37)):
                stl = trimesh.load_mesh(output / "parts" / f"{name}.stl")
                glb = scene.geometry[name].copy()
                self.assertTrue(np.allclose(glb.bounds, np.array([[-20, -16, 0], [20, 16, 6]])
                                            * .001, atol=2e-7, rtol=0))
                glb.apply_scale(1000)
                for label, mesh in (("STL", stl), ("GLB", glb)):
                    with self.subTest(part=name, format=label):
                        self.assert_slot(mesh_solid(mesh), 16, 5.4, 6, angle)


class HexNutPocketTests(MountingHoleAssertions, unittest.TestCase):
    def assert_hex_pocket(self, solid, across_flats, thickness, depth, angle=0, through=0):
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (-20, -16, 0, 20, 16, thickness),
                                    atol=.0002, rtol=0))
        floor = thickness - depth
        aligned = solid.rotate((0, 0, -angle))
        for z in (.001, floor - .001):
            if through:
                self.assert_hole_section(aligned, z, 40, 32, [(0, 0)], through, 96)
            else:
                self.assertAlmostEqual(aligned.slice(z).area(), 40 * 32, delta=.002)
                self.assertEqual(len(aligned.slice(z).to_polygons()), 1)
        angles = np.arange(6) * math.pi / 3
        vertices = across_flats / math.sqrt(3) * np.column_stack((
            np.cos(angles + math.pi / 6), np.sin(angles + math.pi / 6)))
        normals = np.column_stack((np.cos(angles), np.sin(angles)))
        for z in (floor + .001, thickness - .001):
            section = aligned.slice(z)
            self.assertAlmostEqual(section.area(), 40 * 32 - math.sqrt(3) / 2 * across_flats ** 2,
                                   delta=.002)
            holes = []
            for polygon in section.to_polygons():
                following = np.roll(polygon, -1, axis=0)
                cross = polygon[:, 0] * following[:, 1] - following[:, 0] * polygon[:, 1]
                area = cross.sum() / 2
                if area < 0:
                    holes.append((((polygon + following) * cross[:, None]).sum(axis=0) / (6 * area),
                                  polygon))
            self.assertEqual(len(holes), 1)
            center, polygon = holes[0]
            self.assertTrue(np.allclose(center, (0, 0), atol=.0002, rtol=0))
            distances = np.linalg.norm(vertices[:, None, :] - polygon[None, :, :], axis=2)
            self.assertLess(distances.min(axis=1).max(), .0002)
            self.assertLessEqual((polygon @ normals.T - across_flats / 2).max(), .0002)
        radial = (through + across_flats) / 4 if through else 0
        retained = box(.05, .05, floor - .002).translate((radial - .025, -.025, .001))
        self.assertAlmostEqual((solid ^ retained.rotate((0, 0, angle))).volume(), retained.volume(), delta=1e-8)
        cavity = box(.1, .1, depth - .002).translate((-.05, -.05, floor + .001))
        self.assertAlmostEqual((solid ^ cavity).volume(), 0, delta=1e-8)
        if through:
            passage = box(.1, .1, thickness + 2).translate((-.05, -.05, -1))
            self.assertAlmostEqual((solid ^ passage).volume(), 0, delta=1e-8)

    def test_hex_pocket_across_flats_floor_orientation_and_overrun(self):
        for across_flats, thickness, depth in ((8.2, 8, 3.4), (10.2, 8, 3.4),
                                                (8.2, 10, 3.4), (8.2, 8, 2.4)):
            for angle in (0, 17, 90):
                reference = None
                for overrun in (.1, 1, 7):
                    with self.subTest(across_flats=across_flats, thickness=thickness,
                                      depth=depth, angle=angle, overrun=overrun):
                        tool = hex_nut_pocket_tool(across_flats, stock_thickness=thickness,
                                                   pocket_depth=depth, overrun=overrun)
                        radius = across_flats / math.sqrt(3)
                        self.assertTrue(np.allclose(tool.bounding_box(),
                            (-across_flats / 2, -radius, thickness - depth,
                             across_flats / 2, radius, thickness + overrun), atol=.0002, rtol=0))
                        solid = box(40, 32, thickness).translate((-20, -16, 0)) - tool.rotate((0, 0, angle))
                        self.assert_hex_pocket(solid, across_flats, thickness, depth, angle)
                        if reference is not None:
                            difference = (solid - reference).volume() + (reference - solid).volume()
                            self.assertAlmostEqual(difference, 0, delta=1e-7)
                        reference = solid

    def test_hex_pocket_rejects_invalid_and_collapsed_dimensions(self):
        valid = dict(across_flats=8.2, stock_thickness=8, pocket_depth=3.4, overrun=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, float("nan"), float("inf"), True, None, "4")]
        cases += [
            {"pocket_depth": 8}, {"pocket_depth": 9}, {"stock_thickness": 1e20},
            {"across_flats": 5e-324}, {"across_flats": 1.7e308},
            {"across_flats": 10 ** 400}, {"overrun": 1e308},
        ]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                hex_nut_pocket_tool(**(valid | changes))

    def test_hex_pocket_oracle_rejects_round_wrong_size_face_depth_and_placement(self):
        stock = box(40, 32, 8).translate((-20, -16, 0))
        radius = 8.2 / math.sqrt(3)
        hexagon = cylinder(radius, 4.4, 6).rotate((0, 0, 30))
        wrong = (
            stock - cylinder(radius, 4.4).translate((0, 0, 4.6)),
            stock - cylinder(8.2 / 2, 4.4, 6).rotate((0, 0, 30)).translate((0, 0, 4.6)),
            stock - cylinder(radius, 10, 6).rotate((0, 0, 30)).translate((0, 0, -1)),
            stock - hexagon.translate((0, 0, -1)),
            stock - cylinder(radius, 3.4, 6).rotate((0, 0, 30)).translate((0, 0, 5.6)),
            stock - hexagon.translate((.5, 0, 4.6)),
            stock - hexagon.rotate((0, 0, 30)).translate((0, 0, 4.6)),
        )
        for index, solid in enumerate(wrong):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_hex_pocket(solid, 8.2, 8, 3.4)

    def test_hex_pocket_blind_and_separate_passage_survive_stl_and_glb(self):
        assembly = Assembly("Hex pocket trial", "+Z up; mm",
                            assumptions=["Explicit pocket dimensions; hardware retention/fit/load unverified."])
        cases = (("blind", 0, 0), ("with_passage", 30, 4.6))
        for index, (name, angle, through) in enumerate(cases):
            tool = hex_nut_pocket_tool(8.2, stock_thickness=8, pocket_depth=3.4)
            if through:
                tool += cylinder(through / 2, 10).translate((0, 0, -1))
            solid = box(40, 32, 8).translate((-20, -16, 0)) - tool.rotate((0, 0, angle))
            self.assert_hex_pocket(solid, 8.2, 8, 3.4, angle, through)
            assembly.add_part(Part(name, solid, name, "Concept", "#70c7d7"))
            assembly.add_instance(Instance(name, name, Placement((index * 50, 0, 0))))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            for name, angle, through in cases:
                stl = trimesh.load_mesh(output / "parts" / f"{name}.stl")
                glb = scene.geometry[name].copy()
                self.assertTrue(np.allclose(glb.bounds, np.array([[-20, -16, 0], [20, 16, 8]])
                                            * .001, atol=2e-7, rtol=0))
                glb.apply_scale(1000)
                for label, mesh in (("STL", stl), ("GLB", glb)):
                    with self.subTest(part=name, format=label):
                        self.assert_hex_pocket(mesh_solid(mesh), 8.2, 8, 3.4, angle, through)


class MountingBossTests(MountingHoleAssertions, unittest.TestCase):
    def assert_ring_section(self, solid, z, outer, bore, segments):
        section = solid.slice(z)
        coefficient = segments / 2 * math.sin(math.tau / segments)
        self.assertAlmostEqual(section.area(), coefficient * ((outer / 2) ** 2 - (bore / 2) ** 2),
                               delta=.002)
        polygons = section.to_polygons()
        self.assertEqual(len(polygons), 2)
        angles = np.arange(segments) * math.tau / segments
        unit = np.column_stack((np.cos(angles), np.sin(angles)))
        normals = np.column_stack((np.cos(angles + math.pi / segments),
                                   np.sin(angles + math.pi / segments)))
        signs = []
        for polygon in polygons:
            following = np.roll(polygon, -1, axis=0)
            cross = polygon[:, 0] * following[:, 1] - following[:, 0] * polygon[:, 1]
            area = cross.sum() / 2
            signs.append(area > 0)
            radius = (outer if area > 0 else bore) / 2
            center = ((polygon + following) * cross[:, None]).sum(axis=0) / (6 * area)
            self.assertTrue(np.allclose(center, (0, 0), atol=.0002, rtol=0))
            distances = np.linalg.norm((radius * unit)[:, None, :] - polygon[None, :, :], axis=2)
            self.assertLess(distances.min(axis=1).max(), .0002)
            self.assertLessEqual((polygon @ normals.T - radius * math.cos(math.pi / segments)).max(), .0002)
        self.assertEqual(sorted(signs), [False, True])

    def assert_boss(self, boss, outer, bore, height, overlap, segments=96):
        self.assertEqual(boss.status(), m.Error.NoError)
        self.assertEqual(len(boss.decompose()), 1)
        angles = np.arange(segments) * math.tau / segments
        vertices = outer / 2 * np.column_stack((np.cos(angles), np.sin(angles)))
        bounds = (*vertices.min(axis=0), -overlap, *vertices.max(axis=0), height)
        self.assertTrue(np.allclose(boss.bounding_box(), bounds, atol=.0002, rtol=0))
        for z in (-overlap + .001, -.001, .001, height - .001):
            self.assert_ring_section(boss, z, outer, bore, segments)
        passage = box(.1, .1, height + overlap + 2).translate((-.05, -.05, -overlap - 1))
        self.assertAlmostEqual((boss ^ passage).volume(), 0, delta=1e-8)
        root = box(.05, .05, height + overlap - .002).translate(
            ((outer + bore) / 4 - .025, -.025, -overlap + .001))
        self.assertAlmostEqual((boss ^ root).volume(), root.volume(), delta=1e-8)

    def assert_fused_mount(self, solid, outer, bore, height, base, through=False, segments=96):
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (-16, -12, 0, 16, 12, base + height),
                                    atol=.0002, rtol=0))
        for z in (.001, base - .001):
            if through:
                self.assert_hole_section(solid, z, 32, 24, [(0, 0)], bore, segments)
            else:
                self.assertAlmostEqual(solid.slice(z).area(), 32 * 24, delta=.002)
        for z in (base + .001, base + height - .001):
            self.assert_ring_section(solid, z, outer, bore, segments)
        root = box(.05, .05, .4).translate(((outer + bore) / 4 - .025, -.025, base - .2))
        self.assertAlmostEqual((solid ^ root).volume(), root.volume(), delta=1e-8)
        floor = box(.1, .1, base - .002).translate((-.05, -.05, .001))
        self.assertAlmostEqual((solid ^ floor).volume(), 0 if through else floor.volume(), delta=1e-8)

    def test_mounting_boss_dimensions_facets_and_finite_base_overlap(self):
        for outer, bore, height, segments in ((10, 4.6, 8, 96), (12, 4.6, 8, 96),
                                              (10, 6, 8, 96), (10, 4.6, 10, 96),
                                              (10, 4.6, 8, 3), (10, 4.6, 8, 24)):
            stock = box(32, 24, 4).translate((-16, -12, 0))
            reference = None
            for overlap in (.2, 1, 2):
                with self.subTest(outer=outer, bore=bore, height=height, segments=segments, overlap=overlap):
                    boss = mounting_boss(outer, bore, height=height, base_overlap=overlap, segments=segments)
                    self.assert_boss(boss, outer, bore, height, overlap, segments)
                    placed = boss.translate((0, 0, 4))
                    coefficient = segments / 2 * math.sin(math.tau / segments)
                    self.assertAlmostEqual((stock ^ placed).volume(),
                        coefficient * ((outer / 2) ** 2 - (bore / 2) ** 2) * overlap, delta=1e-7)
                    fused = stock + placed
                    self.assert_fused_mount(fused, outer, bore, height, 4, segments=segments)
                    if reference is not None:
                        difference = (fused - reference).volume() + (reference - fused).volume()
                        self.assertAlmostEqual(difference, 0, delta=1e-7)
                    reference = fused

    def test_mounting_boss_rejects_invalid_and_collapsed_dimensions(self):
        valid = dict(outer_diameter=10, bore_diameter=4.6, height=8, base_overlap=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, float("nan"), float("inf"), True, None, "4")]
        cases += [
            {"bore_diameter": 10}, {"bore_diameter": 11},
            {"bore_diameter": 5e-324}, {"outer_diameter": 10 ** 400},
            {"height": 1e308, "base_overlap": 1e308},
            {"height": 1e20}, {"base_overlap": 1e20},
            {"segments": 2}, {"segments": True}, {"segments": 12.5},
        ]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                mounting_boss(**(valid | changes))

    def test_mounting_boss_oracle_rejects_solid_wrong_bore_datum_and_registration(self):
        outer = cylinder(5, 9)
        ring = outer - cylinder(2.3, 9)
        wrong = (
            outer.translate((0, 0, -1)),
            (outer - cylinder(1.8, 9)).translate((0, 0, -1)),
            ring,
            (cylinder(5, 8) - cylinder(2.3, 8)),
            (outer - cylinder(2.3, 9).translate((.5, 0, 0))).translate((0, 0, -1)),
            (outer - cylinder(2.3, 9).rotate((0, 0, 1.875))).translate((0, 0, -1)),
        )
        for index, boss in enumerate(wrong):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_boss(boss, 10, 4.6, 8, 1)

    def test_mounting_boss_fused_blind_and_drilled_bases_survive_stl_and_glb(self):
        assembly = Assembly("Mounting boss trial", "+Z up; mm",
                            assumptions=["Explicit base overlap; hardware fit/joint strength unverified."])
        for index, (name, through) in enumerate((("blind_base", False), ("drilled_base", True))):
            solid = (box(32, 24, 4).translate((-16, -12, 0))
                     + mounting_boss(10, 4.6, height=8, base_overlap=1).translate((0, 0, 4)))
            if through:
                solid -= cylinder(2.3, 14).translate((0, 0, -1))
            self.assert_fused_mount(solid, 10, 4.6, 8, 4, through)
            assembly.add_part(Part(name, solid, name, "Concept", "#70c7d7"))
            assembly.add_instance(Instance(name, name, Placement((index * 45, 0, 0))))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            for name, through in (("blind_base", False), ("drilled_base", True)):
                stl = trimesh.load_mesh(output / "parts" / f"{name}.stl")
                glb = scene.geometry[name].copy()
                self.assertTrue(np.allclose(glb.bounds, np.array([[-16, -12, 0], [16, 12, 12]])
                                            * .001, atol=2e-7, rtol=0))
                glb.apply_scale(1000)
                for label, mesh in (("STL", stl), ("GLB", glb)):
                    with self.subTest(part=name, format=label):
                        self.assert_fused_mount(mesh_solid(mesh), 10, 4.6, 8, 4, through)


class RectangularRimAssertions:
    def assert_rim_section(self, solid, z, width, depth, wall, offset=(0, 0)):
        section = solid.slice(z)
        self.assertAlmostEqual(section.area(), width * depth - (width - 2 * wall) * (depth - 2 * wall),
                               delta=.002)
        polygons = section.to_polygons()
        self.assertEqual(len(polygons), 2)
        signs = []
        for polygon in polygons:
            following = np.roll(polygon, -1, axis=0)
            cross = polygon[:, 0] * following[:, 1] - following[:, 0] * polygon[:, 1]
            area = cross.sum() / 2
            signs.append(area > 0)
            inset = 0 if area > 0 else wall
            vertices = np.array(((inset, inset), (width - inset, inset),
                                 (width - inset, depth - inset), (inset, depth - inset))) + offset
            centroid = ((polygon + following) * cross[:, None]).sum(axis=0) / (6 * area)
            self.assertTrue(np.allclose(centroid, np.array((width / 2, depth / 2)) + offset,
                                        atol=.0002, rtol=0))
            distances = np.linalg.norm(vertices[:, None, :] - polygon[None, :, :], axis=2)
            self.assertLess(distances.min(axis=1).max(), .0002)
            self.assertTrue(np.allclose(polygon.min(axis=0), vertices.min(axis=0), atol=.0002, rtol=0))
            self.assertTrue(np.allclose(polygon.max(axis=0), vertices.max(axis=0), atol=.0002, rtol=0))
        self.assertEqual(sorted(signs), [False, True])


class EnclosureLipTests(RectangularRimAssertions, unittest.TestCase):
    def assert_lip(self, lip, width, depth, wall, height, overlap):
        self.assertEqual(lip.status(), m.Error.NoError)
        self.assertEqual(len(lip.decompose()), 1)
        self.assertTrue(np.allclose(lip.bounding_box(), (0, 0, -overlap, width, depth, height),
                                    atol=.0002, rtol=0))
        for z in (-overlap + .001, -.001, .001, height - .001):
            self.assert_rim_section(lip, z, width, depth, wall)
        opening = box(.1, .1, height + overlap + 2).translate(
            (width / 2 - .05, depth / 2 - .05, -overlap - 1))
        self.assertAlmostEqual((lip ^ opening).volume(), 0, delta=1e-8)
        for x, y in ((wall / 2, depth / 2), (width - wall / 2, depth / 2),
                     (width / 2, wall / 2), (width / 2, depth - wall / 2)):
            material = box(.05, .05, height + overlap - .002).translate(
                (x - .025, y - .025, -overlap + .001))
            self.assertAlmostEqual((lip ^ material).volume(), material.volume(), delta=1e-8)

    def assert_lid(self, solid, width, depth, wall, height, base):
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (0, 0, 0, width + 4, depth + 4, base + height),
                                    atol=.0002, rtol=0))
        for z in (.001, base - .001):
            self.assertAlmostEqual(solid.slice(z).area(), (width + 4) * (depth + 4), delta=.002)
        for z in (base + .001, base + height - .001):
            self.assert_rim_section(solid, z, width, depth, wall, (2, 2))
        floor = box(.1, .1, base - .002).translate((width / 2 + 1.95, depth / 2 + 1.95, .001))
        self.assertAlmostEqual((solid ^ floor).volume(), floor.volume(), delta=1e-8)
        cavity = box(.1, .1, height - .002).translate(
            (width / 2 + 1.95, depth / 2 + 1.95, base + .001))
        self.assertAlmostEqual((solid ^ cavity).volume(), 0, delta=1e-8)
        for x, y in ((wall / 2, depth / 2), (width - wall / 2, depth / 2),
                     (width / 2, wall / 2), (width / 2, depth - wall / 2)):
            root = box(.05, .05, .4).translate((x + 1.975, y + 1.975, base - .2))
            self.assertAlmostEqual((solid ^ root).volume(), root.volume(), delta=1e-8)

    def test_lip_uniform_walls_datums_and_finite_base_overlap(self):
        for width, depth, wall, height in ((36, 28, 2, 5), (40, 28, 2, 5),
                                           (36, 32, 2, 5), (36, 28, 3, 5), (36, 28, 2, 7)):
            base = box(width + 4, depth + 4, 4)
            reference = None
            for overlap in (.2, 1, 2):
                with self.subTest(width=width, depth=depth, wall=wall, height=height, overlap=overlap):
                    lip = enclosure_lip(width, depth, wall_thickness=wall, height=height, base_overlap=overlap)
                    self.assert_lip(lip, width, depth, wall, height, overlap)
                    placed = lip.translate((2, 2, 4))
                    area = width * depth - (width - 2 * wall) * (depth - 2 * wall)
                    self.assertAlmostEqual((base ^ placed).volume(), area * overlap, delta=1e-7)
                    fused = base + placed
                    self.assert_lid(fused, width, depth, wall, height, 4)
                    if reference is not None:
                        self.assertAlmostEqual((fused - reference).volume() + (reference - fused).volume(),
                                               0, delta=1e-7)
                    reference = fused
        promoted = enclosure_lip(31.4, 23.4, wall_thickness=2, height=2.8, base_overlap=.2)
        existing = (box(31.4, 23.4, 3) - box(27.4, 19.4, 5).translate((2, 2, -1))).translate((0, 0, -.2))
        self.assertAlmostEqual((promoted - existing).volume() + (existing - promoted).volume(), 0, delta=1e-7)

    def test_lip_rejects_invalid_closed_and_collapsed_dimensions(self):
        valid = dict(outer_width=36, outer_depth=28, wall_thickness=2, height=5, base_overlap=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, float("nan"), float("inf"), True, None, "4")]
        cases += [{"wall_thickness": 14}, {"wall_thickness": 15}, {"wall_thickness": 1e-20},
                  {"outer_width": 4}, {"outer_depth": 4}, {"outer_width": 10 ** 400},
                  {"height": 1e308, "base_overlap": 1e308}, {"height": 1e20}, {"base_overlap": 1e20}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                enclosure_lip(**(valid | changes))

    def test_lip_oracle_rejects_filled_scaled_shifted_and_wrong_root_controls(self):
        outer = box(36, 28, 6)
        inner = box(32, 24, 6).translate((2, 2, 0))
        lip = (outer - inner).translate((0, 0, -1))
        wrong = (outer.translate((0, 0, -1)),
                 (outer - box(30, 22, 6).translate((3, 3, 0))).translate((0, 0, -1)),
                 (outer - box(30.6, 23.8, 6).translate((2.7, 2.1, 0))).translate((0, 0, -1)),
                 (outer - inner.translate((.3, 0, 0))).translate((0, 0, -1)),
                 lip.translate((0, 0, 1)),
                 (box(36, 28, 5) - box(32, 24, 5).translate((2, 2, 0))),
                 lip + box(36, 28, .25).translate((0, 0, -1)))
        for index, control in enumerate(wrong):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_lip(control, 36, 28, 2, 5, 1)

    def test_fused_lip_survives_actual_stl_and_glb_sections(self):
        solid = box(40, 32, 4) + enclosure_lip(
            36, 28, wall_thickness=2, height=5, base_overlap=1).translate((2, 2, 4))
        self.assert_lid(solid, 36, 28, 2, 5, 4)
        assembly = Assembly("Enclosure lip trial", "+Z up; mm",
                            assumptions=["Rectangular geometry only; mating fit/sealing unverified."])
        assembly.add_part(Part("lipped_lid", solid, "Lipped lid", "Concept", "#70c7d7"))
        assembly.add_instance(Instance("lid", "lipped_lid"))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            glb = scene.geometry["lipped_lid"].copy()
            self.assertTrue(np.allclose(glb.bounds, np.array([[0, 0, 0], [40, 32, 9]]) * .001,
                                        atol=2e-7, rtol=0))
            glb.apply_scale(1000)
            for label, mesh in (("STL", trimesh.load_mesh(output / "parts" / "lipped_lid.stl")), ("GLB", glb)):
                with self.subTest(format=label):
                    self.assert_lid(mesh_solid(mesh), 36, 28, 2, 5, 4)


class EnclosureShellTests(RectangularRimAssertions, unittest.TestCase):
    def assert_shell(self, shell, width, depth, height, wall, floor):
        self.assertEqual(shell.status(), m.Error.NoError)
        self.assertEqual(len(shell.decompose()), 1)
        self.assertTrue(np.allclose(shell.bounding_box(), (0, 0, 0, width, depth, height),
                                    atol=.0002, rtol=0))
        for z in (.001, floor - .001):
            section = shell.slice(z)
            self.assertAlmostEqual(section.area(), width * depth, delta=.002)
            polygons = section.to_polygons()
            self.assertEqual(len(polygons), 1)
            vertices = np.array(((0, 0), (width, 0), (width, depth), (0, depth)))
            self.assertLess(np.linalg.norm(vertices[:, None, :] - polygons[0][None, :, :], axis=2)
                            .min(axis=1).max(), .0002)
        for z in (floor + .001, (floor + height) / 2, height - .001):
            self.assert_rim_section(shell, z, width, depth, wall)
        retained = box(.1, .1, floor - .002).translate((width / 2 - .05, depth / 2 - .05, .001))
        self.assertAlmostEqual((shell ^ retained).volume(), retained.volume(), delta=1e-8)
        opening = box(.1, .1, height + 2).translate(
            (width / 2 - .05, depth / 2 - .05, floor + .001))
        self.assertAlmostEqual((shell ^ opening).volume(), 0, delta=1e-8)
        for x, y in ((wall / 2, depth / 2), (width - wall / 2, depth / 2),
                     (width / 2, wall / 2), (width / 2, depth - wall / 2)):
            material = box(.05, .05, height - .002).translate((x - .025, y - .025, .001))
            self.assertAlmostEqual((shell ^ material).volume(), material.volume(), delta=1e-8)

    def test_shell_uniform_walls_floor_total_height_and_overrun_invariance(self):
        for width, depth, height, wall, floor in ((36, 28, 12, 2, 2), (40, 28, 12, 2, 2),
                (36, 32, 12, 2, 2), (36, 28, 16, 2, 2), (36, 28, 12, 3, 2), (36, 28, 12, 2, 3)):
            reference = None
            for overrun in (.1, 1, 7):
                with self.subTest(width=width, depth=depth, height=height, wall=wall, floor=floor, overrun=overrun):
                    shell = enclosure_shell(width, depth, height=height, wall_thickness=wall,
                                            floor_thickness=floor, overrun=overrun)
                    self.assert_shell(shell, width, depth, height, wall, floor)
                    if reference is not None:
                        self.assertAlmostEqual((shell - reference).volume() + (reference - shell).volume(),
                                               0, delta=1e-7)
                    reference = shell
        existing = box(36, 28, 12) - box(32, 24, 11).translate((2, 2, 2))
        promoted = enclosure_shell(36, 28, height=12, wall_thickness=2, floor_thickness=2)
        self.assertAlmostEqual((promoted - existing).volume() + (existing - promoted).volume(), 0, delta=1e-7)

    def test_shell_rejects_closed_and_invalid_dimensions(self):
        valid = dict(outer_width=36, outer_depth=28, height=12, wall_thickness=2,
                     floor_thickness=2, overrun=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, float("nan"), float("inf"), True, None, "4")]
        cases += [{"floor_thickness": 12}, {"floor_thickness": 13}, {"wall_thickness": 14},
                  {"wall_thickness": 15}, {"wall_thickness": 1e-20}, {"floor_thickness": 1e-20},
                  {"outer_width": 4}, {"outer_depth": 4}, {"outer_width": 10 ** 400},
                  {"height": 1e20}, {"overrun": 1e20}, {"overrun": 1e-20},
                  {"height": 1e308, "floor_thickness": 1e307, "overrun": 1e308}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                enclosure_shell(**(valid | changes))

    def test_shell_oracle_rejects_filled_scaled_shifted_and_wrong_floor_controls(self):
        outer = box(36, 28, 12)
        wrong = (outer,
                 outer - box(30, 22, 11).translate((3, 3, 2)),
                 outer - box(30.6, 23.8, 11).translate((2.7, 2.1, 2)),
                 outer - box(32, 24, 11).translate((2.3, 2, 2)),
                 outer - box(32, 24, 14).translate((2, 2, -1)),
                 outer - box(32, 24, 10).translate((2, 2, 3)),
                 outer - box(32, 24, 10).translate((2, 2, 0)),
                 box(36, 28, 2))
        for index, shell in enumerate(wrong):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_shell(shell, 36, 28, 12, 2, 2)

    def test_shell_survives_actual_stl_and_glb_sections(self):
        shell = enclosure_shell(36, 28, height=12, wall_thickness=2, floor_thickness=2)
        self.assert_shell(shell, 36, 28, 12, 2, 2)
        assembly = Assembly("Enclosure shell trial", "+Z up; mm",
                            assumptions=["Open-top geometry only; fit/strength/sealing unverified."])
        assembly.add_part(Part("shell", shell, "Shell", "Concept", "#70c7d7"))
        assembly.add_instance(Instance("shell", "shell"))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            glb = scene.geometry["shell"].copy()
            self.assertTrue(np.allclose(glb.bounds, np.array([[0, 0, 0], [36, 28, 12]]) * .001,
                                        atol=2e-7, rtol=0))
            glb.apply_scale(1000)
            for label, mesh in (("STL", trimesh.load_mesh(output / "parts" / "shell.stl")), ("GLB", glb)):
                with self.subTest(format=label):
                    self.assert_shell(mesh_solid(mesh), 36, 28, 12, 2, 2)


class GussetRibTests(unittest.TestCase):
    def assert_profile(self, solid, z, vertices):
        vertices = np.array(vertices)
        following = np.roll(vertices, -1, axis=0)
        area = abs((vertices[:, 0] * following[:, 1] - following[:, 0] * vertices[:, 1]).sum()) / 2
        section = solid.slice(z)
        self.assertAlmostEqual(section.area(), area, delta=.002)
        polygons = section.to_polygons()
        self.assertEqual(len(polygons), 1)
        polygon = polygons[0]
        self.assertLess(np.linalg.norm(vertices[:, None, :] - polygon[None, :, :], axis=2)
                        .min(axis=1).max(), .0002)
        edges = following - vertices
        delta = polygon[:, None, :] - vertices
        fractions = np.clip((delta * edges).sum(axis=2) / (edges * edges).sum(axis=1), 0, 1)
        nearest = vertices + fractions[:, :, None] * edges
        self.assertLess(np.linalg.norm(polygon[:, None, :] - nearest, axis=2).min(axis=1).max(), .0002)

    def assert_rib(self, rib, length, height, thickness, base_overlap, wall_overlap):
        self.assertEqual(rib.status(), m.Error.NoError)
        self.assertEqual(len(rib.decompose()), 1)
        self.assertTrue(np.allclose(rib.bounding_box(),
            (-wall_overlap, -thickness / 2, -base_overlap, length, thickness / 2, height),
            atol=.0002, rtol=0))
        for z in (-base_overlap + .001, -.001, .001, height / 4, height / 2,
                  3 * height / 4, height - .001):
            end = length if z < 0 else length * (1 - z / height)
            self.assert_profile(rib, z, ((-wall_overlap, -thickness / 2), (end, -thickness / 2),
                                         (end, thickness / 2), (-wall_overlap, thickness / 2)))
        expected = thickness * (length * height / 2 + wall_overlap * height
                                + base_overlap * (length + wall_overlap))
        self.assertAlmostEqual(rib.volume(), expected, delta=.002)
        inside = box(.05, .05, .05).translate((length / 4 - .025, -.025, height / 4 - .025))
        outside = box(.05, .05, .05).translate((3 * length / 4 - .025, -.025, 3 * height / 4 - .025))
        self.assertAlmostEqual((rib ^ inside).volume(), inside.volume(), delta=1e-8)
        self.assertAlmostEqual((rib ^ outside).volume(), 0, delta=1e-8)

    def supports(self, length, height):
        base = box(length + 8, 20, 4).translate((-4, -10, 0))
        wall = box(4, 20, height + 2).translate((-4, -10, 4))
        return base, wall

    def assert_corner(self, solid, length, height, thickness):
        self.assertEqual(solid.status(), m.Error.NoError)
        self.assertEqual(len(solid.decompose()), 1)
        self.assertTrue(np.allclose(solid.bounding_box(), (-4, -10, 0, length + 4, 10, height + 6),
                                    atol=.0002, rtol=0))
        for z in (.001, 3.999):
            self.assert_profile(solid, z, ((-4, -10), (length + 4, -10),
                                           (length + 4, 10), (-4, 10)))
        for z in (.001, height / 4, height / 2, 3 * height / 4, height - .001):
            end = length * (1 - z / height)
            self.assert_profile(solid, z + 4, ((-4, -10), (0, -10), (0, -thickness / 2),
                (end, -thickness / 2), (end, thickness / 2), (0, thickness / 2), (0, 10), (-4, 10)))
        for z in (height + 4.001, height + 5.999):
            self.assert_profile(solid, z, ((-4, -10), (0, -10), (0, 10), (-4, 10)))
        for size, point in (((.05, .05, .4), (length / 4 - .025, -.025, 3.8)),
                            ((.4, .05, .05), (-.2, -.025, 4 + height / 4 - .025))):
            probe = box(*size).translate(point)
            self.assertAlmostEqual((solid ^ probe).volume(), probe.volume(), delta=1e-8)

    def test_gusset_slope_thickness_and_two_positive_root_overlaps(self):
        for length, height, thickness in ((18, 10, 2), (22, 10, 2), (18, 14, 2), (18, 10, 3)):
            base, wall = self.supports(length, height)
            reference = None
            for bo, wo in ((.2, .2), (1, 1), (2, 2), (.2, 2), (2, .2)):
                with self.subTest(length=length, height=height, thickness=thickness, bo=bo, wo=wo):
                    rib = gusset_rib(length, height, thickness, base_overlap=bo, wall_overlap=wo)
                    self.assert_rib(rib, length, height, thickness, bo, wo)
                    placed = rib.translate((0, 0, 4))
                    self.assertAlmostEqual((base ^ placed).volume(), (length + wo) * thickness * bo, delta=1e-7)
                    self.assertAlmostEqual((wall ^ placed).volume(), wo * thickness * height, delta=1e-7)
                    fused = base + wall + placed
                    self.assert_corner(fused, length, height, thickness)
                    if reference is not None:
                        self.assertAlmostEqual((fused - reference).volume() + (reference - fused).volume(),
                                               0, delta=1e-7)
                    reference = fused

    def test_gusset_rejects_invalid_and_collapsed_dimensions(self):
        valid = dict(length=18, height=10, thickness=2, base_overlap=1, wall_overlap=1)
        cases = [{name: value} for name in valid
                 for value in (0, -1, float("nan"), float("inf"), True, None, "4")]
        cases += [{"length": 10 ** 400}, {"thickness": 5e-324}, {"length": 1e20}, {"height": 1e20},
                  {"base_overlap": 1e20}, {"wall_overlap": 1e20},
                  {"height": 1e308, "base_overlap": 1e308}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                gusset_rib(**(valid | changes))

    def test_gusset_oracle_rejects_flat_wrong_slope_thickness_and_root_controls(self):
        valid = dict(length=18, height=10, thickness=2, base_overlap=1, wall_overlap=1)
        wrong = [box(19, 2, 11).translate((-1, -1, -1))]
        wrong += [gusset_rib(**(valid | change)) for change in
                  ({"length": 16}, {"height": 8}, {"thickness": 3}, {"base_overlap": .5}, {"wall_overlap": .5})]
        wrong += [gusset_rib(**valid).translate((0, .3, 0)),
                  gusset_rib(**(valid | {"height": 6})) + gusset_rib(**(valid | {"length": 6}))]
        for index, rib in enumerate(wrong):
            with self.subTest(control=index), self.assertRaises(AssertionError):
                self.assert_rib(rib, 18, 10, 2, 1, 1)

    def test_fused_gusset_survives_actual_stl_and_glb_sections(self):
        base, wall = self.supports(18, 10)
        solid = base + wall + gusset_rib(18, 10, 2, base_overlap=1, wall_overlap=1).translate((0, 0, 4))
        self.assert_corner(solid, 18, 10, 2)
        assembly = Assembly("Gusset rib trial", "+Z up; mm",
                            assumptions=["Positive two-plane attachment; strength/load acceptance unverified."])
        assembly.add_part(Part("ribbed_corner", solid, "Ribbed corner", "Concept", "#70c7d7"))
        assembly.add_instance(Instance("corner", "ribbed_corner"))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            scene = trimesh.load(output / "assembly.glb", force="scene")
            glb = scene.geometry["ribbed_corner"].copy()
            self.assertTrue(np.allclose(glb.bounds, np.array([[-4, -10, 0], [22, 10, 16]]) * .001,
                                        atol=2e-7, rtol=0))
            glb.apply_scale(1000)
            for label, mesh in (("STL", trimesh.load_mesh(output / "parts" / "ribbed_corner.stl")), ("GLB", glb)):
                with self.subTest(format=label):
                    self.assert_corner(mesh_solid(mesh), 18, 10, 2)


class FoundationTests(unittest.TestCase):
    def test_internal_thread_coarse_request_keeps_grooves_between_angular_samples(self):
        for major, pitch, clearance in ((20, .5, 0), (100, .25, 0), (9.525, 1.5875, .5)):
            with self.subTest(major=major, pitch=pitch, clearance=clearance):
                tool = internal_thread_tool(major, pitch, 1, radial_clearance=clearance,
                                            steps_per_turn=12)
                fine = internal_thread_tool(major, pitch, 1, radial_clearance=clearance,
                                            steps_per_turn=360)
                crest = (major - 1.08253 * pitch) / 2 + clearance
                depth = .541265 * pitch
                width = min(.001, pitch / 100)
                expected_volumes = []
                actual_volumes = []
                for angle in (0, 3.75, 7.5, 15, 22.5, 29.5):
                    probe = box(depth / 2, width, pitch).translate(
                        (crest + depth / 4, -width / 2, 0)).rotate((0, 0, angle))
                    actual_volumes.append((tool ^ probe).volume())
                    expected_volumes.append((fine ^ probe).volume())
                self.assertTrue(np.allclose(actual_volumes, expected_volumes, rtol=.08, atol=1e-10),
                                (actual_volumes, expected_volumes))
                bore = cylinder(crest - min(.02, depth / 10), 3).translate((0, 0, -1))
                ring = cylinder(major / 2 + clearance + 2, 1) - tool
                self.assertAlmostEqual((ring ^ bore).volume(), 0, delta=1e-6)
                assembly = Assembly("Adaptive thread", "+Z up; mm")
                assembly.add_part(Part("ring", ring, "Ring", "Concept", "#70c7d7"))
                assembly.add_instance(Instance("ring", "ring"))
                with tempfile.TemporaryDirectory() as directory:
                    check_exports(Context(assembly), assembly.export(directory))

    def test_nested_and_depth_staggered_tangent_cuts_remain_valid(self):
        large = cylinder(3, 10).translate((7, 7, -1))
        # A smaller same-depth circle inside the larger one is redundant, not invalid.
        small = cylinder(1, 10).translate((9, 7, -1))
        stock = box(14, 14, 8)
        shapes = (stock - large - small,
                  stock - cylinder(3, 4).translate((7, 7, 5))
                  - cylinder(1, 10).translate((9, 7, -1)))
        reference = stock - large
        self.assertAlmostEqual((shapes[0] - reference).volume() + (reference - shapes[0]).volume(),
                               0, delta=1e-6)
        for solid in shapes:
            with self.subTest(volume=solid.volume()), tempfile.TemporaryDirectory() as directory:
                assembly = Assembly("Tangent cut sections", "+Z up; mm")
                assembly.add_part(Part("block", solid, "Block", "Concept", "#70c7d7"))
                assembly.add_instance(Instance("block", "block"))
                check_exports(Context(assembly), assembly.export(directory))

    def test_internal_thread_clearance_variants_survive_default_export_reload(self):
        pitch, height, major = 25.4 / 16.0, 6.0, 9.525
        body = m.Manifold.cylinder(height, 12.0 / math.sqrt(3.0),
                                   circular_segments=6).rotate((0, 0, 30))
        previous_volume = None
        for clearance in (0.25, 0.35, 0.50, 0.55):
            with self.subTest(clearance=clearance), tempfile.TemporaryDirectory() as directory:
                tool = internal_thread_tool(major, pitch, height, radial_clearance=clearance)
                root = major / 2.0 + clearance
                chamfer = 0.3
                bottom = m.Manifold.cylinder(chamfer, root + chamfer, root, circular_segments=96)
                top = m.Manifold.cylinder(chamfer, root, root + chamfer, circular_segments=96)
                nut = body - tool - bottom - top.translate((0, 0, height - chamfer))
                self.assertEqual(nut.genus(), 1)
                self.assertEqual(len(nut.decompose()), 1)
                self.assertTrue(np.allclose(np.array(nut.bounding_box()).reshape(2, 3),
                                           [[-6, -12 / math.sqrt(3), 0],
                                            [6, 12 / math.sqrt(3), height]]))
                if previous_volume is not None:
                    self.assertLess(nut.volume(), previous_volume)
                previous_volume = nut.volume()
                assembly = Assembly("Thread fixture", "+Z thread axis; mm")
                assembly.add_part(Part("nut", nut, "Nut", "PLA", "#5a9e3a"))
                assembly.add_instance(Instance("nut", "nut"))
                output = assembly.export(directory)
                check_exports(Context(assembly), output)

    def test_internal_thread_pitch_and_through_bore(self):
        for pitch in (25.4 / 16.0, 25.4 / 18.0, 25.4 / 20.0):
            with self.subTest(pitch=pitch):
                tool = internal_thread_tool(9.525, pitch, 6, radial_clearance=0.25)
                nut = m.Manifold.cylinder(6, 7, circular_segments=96) - tool
                # Same angular section repeats at one pitch, not half a pitch.
                section = nut.slice(2.0)
                self.assertAlmostEqual((section - nut.slice(2.0 + pitch)).area(), 0, delta=1e-5)
                self.assertAlmostEqual((section.rotate(90) - nut.slice(2.0 + pitch / 4)).area(),
                                       0, delta=1e-5)
                self.assertGreater((section - nut.slice(2.0 + pitch / 2)).area(), 0.1)
                crest = (9.525 - 1.08253 * pitch) / 2 + 0.25
                probe = m.Manifold.cylinder(8, crest - 0.1, circular_segments=96).translate((0, 0, -1))
                self.assertAlmostEqual((nut ^ probe).volume(), 0, delta=1e-6)
                bolt = m.Manifold.cylinder(8, 9.25 / 2, circular_segments=96).translate((0, 0, -1))
                self.assertGreater((nut ^ bolt).volume(), 1)

    def test_internal_thread_rejects_invalid_inputs(self):
        cases = (
            {"major_diameter": 0}, {"pitch": -1}, {"height": float("inf")},
            {"major_diameter": 1, "pitch": 2}, {"radial_clearance": -0.1},
            {"radial_clearance": float("nan")}, {"radial_clearance": True},
            {"steps_per_turn": True}, {"steps_per_turn": 0}, {"steps_per_turn": 12.5},
        )
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                internal_thread_tool(**({"major_diameter": 9.525, "pitch": 1.5875,
                                         "height": 6} | changes))

    def test_example_has_reusable_local_geometry(self):
        assembly = build()
        local, placed = assembly.meshes()
        self.assertEqual(len(local), 2)
        self.assertEqual(len(placed), 6)
        self.assertTrue(np.allclose(placed["top"].bounds, [[0, 0, 36], [120, 80, 40]]))
        self.assertTrue(np.allclose(local["plate"].bounds, [[0, 0, 0], [120, 80, 4]]))
        expected = 120*80*4-4*np.pi*1.7**2*4
        self.assertAlmostEqual(local["plate"].volume, expected, delta=.2)
        self.assertAlmostEqual(assembly.interference_volume("base", "standoff_1"), 0)
        self.assertAlmostEqual(assembly.interference_volume("top", "standoff_1"), 0)

    def test_parameter_change_updates_every_surface(self):
        old, revised = build().meshes()[1], build(Dimensions(gap=50)).meshes()[1]
        self.assertTrue(np.allclose(revised["base"].bounds, old["base"].bounds))
        self.assertAlmostEqual(revised["top"].bounds[0, 2], 54)
        for index in range(1, 5):
            self.assertAlmostEqual(revised[f"standoff_{index}"].bounds[1, 2], 54)
            self.assertAlmostEqual(revised[f"standoff_{index}"].bounds[0, 2], 4)

    def test_units_and_euler_placement(self):
        part = Part("block", box(1, 2, 3), "Block", "Example", "#123456", units="in")
        assembly = Assembly("Units", "+X right, +Y back, +Z up")
        assembly.add_part(part)
        placement = Placement((1, 2, 3), (21, -37, 58), units="in")
        assembly.add_instance(Instance("world", "block", placement))
        local, placed = assembly.meshes()
        self.assertTrue(np.allclose(local["block"].extents, [25.4, 50.8, 76.2]))
        self.assertTrue(np.allclose(placement.translation, [25.4, 50.8, 76.2]))
        direct = part.solid.rotate(placement.rotation).translate(placement.translation)
        bounds = np.array(direct.bounding_box()).reshape(2, 3)
        self.assertTrue(np.allclose(placed["world"].bounds, bounds))
        self.assertEqual(part.units, "mm")
        assembly.add_instance(Instance("same", "block", placement))
        self.assertAlmostEqual(assembly.interference_volume("world", "same"),
                               part.solid.volume(), delta=.001)

    def test_rejects_bad_geometry_metadata_and_placements(self):
        for units in ("metres", "", None):
            with self.assertRaises(ValueError):
                Placement(units=units)
        with self.assertRaises(ValueError):
            Placement((float("nan"), 0, 0))
        with self.assertRaises(ValueError):
            Placement((1, 2))
        for ident, color in (("../escape", "#123456"), ("okay", "green")):
            with self.assertRaises(ValueError):
                Part(ident, box(1, 1, 1), "Part", "Material", color)
        with self.assertRaises(ValueError):
            Part("empty", box(1, 1, 1)-box(1, 1, 1), "Part", "Material", "#123456")
        with self.assertRaises(ValueError):
            box(-1, 2, 3)
        with self.assertRaises(ValueError):
            plate_with_holes(10, 10, 1, [(0, 5, 2)])
        with self.assertRaises(ValueError):
            build(Dimensions(gap=-1))
        with self.assertRaises(ValueError):
            build(Dimensions(inset=38))
        assembly = build()
        with self.assertRaises(ValueError):
            assembly.add_part(Part("PLATE", box(1, 1, 1), "x", "x", "#123456"))
        with self.assertRaises(ValueError):
            assembly.add_instance(Instance("BASE", "plate"))
        with self.assertRaises(ValueError):
            assembly.add_instance(Instance("unknown", "missing"))
        assembly.parameters["bad"] = float("nan")
        with self.assertRaises(ValueError):
            assembly.validate()

    def test_export_roundtrip_all_formats_and_metadata(self):
        assembly = build()
        local, placed = assembly.meshes()
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(Path(directory) / "build")
            data = json.loads((output / "manifest.json").read_text())
            self.assertEqual((data["geometry_units"], data["stl_units"], data["glb_units"]),
                             ("mm", "mm", "m"))
            self.assertEqual(len(data["parts"]), 2)
            self.assertEqual(len(data["instances"]), 6)
            for entry in data["parts"]+data["instances"]:
                mesh = trimesh.load_mesh(output / entry["stl"])
                self.assertTrue(mesh.is_watertight)
                self.assertTrue(mesh.is_volume)
                self.assertTrue(np.allclose(mesh.bounds, entry["bounds_mm"]))
            scene = trimesh.load(output / "assembly.glb", force="scene")
            self.assertEqual(set(scene.graph.nodes_geometry), set(placed))
            self.assertEqual(len(scene.geometry), 2)
            for key, expected in placed.items():
                transform, geom = scene.graph[key]
                actual = scene.geometry[geom].copy()
                actual.apply_transform(transform)
                self.assertTrue(np.allclose(actual.bounds, expected.bounds*.001, atol=1e-8))
                part = assembly.parts[next(i.part_id for i in assembly.instances if i.id == key)]
                self.assertTrue(np.all(actual.visual.vertex_colors[:, :3] ==
                                       trimesh.visual.color.hex_to_rgba(part.color)[:3]))
            html = (output / "viewer.html").read_text()
            payload = html.split('<script id="model" type="application/json">')[1].split("</script>")[0]
            viewer = json.loads(payload)
            self.assertTrue(viewer["explicitMetadata"])
            self.assertEqual(viewer["units"], "mm")
            self.assertEqual(viewer["coordinateSystem"], assembly.coordinate_system)
            self.assertEqual(viewer["assumptions"], assembly.assumptions)
            top = next(item for item in viewer["parts"] if item["name"] == "top")
            self.assertEqual(top["material"], assembly.parts["plate"].material)
            self.assertEqual(top["color"], assembly.parts["plate"].color)
            self.assertNotIn("<script src=", html)
            self.assertNotIn("fetch(", html)
            keep = output / "user-file.txt"
            keep.write_text("Keep")
            build(Dimensions(gap=45)).export(output)
            self.assertEqual(keep.read_text(), "Keep")
            self.assertAlmostEqual(trimesh.load_mesh(output / "assembled" / "top.stl").bounds[0, 2], 49)

    def test_stl_folder_import_and_untrusted_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with self.assertRaisesRegex(ValueError, "No STL"):
                load_components(folder)
            with self.assertRaises(ValueError):
                load_components(folder / "missing")
            mesh = trimesh.creation.box(extents=(2, 4, 6))
            mesh.export(folder / "one.STL", file_type="stl")
            mesh.export(folder / "two.stl", file_type="stl_ascii")
            paths = load_components(folder)
            self.assertEqual(len(paths), 2)
            path, count = write_viewer(folder, folder / "test.html", units="in")
            self.assertEqual(count, 2)
            self.assertIn('"units":"in"', path.read_text())
            evil = "</script><script>alert(1)</script>"
            path = write_mesh_viewer([(evil, mesh)], folder / "safe.html", title=evil)
            self.assertNotIn(evil, path.read_text())
            vertices = np.frombuffer(base64.b64decode(viewer_data(paths)["parts"][0]["vertices"]),
                                     dtype="<f4").reshape(-1, 6)
            self.assertTrue(np.isfinite(vertices).all())
            with self.assertRaises(ValueError):
                write_viewer(folder, folder / "bad.stl")
            with self.assertRaises(ValueError):
                write_viewer(folder, folder / "bad.html", units="invalid")
            with self.assertRaises(ValueError):
                viewer_data([])
            (folder / "broken.stl").write_text("not a mesh")
            with self.assertRaisesRegex(ValueError, "broken.stl"):
                load_components(folder)

    def test_cli_and_invalid_input(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, str(ROOT / "example.py"),
                                     "--gap", "42", "--output", directory],
                                    cwd=directory, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads((Path(directory) / "manifest.json").read_text())
            self.assertEqual(data["parameters"]["gap"], 42)
            bad = subprocess.run([sys.executable, str(ROOT / "example.py"), "--gap", "-2"],
                                 cwd=directory, text=True, capture_output=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("gap", bad.stderr)


if __name__ == "__main__":
    unittest.main()
