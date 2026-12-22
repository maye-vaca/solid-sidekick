"""Opt-in plate input, independent wrong controls and existing tracked pipeline."""

from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("plate_recipe", ROOT / "scripts" / "drilled_plate.py")
recipe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recipe)


def requirement():
    return {"name": "Explicit asymmetric test plate", "source": "Synthetic regression, not user input",
            "status": "confirmed", "unit": "mm", "width": 80, "depth": 50, "thickness": 8,
            "hole_type": "through",
            "holes": [{"x": 9, "y": 11, "diameter": 5}, {"x": 65, "y": 36, "diameter": 6}]}


class PlateRecipeTests(unittest.TestCase):
    def generate(self, root, value=None, name="project"):
        source = root / (name + ".json")
        source.write_text(json.dumps(requirement() if value is None else value), encoding="utf-8")
        destination = root / name
        result = recipe.generate(source, destination)
        self.assertEqual(result["status"], "source_generated_not_built")
        self.assertFalse(result["geometry_executed"])
        self.assertFalse((destination / "output").exists())
        return destination

    def command(self, project, *arguments):
        result = subprocess.run([sys.executable, "-B", *arguments], cwd=project,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_strict_input_and_missing_assets_fail_before_destination_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cases = []
            for key, value in (("unit", "cm"), ("hole_type", "blind"), ("width", True),
                               ("thickness", 0), ("depth", float("nan")), ("extra", 1),
                               ("status", "approved"), ("holes", []), ("source", " ")):
                data = requirement()
                data[key] = value
                cases.append(data)
            for hole in ({"x": 1, "y": 10, "diameter": 5},
                         {"x": 9, "y": 11, "diameter": "5"}):
                data = requirement()
                data["holes"][0] = hole
                cases.append(data)
            for distance in (0, 5):
                data = requirement()
                data["holes"] = [{"x": 10, "y": 10, "diameter": 5},
                                 {"x": 10 + distance, "y": 10, "diameter": 5}]
                cases.append(data)
            for index, value in enumerate(cases):
                source = root / "bad.json"
                source.write_text(json.dumps(value), encoding="utf-8")
                with self.subTest(value=value), self.assertRaises((ValueError, TypeError)):
                    recipe.generate(source, root / f"bad-{index}")
                self.assertFalse((root / f"bad-{index}").exists())
            source.write_text('{"name":"first","name":"second"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                recipe.generate(source, root / "duplicate")
            self.assertFalse((root / "duplicate").exists())
            source.write_text(json.dumps(requirement()), encoding="utf-8")
            with patch.object(recipe, "ASSETS", root), self.assertRaisesRegex(FileNotFoundError, "resource"):
                recipe.generate(source, root / "missing")
            self.assertFalse((root / "missing").exists())

    def test_source_only_stdlib_generation_deterministic_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input.json"
            source.write_text(json.dumps(requirement()), encoding="utf-8")
            destination = root / "first"
            result = subprocess.run([sys.executable, "-I", "-S", "-B",
                str(ROOT / "scripts" / "drilled_plate.py"), "--input", str(source),
                "--destination", str(destination)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(json.loads(result.stdout)["geometry_executed"])
            second = self.generate(root, name="second")
            for path in destination.rglob("*"):
                if path.is_file():
                    self.assertEqual(path.read_bytes(), (second / path.relative_to(destination)).read_bytes())
            before = {p.relative_to(destination).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in destination.rglob("*") if p.is_file()}
            with self.assertRaisesRegex(ValueError, "exists"):
                recipe.generate(source, destination)
            self.assertEqual(before, {p.relative_to(destination).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                                      for p in destination.rglob("*") if p.is_file()})
            self.assertFalse((destination / ".cadkit-local").exists())
            self.assertIsNone(json.loads((destination / "design_brief.json").read_bytes())["revision"]["user_approval"])
            readme = (destination / "README.md").read_text(encoding="utf-8")
            for token in ("successful qualify + current freshness verify",
                          "source/brief/exports", "stale hashes", "bounded exact contracts",
                          "inventory once only if needed", "launch success is not rendering",
                          "Denied/browser not_run", "only the user chooses Apply"):
                self.assertIn(token, readme)

    def test_dimensions_units_and_authoritative_brief_drive_geometry(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = requirement()
            inch = deepcopy(data)
            inch["unit"] = "in"
            for key in ("width", "depth", "thickness"):
                inch[key] /= 25.4
            for hole in inch["holes"]:
                for key in hole:
                    hole[key] /= 25.4
            project = self.generate(root, inch)
            self.command(project, "-c", """
import json,numpy as np
from model import build,DEFAULT_BRIEF
from checks import check
from cadkit.validation import Context
a=build(); check(Context(a))
assert np.allclose(a.meshes()[1]['plate'].bounds,[[0,0,0],[80,50,8]])
b=json.loads(DEFAULT_BRIEF.read_bytes())
b['dimensions']['width']['value']=90/25.4
DEFAULT_BRIEF.write_text(json.dumps(b))
assert np.allclose(build().meshes()[1]['plate'].bounds,[[0,0,0],[90,50,8]])
b['dimensions']['hole_1_diameter']['value']=100
DEFAULT_BRIEF.write_text(json.dumps(b))
try: build()
except ValueError: pass
else: raise AssertionError('Invalid authoritative brief accepted')
""")

    def test_independent_wrong_controls_reject_blind_moved_extra_and_lost_material(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.generate(Path(directory))
            self.command(project, "-c", """
import manifold3d as m
from model import build
from checks import check
from cadkit import Part
from cadkit.validation import Context
check(Context(build()))
base=m.Manifold.cube((80,50,8))
def bore(x,y,r,h=10,z=-1):
    return m.Manifold.cylinder(h,r,circular_segments=96).translate((x,y,z))
valid=base-bore(9,11,2.5)-bore(65,36,3)
wrong=[base-bore(9,11,2.5,4,4)-bore(65,36,3),
       base-bore(10,11,2.5)-bore(65,36,3),
       valid-bore(40,25,2),
       valid-m.Manifold.cube((2,2,8)),
       base-bore(9,11,2)-bore(65,36,3)]
for solid in wrong:
    assembly=build()
    assembly.parts['plate']=Part('plate',solid,'Wrong control','Unspecified','#a9c5db')
    try: check(Context(assembly))
    except ValueError: pass
    else: raise AssertionError('Independent wrong control accepted')
""")

    def test_existing_export_revision_state_pipeline_and_exported_geometry(self):
        with tempfile.TemporaryDirectory() as directory:
            project = self.generate(Path(directory))
            self.command(project, "-m", "unittest", "test_model", "-q")
            self.command(project, "-m", "cadkit.incremental", "qualify")
            verified = json.loads(self.command(project, "-m", "cadkit.incremental", "verify"))
            self.assertIn("revision", verified)
            self.assertEqual(verified["status"], "verified")
            self.assertEqual(verified["validation_status"], "geometry_passed_browser_not_run")
            self.assertEqual(verified["panel_action"], "verification only; no panel update performed")
            self.assertTrue(Path(verified["validation_report"]).is_file())
            # The decision card changes no verifier: real source/brief/manifest drift still fails.
            for relative in ("checks.py", "design_brief.json", "output/manifest.json"):
                path = project / relative
                original = path.read_bytes()
                try:
                    if relative == "checks.py":
                        path.write_bytes(original + b"\n# stale-source negative control\n")
                    else:
                        value = json.loads(original)
                        if relative == "design_brief.json":
                            value["dimensions"]["width"]["value"] += 1
                        else:
                            value["files_sha256"]["parts/plate.stl"] = "0" * 64
                        path.write_text(json.dumps(value), encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, "-B", "-m", "cadkit.incremental", "verify", "--include-packet"],
                        cwd=project, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                        capture_output=True, text=True, timeout=120)
                    self.assertNotEqual(result.returncode, 0, relative)
                    self.assertNotIn('"status": "verified"', result.stdout)
                finally:
                    path.write_bytes(original)
                restored = json.loads(self.command(project, "-m", "cadkit.incremental", "verify"))
                self.assertEqual(restored["status"], "verified")
            self.command(project, "-c", """
import sys
sys.modules.update({"scipy": None, "networkx": None})
import json,trimesh,numpy as np,manifold3d as m
from cadkit.validation import mesh_solid,boolean_volume
for filename in ('output/parts/plate.stl','output/assembled/plate.stl'):
    mesh=trimesh.load_mesh(filename)
    actual=mesh_solid(mesh)
    assert mesh.is_watertight and len(actual.decompose())==1
    assert np.allclose(mesh.bounds,[[0,0,0],[80,50,8]],atol=.0002)
    nominal=m.Manifold.cube((80,50,8))
    for x,y,r in ((9,11,2.5),(65,36,3)):
        nominal-=m.Manifold.cylinder(10,r,circular_segments=96).translate((x,y,-1))
    assert boolean_volume((actual-nominal)+(nominal-actual),'reload nominal')<.002
scene=trimesh.load('output/assembly.glb',force='scene')
assert len(scene.geometry)==1
""")
            brief = json.loads((project / "design_brief.json").read_bytes())
            update = {"width": {"value": 82, "unit": "mm", "status": "confirmed", "source": "Synthetic correction"}}
            (project / "update.json").write_text(json.dumps(update), encoding="utf-8")
            self.command(project, "-m", "cadkit.incremental", "revise", "--revision", "width-02",
                         "--delta", "Sourced width correction", "--updates", "update.json")
            self.command(project, "-m", "cadkit.incremental", "verify")
            self.assertIsNone(brief["revision"]["user_approval"])
            status = self.command(project, "-m", "cadkit", "status", "--compact")
            self.assertLessEqual(len(status), 4000)


if __name__ == "__main__":
    unittest.main()
