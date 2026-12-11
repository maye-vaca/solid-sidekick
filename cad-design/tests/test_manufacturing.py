from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
import trimesh

from test_revision import ROOT
import new_project
from cadkit.manufacturing import (
    CORE, check_package, checked_inputs, generate, verify, write_package,
)
from cadkit.revision import sha256


MODEL = '''from pathlib import Path
import json
from cadkit import Assembly, Instance, Part, Placement, VisualRegion
from cadkit.geometry import box, cylinder
from cadkit.revision import make_snapshot

def build():
    brief = json.loads(Path(__file__).with_name("design_brief.json").read_bytes())
    assembly = Assembly(brief["name"], brief["coordinate_system"], revision=make_snapshot(brief))
    shape = box(1, .5, .125) - cylinder(.06, .3).translate((.2, .15, -.1))
    assembly.add_part(Part("plate", shape, "Inch plate", "Unrated", "#58b9c9", units="in",
                           visual_regions=(VisualRegion("finish", "Surface", "#112233", (0,)),)))
    assembly.add_instance(Instance("first", "plate", Placement((0, 0, 2), (15, 20, 35), units="in")))
    assembly.add_instance(Instance("second", "plate", Placement((100, 25, 30))))
    return assembly
'''


def contents(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and p.name != ".cadkit-revision-owner.json"}


def rewrite_member(path, member, change):
    with zipfile.ZipFile(path) as package:
        entries = {name: package.read(name) for name in package.namelist()}
    entries[member] = change(entries[member])
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for name, data in entries.items():
            package.writestr(name, data)


class ManufacturingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.baseline = new_project.create_project(Path(cls.temporary.name) / "baseline")
        (cls.baseline / "model.py").write_text(MODEL, encoding="utf-8")
        (cls.baseline / "checks.py").write_text(
            'def check(context):\n'
            '    context.require(len(context.local) == 1 and len(context.placed) == 2, "Fixture inventory")\n'
            '    return {"fixture": "Synthetic manufacturing regression, not user acceptance"}\n',
            encoding="utf-8")
        brief_path = cls.baseline / "design_brief.json"
        brief = json.loads(brief_path.read_bytes())
        brief["revision"]["user_approval"] = {
            "revision_id": brief["revision"]["id"], "stage": brief["stage"],
            "source": "Synthetic test approval only, not a real user approval"}
        brief_path.write_text(json.dumps(brief), encoding="utf-8")
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        environment.pop("PYTHONPATH", None)
        environment.pop("CADKIT_BROWSER", None)
        result = subprocess.run([sys.executable, "-B", "-m", "cadkit.incremental", "qualify"],
                                cwd=cls.baseline, env=environment, capture_output=True,
                                text=True, timeout=120)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "project"
        shutil.copytree(self.baseline, self.project)
        self.geometry = self.project / "output"
        manifest = json.loads((self.geometry / "manifest.json").read_bytes())
        self.plan = {
            "schema_version": 1, "revision": manifest["revision"],
            "source_manifest_sha256": sha256(self.geometry / "manifest.json"), "units": "mm",
            "instances": [
                {"id": "second", "translation_mm": [50, 0, 0], "rotation_deg": [0, 0, 0],
                 "source": "Synthetic explicitly selected identity pose"},
                {"id": "first", "translation_mm": [5, 6, 12.7], "rotation_deg": [90, 0, 0],
                 "source": "Synthetic explicitly selected quarter turn; not assembly placement"},
            ]}
        self.plan_path = self.project / "print-plan.json"
        self.save_plan()
        self.output = self.project / "delivery"

    def save_plan(self):
        self.plan_path.write_text(json.dumps(self.plan), encoding="utf-8")

    def test_roundtrip_units_identity_print_poses_finishes_and_accepted_files(self):
        before = contents(self.project)
        output = generate(self.project, self.plan_path, self.output)
        result = verify(self.project, self.plan_path, output)
        self.assertEqual(result["status"], "verified_mesh_delivery")
        self.assertEqual(result["source_validation_status"], "geometry_passed_browser_not_run")
        self.assertEqual(result["checks"]["parts_checked"], 1)
        self.assertEqual(result["checks"]["instances_checked"], 2)
        self.assertEqual(before, {name: data for name, data in contents(self.project).items()
                                  if not name.startswith("delivery/")})
        with zipfile.ZipFile(output / "print.3mf") as package:
            model = ET.fromstring(package.read("3D/3dmodel.model"))
            contract = json.loads(package.read("Metadata/delivery.json"))
        self.assertEqual(model.attrib["unit"], "millimeter")
        ns = {"m": CORE}
        objects = model.findall("m:resources/m:object", ns)
        self.assertEqual(len(objects), 1)
        self.assertEqual(objects[0].attrib["partnumber"], "plate")
        self.assertEqual(contract["parts"][0]["source"]["visual_regions"][0]["id"], "finish")
        self.assertEqual([item["id"] for item in contract["instances"]], ["first", "second"])
        self.assertEqual([item["build_index"] for item in contract["instances"]], [0, 1])
        points = np.array([[float(v.attrib[k]) for k in ("x", "y", "z")]
                           for v in objects[0].findall("m:mesh/m:vertices/m:vertex", ns)])
        np.testing.assert_allclose([points.min(axis=0), points.max(axis=0)],
                                   [[0, 0, 0], [25.4, 12.7, 3.175]], atol=1e-12)
        items = model.findall("m:build/m:item", ns)
        self.assertEqual([item.attrib["objectid"] for item in items], ["1", "1"])
        self.assertEqual([item.attrib["partnumber"] for item in items], ["first", "second"])
        transform = np.array(list(map(float, items[0].attrib["transform"].split())))
        np.testing.assert_allclose(transform, [1, 0, 0, 0, 0, 1, 0, -1, 0, 5, 6, 12.7], atol=1e-12)
        # Independent row-vector interpretation of the delivered 3MF, not Placement.matrix().
        delivered = points @ transform.reshape(4, 3)[:3] + transform[-3:]
        np.testing.assert_allclose([delivered.min(axis=0), delivered.max(axis=0)],
                                   [[5, 2.825, 12.7], [30.4, 6, 25.4]], atol=1e-12)
        self.assertNotEqual(contract["instances"][0]["assembly_transform_mm"],
                            contract["instances"][0]["print_transform_mm"])
        self.assertIn("not fabrication approval", contract["limits"])
        self.assertIn("Synthetic test approval", contract["approval"]["source"])

    @unittest.skipUnless(importlib.util.find_spec("lxml") and importlib.util.find_spec("networkx"),
                         "Independent Trimesh 3MF reader needs optional lxml/networkx")
    def test_independent_3mf_reader_preserves_instances_and_print_coordinates(self):
        generate(self.project, self.plan_path, self.output)
        scene = trimesh.load(self.output / "print.3mf", force="scene")
        self.assertEqual(len(scene.geometry), 1)
        self.assertEqual(set(scene.graph.nodes_geometry), {"first", "second"})
        transform, geometry = scene.graph["first"]
        mesh = scene.geometry[geometry].copy()
        mesh.apply_transform(transform)
        np.testing.assert_allclose(mesh.bounds, [[5, 2.825, 12.7], [30.4, 6, 25.4]], atol=1e-12)
        self.assertIn(scene.geometry[geometry].units, ("mm", "millimeter"))

    def test_invalid_missing_stale_or_implicit_orientation_plans_fail_without_changes(self):
        mutations = (
            lambda p: p.update(units="in"),
            lambda p: p.update(source_manifest_sha256="0" * 64),
            lambda p: p["revision"].update(id="stale"),
            lambda p: p["instances"].pop(),
            lambda p: p["instances"].append(deepcopy(p["instances"][0])),
            lambda p: p["instances"][0].update(id="finish"),
            lambda p: p["instances"][0].pop("rotation_deg"),
            lambda p: p["instances"][0].update(rotation_deg=[True, 0, 0]),
            lambda p: p["instances"][0].update(translation_mm=[float("nan"), 0, 0]),
            lambda p: p["instances"][0].update(translation_mm=[10**400, 0, 0]),
            lambda p: p["instances"][0].update(source=""),
            lambda p: p["instances"][0].update(scale=2),
        )
        original = deepcopy(self.plan)
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                self.plan = deepcopy(original)
                mutate(self.plan)
                self.save_plan()
                before = contents(self.project)
                with self.assertRaises(ValueError):
                    generate(self.project, self.plan_path, self.output)
                self.assertEqual(before, contents(self.project))
                self.assertFalse(self.output.exists())

    def test_approval_is_required_and_ancestor_approval_is_not_current_approval(self):
        for approval in (None, {"revision_id": "ancestor", "stage": "concept",
                               "source": "Synthetic old approval"}):
            with self.subTest(approval=approval):
                path = self.project / "design_brief.json"
                brief = json.loads(path.read_bytes())
                brief["revision"]["user_approval"] = approval
                if approval is not None:
                    brief["revision"].update(parent_id="ancestor", ancestors=["ancestor"])
                path.write_text(json.dumps(brief), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "approval of the current"):
                    generate(self.project, self.plan_path, self.output)
                self.assertFalse(self.output.exists())

    def test_stale_geometry_validation_and_source_are_rejected(self):
        paths = (self.geometry / "parts" / "plate.stl", self.geometry / "validation.json",
                 self.project / "checks.py", self.project / "cadkit" / "assembly.py")
        for path in paths:
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                before = contents(self.project)
                with self.assertRaises(ValueError):
                    generate(self.project, self.plan_path, self.output)
                self.assertEqual(before, contents(self.project))
                path.write_bytes(original)
                self.assertFalse(self.output.exists())

    def test_new_destination_and_source_export_separation_are_enforced(self):
        with self.assertRaisesRegex(ValueError, "outside source exports"):
            generate(self.project, self.plan_path, self.geometry / "delivery")
        generate(self.project, self.plan_path, self.output)
        before = contents(self.project)
        with self.assertRaisesRegex(ValueError, "new manufacturing destination"):
            generate(self.project, self.plan_path, self.output)
        self.assertEqual(before, contents(self.project))

    def test_precision_destroying_print_pose_fails_before_publication(self):
        self.plan["instances"][0]["translation_mm"][0] = 1e20
        self.save_plan()
        before = contents(self.project)
        with self.assertRaisesRegex(ValueError, "3MF.*geometry"):
            generate(self.project, self.plan_path, self.output)
        self.assertEqual(before, contents(self.project))
        self.assertFalse(self.output.exists())

    def test_disconnected_physical_pieces_fail_but_enclosed_cavities_are_retained(self):
        from cadkit.assembly import solid_mesh
        from cadkit.geometry import box
        disconnected = solid_mesh(box(3, 3, 3) + box(1, 1, 1).translate((5, 0, 0)))
        with patch("cadkit.manufacturing.trimesh.load_mesh", return_value=disconnected):
            with self.assertRaisesRegex(ValueError, "one connected solid"):
                generate(self.project, self.plan_path, self.output)
        self.assertFalse(self.output.exists())
        cavity = solid_mesh(box(10, 10, 10) - box(8, 8, 8).translate((1, 1, 1)))
        with patch("cadkit.manufacturing.trimesh.load_mesh", return_value=cavity):
            contract, meshes = checked_inputs(self.project, self.geometry, self.plan_path.read_bytes())
        path = self.root / "cavity.3mf"
        write_package(path, contract, meshes)
        check_package(path, contract, meshes)
        with zipfile.ZipFile(path) as package:
            model = ET.fromstring(package.read("3D/3dmodel.model"))
        ns = {"m": CORE}
        geometry = model.find("m:resources/m:object/m:mesh", ns)
        vertices = [[float(v.attrib[k]) for k in ("x", "y", "z")]
                    for v in geometry.find("m:vertices", ns)]
        faces = [[int(t.attrib[k]) for k in ("v1", "v2", "v3")]
                 for t in geometry.find("m:triangles", ns)]
        self.assertAlmostEqual(trimesh.Trimesh(vertices=vertices, faces=faces, process=False).volume, 488)

    def test_actual_package_units_transforms_meshes_identity_and_opc_are_checked(self):
        contract, meshes = checked_inputs(self.project, self.geometry, self.plan_path.read_bytes())
        path = self.root / "probe.3mf"
        write_package(path, contract, meshes)
        original = path.read_bytes()

        def change_model(change):
            def mutate(raw):
                model = ET.fromstring(raw)
                change(model)
                return ET.tostring(model)
            return mutate

        ns = {"m": CORE}
        mutations = (
            ("3D/3dmodel.model", change_model(lambda m: m.set("unit", "inch"))),
            ("3D/3dmodel.model", change_model(lambda m: m.find("m:build", ns).remove(
                m.find("m:build/m:item", ns)))),
            ("3D/3dmodel.model", change_model(lambda m: m.find("m:build/m:item", ns).set(
                "transform", "1 0 0 0 1 0 0 0 1 0 0 0"))),
            ("3D/3dmodel.model", change_model(lambda m: m.find("m:build/m:item", ns).set(
                "objectid", "999"))),
            ("3D/3dmodel.model", change_model(lambda m: m.find("m:build/m:item", ns).set(
                "partnumber", "finish"))),
            ("3D/3dmodel.model", change_model(lambda m: m.find("m:resources/m:object", ns).set(
                "partnumber", "finish"))),
            ("3D/3dmodel.model", change_model(lambda m: m.find(
                "m:resources/m:object/m:mesh/m:vertices/m:vertex", ns).set("x", "nan"))),
            ("3D/3dmodel.model", change_model(lambda m: m.find(
                "m:resources/m:object/m:mesh/m:triangles/m:triangle", ns).set("v1", "-1"))),
            ("Metadata/delivery.json", lambda _: b"{}"),
            ("_rels/.rels", lambda raw: raw.replace(b"/3D/3dmodel.model", b"https://example.invalid/model")),
            ("[Content_Types].xml", lambda raw: raw.replace(b"3dmodel+xml", b"unknown+xml")),
        )
        for member, mutate in mutations:
            with self.subTest(member=member, mutation=mutate):
                path.write_bytes(original)
                rewrite_member(path, member, mutate)
                with self.assertRaises(ValueError):
                    check_package(path, contract, meshes)
        path.write_bytes(original)
        # Move the bore without changing outer bounds or volume.
        from cadkit.assembly import solid_mesh
        from cadkit.geometry import box, cylinder
        altered = solid_mesh((box(1, .5, .125) -
                              cylinder(.06, .3).translate((.7, .15, -.1))).scale((25.4,) * 3))
        path.unlink()
        write_package(path, contract, {"plate": altered})
        with self.assertRaisesRegex(ValueError, "3MF.*geometry"):
            check_package(path, contract, meshes)

    def test_delivery_tampering_is_rejected_even_with_rehashed_receipt(self):
        generate(self.project, self.plan_path, self.output)
        path = self.output / "print.3mf"
        rewrite_member(path, "3D/3dmodel.model",
                       lambda raw: raw.replace(b'unit="millimeter"', b'unit="inch"'))
        state = self.output / "delivery-state.json"
        report = json.loads(state.read_bytes())
        report["files_sha256"]["print.3mf"] = sha256(path)
        state.write_text(json.dumps(report), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "model units"):
            verify(self.project, self.plan_path, self.output)

    def test_staged_failure_and_midflight_drift_leave_accepted_exports_intact(self):
        before = contents(self.geometry)
        with patch("cadkit.manufacturing.check_package", side_effect=ValueError("Serialized failure")):
            with self.assertRaisesRegex(ValueError, "Serialized failure"):
                generate(self.project, self.plan_path, self.output)
        self.assertFalse(self.output.exists())
        self.assertEqual(before, contents(self.geometry))
        original = write_package

        def drift(path, contract, meshes):
            original(path, contract, meshes)
            self.plan["instances"][0]["translation_mm"][0] += 1
            self.save_plan()

        with patch("cadkit.manufacturing.write_package", side_effect=drift):
            with self.assertRaisesRegex(ValueError, "source changed during publication"):
                generate(self.project, self.plan_path, self.output)
        self.assertFalse(self.output.exists())
        self.assertEqual(before, contents(self.geometry))
        self.assertFalse(list(self.project.glob(".cad-manufacturing-*")))

    def test_cli_packages_verifies_and_reports_errors_without_a_browser(self):
        environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        environment.pop("PYTHONPATH", None)
        command = [sys.executable, "-B", "-m", "cadkit.manufacturing", "--plan", str(self.plan_path)]
        for option in ("--output", "--verify"):
            result = subprocess.run([*command, option, str(self.output)], cwd=self.project,
                                    env=environment, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(json.loads(result.stdout)["status"],
                          ("published_mesh_delivery", "verified_mesh_delivery"))
        self.plan["units"] = "in"
        self.save_plan()
        result = subprocess.run([*command, "--verify", str(self.output)], cwd=self.project,
                                env=environment, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("units must be mm", result.stderr)


if __name__ == "__main__":
    unittest.main()
