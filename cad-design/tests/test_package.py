import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import new_project


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PackageTests(unittest.TestCase):
    def test_starter_checks_reject_volume_compensated_bore_restriction(self):
        import importlib.util
        import math
        sys.path.insert(0, str(ROOT / "scripts" / "foundation"))
        from cadkit import Part
        from cadkit.geometry import cylinder
        from cadkit.validation import Context

        with tempfile.TemporaryDirectory() as directory:
            project = new_project.create_project(Path(directory) / "project")
            def load(name):
                spec = importlib.util.spec_from_file_location("fixture_" + name, project / (name + ".py"))
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                return module
            assembly = load("model").build()
            checks = load("checks")
            checks.check(Context(assembly))
            original = assembly.parts["standoff"]
            widened = math.sqrt(2 * 1.7**2 - 1)
            restricted = (cylinder(5, 32) - cylinder(1, 16) -
                          cylinder(widened, 16).translate((0, 0, 16)))
            self.assertAlmostEqual(original.solid.volume(), restricted.volume())
            assembly.parts["standoff"] = Part("standoff", restricted, original.name,
                                              original.material, original.color)
            with self.assertRaisesRegex(ValueError, "blocked through-hole"):
                checks.check(Context(assembly))

    def run_cli(self, arguments, cwd):
        return subprocess.run(
            [sys.executable, *map(str, arguments)], cwd=cwd,
            text=True, capture_output=True, timeout=120,
        )

    def test_skill_metadata_links_and_portable_paths(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        frontmatter = text.split("---", 2)[1]
        self.assertRegex(frontmatter, r"(?m)^name: cad-design$")
        self.assertRegex(frontmatter, r"(?m)^description: .{40,}$")
        self.assertEqual(ROOT.name, "cad-design")
        self.assertLess(len(text.splitlines()), 180)
        for path in ROOT.rglob("*.md"):
            content = path.read_text(encoding="utf-8")
            for link in re.findall(r"\[[^]]+\]\(([^)]+)\)", content):
                if "://" not in link and not link.startswith("#"):
                    self.assertTrue((path.parent / link.split("#")[0]).is_file(), (path, link))
        for path in ROOT.rglob("*"):
            if path.suffix in (".py", ".md", ".json", ".txt") and "__pycache__" not in path.parts:
                content = path.read_text(encoding="utf-8")
                self.assertNotRegex(content, r"[A-Za-z]:[\\/]Users[\\/][^\\/\s]")
                self.assertNotIn(str(ROOT.parent), content, str(path))

    def test_unchanged_toolkit_files_match_foundation_when_available(self):
        original = ROOT.parent / "cad_foundation"
        if not original.is_dir():
            self.skipTest("Original milestone-1 source not present in portable package")
        bundled = ROOT / "scripts" / "foundation"
        for relative in (
            Path("requirements.txt"), Path("README.md"), Path("example.py"),
        ):
            self.assertEqual(digest(original / relative), digest(bundled / relative), str(relative))

    def test_lightweight_viewer_preserves_original_model_data(self):
        original = ROOT.parent / "cad_foundation"
        if not original.is_dir():
            self.skipTest("Original milestone-1 source not present in portable package")
        sys.path.insert(0, str(ROOT / "scripts" / "foundation"))
        from example import build
        from cadkit.viewer import write_mesh_viewer

        legacy = runpy.run_path(str(original / "cadkit" / "viewer.py"))
        assembly = build()
        components = list(assembly.meshes()[1].items())
        metadata = {}
        for instance in assembly.instances:
            part = assembly.parts[instance.part_id]
            metadata[instance.id] = {"color": part.color, "material": part.material,
                                     "notes": f"{part.name}. {part.notes}".strip()}
        with tempfile.TemporaryDirectory() as directory:
            before, after = Path(directory) / "before.html", Path(directory) / "after.html"
            options = {"title": assembly.name, "units": "mm", "metadata": metadata,
                       "coordinate_system": assembly.coordinate_system, "assumptions": assembly.assumptions}
            legacy["write_mesh_viewer"](components, before, **options)
            write_mesh_viewer(components, after, **options)
            def model(path):
                payload = re.search(r'<script id="model" type="application/json">(.*?)</script>',
                                    path.read_text(encoding="utf-8"), re.S)[1]
                return json.loads(payload)
            self.assertEqual(model(before), model(after))

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for viewer interaction checks")
    def test_long_assumptions_are_collapsed_accessible_and_do_not_hide_geometry(self):
        from playwright.sync_api import sync_playwright
        import trimesh
        sys.path.insert(0, str(ROOT / "scripts" / "foundation"))
        from cadkit.viewer import write_mesh_viewer

        notes = ["Long provenance and limitations " * 30,
                 "</p><script>throw Error('notes are text')</script>", "X" * 400]
        name = "part_" + "X" * 160
        metadata = {name: {"color": "#58b9c9", "material": "Illustrative material " * 15,
                           "notes": "Long component provenance " * 60}}
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            path = write_mesh_viewer([(name, trimesh.creation.box())],
                                     Path(directory) / "viewer.html", assumptions=notes,
                                     title="Long model title " * 8, metadata=metadata)
            empty = write_mesh_viewer([("part", trimesh.creation.box())],
                                      Path(directory) / "empty.html")
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                for width in (1280, 375):
                    with self.subTest(width=width):
                        page = browser.new_page(viewport={"width": width, "height": 800})
                        errors = []
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.goto(path.as_uri())
                        page.wait_for_function("document.getElementById('status').textContent.startsWith('1 / 1')")
                        self.assertTrue(page.locator("#component-panel").is_hidden())
                        page.get_by_role("button", name="Components", exact=True).click()
                        self.assertFalse(page.locator("#assumptions-section").evaluate("e=>e.open"))
                        self.assertTrue(page.locator("#assumptions").is_hidden())
                        self.assertLess(page.locator("canvas").bounding_box()["y"], 500)
                        for expanded in (False, True):
                            page.locator("#navigation-controls").evaluate("(e,open)=>e.open=open", expanded)
                            layout = page.evaluate("""()=>{
                                const box=s=>document.querySelector(s).getBoundingClientRect();
                                const model=box(".viewport"),tray=box(".toolbar"),parts=box("aside");
                                return {height:model.height,below:tray.top>=model.bottom,
                                    separate:parts.left>=model.right||parts.top>=tray.bottom,
                                    fits:document.documentElement.scrollWidth<=innerWidth};
                            }""")
                            self.assertGreaterEqual(layout["height"], 300)
                            self.assertTrue(layout["below"], layout)
                            self.assertTrue(layout["separate"], layout)
                            self.assertTrue(layout["fits"], layout)
                        page.locator("#navigation-controls").evaluate("e=>e.open=false")
                        page.locator("#components button").click()
                        self.assertIn(metadata[name]["notes"], page.locator("#selected").text_content())
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                        self.assertTrue(page.locator("aside").evaluate(
                            "e=>e.scrollHeight<=e.clientHeight||getComputedStyle(e).overflowY==='auto'"))
                        summary = page.locator("#assumptions-section > summary")
                        summary.focus()
                        page.keyboard.press("Enter")
                        self.assertTrue(page.locator("#assumptions").is_visible())
                        self.assertEqual(page.locator("#assumptions").text_content(), " | ".join(notes))
                        self.assertIn("Collapse", summary.inner_text())
                        self.assertTrue(page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth"))
                        page.keyboard.press("Space")
                        self.assertFalse(page.locator("#assumptions-section").evaluate("e=>e.open"))
                        self.assertLess(page.locator("canvas").bounding_box()["y"], 500)
                        page.goto(empty.as_uri())
                        page.wait_for_function("document.getElementById('status').textContent.startsWith('1 / 1')")
                        self.assertTrue(page.locator("#assumptions-section").is_hidden())
                        self.assertIn("physical fit", page.locator("header").inner_text())
                        self.assertFalse(errors, errors)
                        page.close()
            finally:
                browser.close()

    def test_existing_destinations_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("empty", "occupied"):
                destination = root / name
                destination.mkdir()
                if name == "occupied":
                    (destination / "model.py").write_text("user work", encoding="utf-8")
                before = {p.relative_to(destination): digest(p)
                          for p in destination.rglob("*") if p.is_file()}
                result = self.run_cli([ROOT / "scripts" / "new_project.py", destination], root)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("already exists", result.stderr)
                after = {p.relative_to(destination): digest(p)
                         for p in destination.rglob("*") if p.is_file()}
                self.assertEqual(before, after)
            file_target = root / "existing-file"
            file_target.write_text("keep", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "already exists"):
                new_project.create_project(file_target)
            self.assertEqual(file_target.read_text(encoding="utf-8"), "keep")

    def test_missing_resources_fail_before_project_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "new project"
            with patch.object(new_project, "SKILL_ROOT", root):
                with self.assertRaisesRegex(FileNotFoundError, "incomplete"):
                    new_project.create_project(target)
            self.assertFalse(target.exists())

    def test_review_server_serves_page_without_directory_listing(self):
        sys.path.insert(0, str(ROOT / "scripts" / "foundation"))
        from cadkit.review_server import serve

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "review.html").write_text("<html>review</html>", encoding="utf-8")
            server, url = serve(output, port=0, open_browser=False)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urllib.request.urlopen(url, timeout=5) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.read(), b"<html>review</html>")
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                with self.assertRaises(urllib.error.HTTPError) as raised:
                    urllib.request.urlopen(url.rsplit("/", 1)[0] + "/", timeout=5)
                self.assertEqual(raised.exception.code, 404)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(5)

    def test_new_project_builds_and_checks_from_another_cwd(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "nested path" / "new project"
            result = self.run_cli([ROOT / "scripts" / "new_project.py", project], root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("No packages installed", result.stdout)
            self.assertFalse((project / "output").exists())
            expected = {
                "README.md", "requirements.txt", "dependency-baselines.json", "model.py",
                "constraints-cpython-3.12.10-windows-arm64.txt",
                "design_brief.json", "test_model.py",
                "cadkit/__init__.py", "cadkit/assembly.py", "cadkit/geometry.py", "cadkit/viewer.py",
                "cadkit/validation.py", "cadkit/preview.py", "checks.py", "validate.py",
                "cadkit/scene.py", "cadkit/embedded.py",
                "cadkit/revision.py", "cadkit/timing.py", "cadkit/review.py",
                "cadkit/regions.py", "cadkit/incremental.py",
                "cadkit/drawing.py", "cadkit/checkpoint.py", "drawing-settings.json",
                "cadkit/construction.py", "cadkit/manufacturing.py", "cadkit/review_server.py", "serve_review.py",
                "cadkit/__main__.py", "cadkit/status.py", "cadkit/doctor.py", "cadkit/errors.py",
                "cadkit/fit.py", ".gitignore",
            }
            self.assertEqual(
                {p.relative_to(project).as_posix() for p in project.rglob("*") if p.is_file()},
                expected,
            )
            self.assertEqual(list(root.glob(".cad-starter-*")), [])
            self.assertEqual(list(project.parent.glob(".cad-starter-*")), [])
            result = self.run_cli([
                "-B", "-c",
                "from cadkit.geometry import (annular_groove_tool, blind_bore_tool, bolt_circle_positions, drill_point_bore_tool, box, counterbore_tool, countersink_tool, slot_tool, "
                "hex_nut_pocket_tool, mounting_boss, enclosure_lip, enclosure_shell, gusset_rib, rounded_rect_pocket_tool, "
                "plate_with_holes, rectangular_grid_positions); "
                "solid = box(20, 20, 8) - counterbore_tool("
                "4.4, 8.4, stock_thickness=8, counterbore_depth=3).translate((10, 10, 0)); "
                "assert len(solid.decompose()) == 1; "
                "assert solid.slice(4).area() > solid.slice(6).area(); "
                "sunk = box(20, 20, 8) - countersink_tool("
                "4.4, 8.4, stock_thickness=8, included_angle_deg=90).translate((10, 10, 0)); "
                "assert len(sunk.decompose()) == 1; "
                "assert sunk.slice(5).area() > sunk.slice(7).area() > sunk.slice(7.5).area(); "
                "slotted = box(30, 20, 6) - slot_tool("
                "16, 5.4, stock_thickness=6).translate((15, 10, 0)); "
                "assert len(slotted.decompose()) == 1; "
                "assert slotted.slice(3).area() < 30 * 20 - 16 * 5.4 / 2; "
                "pocketed = box(24, 22, 8) - hex_nut_pocket_tool("
                "8.2, stock_thickness=8, pocket_depth=3.4).translate((12, 11, 0)); "
                "assert len(pocketed.decompose()) == 1; "
                "assert pocketed.slice(4).area() > pocketed.slice(6).area(); "
                "boss = mounting_boss(10, 4.6, height=8, base_overlap=1).translate((12, 11, 4)); "
                "base = box(24, 22, 4); "
                "assert len((base + boss).decompose()) == 1; "
                "assert (base ^ boss).volume() > 0; "
                "lip = enclosure_lip(20, 18, wall_thickness=2, height=3, base_overlap=1).translate((2, 2, 4)); "
                "assert len((base + lip).decompose()) == 1; "
                "assert (base ^ lip).volume() > 0; "
                "assert (base + lip).slice(5).area() == 20 * 18 - 16 * 14; "
                "rib = gusset_rib(18, 10, 2, base_overlap=1, wall_overlap=1).translate((0, 0, 4)); "
                "support = box(26, 20, 4).translate((-4, -10, 0)); "
                "wall = box(4, 20, 12).translate((-4, -10, 4)); "
                "assert (support ^ rib).volume() > 0 and (wall ^ rib).volume() > 0; "
                "assert len((support + wall + rib).decompose()) == 1; "
                "shell = enclosure_shell(36, 28, height=12, wall_thickness=2, floor_thickness=2); "
                "assert len(shell.decompose()) == 1; "
                "assert shell.slice(1).area() == 36 * 28; "
                "assert shell.slice(3).area() == 36 * 28 - 32 * 24; "
                "blind = box(32, 24, 8) - blind_bore_tool(8, stock_thickness=8, bore_depth=3).translate((16, 12, 0)); "
                "assert len(blind.decompose()) == 1; "
                "assert blind.slice(4).area() == 32 * 24; "
                "assert blind.slice(6).area() < blind.slice(4).area(); "
                "point = box(32, 24, 10) - drill_point_bore_tool(8, stock_thickness=10, "
                "cylindrical_depth=4, included_angle_deg=118).translate((16, 12, 0)); "
                "assert len(point.decompose()) == 1; "
                "assert point.slice(3).area() == 32 * 24; "
                "assert point.slice(4).area() > point.slice(5).area() > point.slice(7).area(); "
                "pocket = box(40, 32, 8).translate((-20, -16, 0)) - rounded_rect_pocket_tool("
                "18, 10, corner_radius=2, stock_thickness=8, pocket_depth=4); "
                "assert len(pocket.decompose()) == 1; "
                "assert pocket.slice(3).area() == 40 * 32; "
                "assert pocket.slice(6).area() < pocket.slice(3).area(); "
                "positions = bolt_circle_positions(24, 6, start_angle_deg=30); "
                "pattern = plate_with_holes(40, 40, 8, [(x + 20, y + 20, 3.4) for x, y in positions]); "
                "assert len(pattern.slice(6).to_polygons()) == 7; "
                "grid = rectangular_grid_positions(2, 3, pitch_x=14, pitch_y=10); "
                "panel = plate_with_holes(48, 40, 8, [(x + 24, y + 20, 3.4) for x, y in grid]); "
                "assert len(panel.slice(4).to_polygons()) == 7; "
                "grooved = box(32, 28, 8) - annular_groove_tool(8, 14, stock_thickness=8, "
                "groove_depth=3).translate((16, 14, 0)); "
                "assert len(grooved.decompose()) == 1; "
                "assert len(grooved.slice(6).to_polygons()) == 3; "
                "assert len(grooved.slice(4).to_polygons()) == 1",
            ], project)
            self.assertEqual(result.returncode, 0, result.stderr)
            for command in ("doctor", "status"):
                result = self.run_cli(["-B", "-S", "-m", "cadkit", command, "--json"], project)
                self.assertEqual(result.returncode, 1 if command == "doctor" else 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["schema_version"], 1)
                if command == "status":
                    self.assertEqual(report["revision"]["id"], "initial")
                    self.assertEqual(report["qualification"]["status"], "missing")
            result = self.run_cli([project / "model.py"], root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse((root / "output").exists())
            output = project / "output"
            manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["parts"]), 2)
            self.assertEqual(len(manifest["instances"]), 6)
            result = self.run_cli(["-m", "unittest", "-v"], project)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Ran 3 tests", result.stderr)
            result = self.run_cli([project / "validate.py"], root)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads((output / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "passed" if os.environ.get("CADKIT_BROWSER") else
                             "geometry_passed_browser_not_run")
            self.assertEqual(report["exports"]["stls_reloaded"], 8)
            trial = root / "trial.json"
            trial.write_text(json.dumps({
                "id": "riser-01", "printer": "Fictional printer",
                "process": "Fictional FFF settings", "material": "Fictional PLA",
                "orientation": "Upright", "interface": "Riser support against top plate",
                "source": "Fictional fixture report, no actual physical trial",
                "observed_fit": "Illustrative snug fit",
            }), encoding="utf-8")
            preserved = {p.relative_to(project): (p.read_bytes(), p.stat().st_mtime_ns)
                         for p in project.rglob("*") if p.is_file()}
            result = self.run_cli(
                ["-B", "-S", "-m", "cadkit", "fit", "record", trial,
                 "--project", project], project)
            self.assertEqual(result.returncode, 0, result.stderr)
            logged = json.loads(result.stdout)
            self.assertEqual(logged["evidence"]["revision"], manifest["revision"])
            self.assertEqual(logged["evidence"]["manifest_sha256"], digest(output / "manifest.json"))
            self.assertEqual(logged["evidence"]["files_sha256"], manifest["files_sha256"])
            self.assertEqual(preserved, {name: ((project / name).read_bytes(),
                                               (project / name).stat().st_mtime_ns)
                                         for name in preserved})
            missing = root / "missing exports"
            failed = self.run_cli([project / "validate.py", "--output", missing], root)
            self.assertNotEqual(failed.returncode, 0)
            self.assertEqual(json.loads((missing / "validation.json").read_text())["status"], "failed")
            result = self.run_cli(
                ["-m", "cadkit.viewer", output / "assembled", "--units", "mm", "--no-open"],
                project,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("RuntimeWarning", result.stderr)
            bad = root / "bad.json"
            bad.write_text('{"schema_version": 1}', encoding="utf-8")
            invalid_output = root / "invalid-output"
            result = self.run_cli(
                [project / "model.py", "--brief", bad, "--output", invalid_output], root,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Brief name", result.stderr)
            self.assertFalse(invalid_output.exists())

    def test_local_fit_log_survives_sourced_incremental_adjustment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = new_project.create_project(root / "design")
            qualified = self.run_cli(["-m", "cadkit.incremental", "qualify"], project)
            self.assertEqual(qualified.returncode, 0, qualified.stderr)
            trial = root / "trial.json"
            trial.write_text(json.dumps({
                "id": "riser-01", "printer": "Fictional printer",
                "process": "Fictional FFF settings", "material": "Fictional PLA",
                "orientation": "Upright", "interface": "Riser gap against sample",
                "source": "Fictional fixture report, no actual physical trial",
                "observed_fit": "Sample does not pass through the gap",
            }), encoding="utf-8")
            recorded = self.run_cli(["-B", "-m", "cadkit", "fit", "record", trial], project)
            self.assertEqual(recorded.returncode, 0, recorded.stderr)
            record = json.loads(recorded.stdout)
            log = project / ".cadkit-local" / "fit-trials" / "trial-riser-01.json"
            log_bytes = log.read_bytes()
            brief_path = project / "design_brief.json"
            before = json.loads(brief_path.read_text(encoding="utf-8"))
            correction = root / "correction.json"
            fact = dict(before["dimensions"]["gap"], value=45,
                        source="Explicit fictional choice informed by local trial riser-01",
                        status="estimated")
            correction.write_text(json.dumps({"gap": fact}), encoding="utf-8")
            revised = self.run_cli([
                "-m", "cadkit.incremental", "revise", "--revision", "fit-02",
                "--delta", "Explicit trial-informed gap adjustment", "--updates", correction,
                "--preserve", "dimensions.width", "--preserve", "dimensions.depth",
            ], project)
            self.assertEqual(revised.returncode, 0, revised.stderr)
            after = json.loads(brief_path.read_text(encoding="utf-8"))
            self.assertEqual(after["revision"]["id"], "fit-02")
            self.assertEqual(after["dimensions"]["gap"], fact)
            for name in set(before["dimensions"]) - {"gap"}:
                self.assertEqual(after["dimensions"][name], before["dimensions"][name])
            self.assertEqual(log.read_bytes(), log_bytes)
            listed = self.run_cli(["-B", "-S", "-m", "cadkit", "fit", "list"], project)
            self.assertEqual(listed.returncode, 0, listed.stderr)
            self.assertEqual(json.loads(listed.stdout), [record])
            self.assertEqual(record["evidence"]["revision"]["id"], before["revision"]["id"])

    def test_generated_status_matches_real_qualification_and_detects_source_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            project = new_project.create_project(Path(directory) / "project")
            result = self.run_cli(["-m", "cadkit.incremental", "qualify"], project)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = self.run_cli(["-B", "-m", "cadkit", "status", "--json"], project)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["qualification"]["status"], "current")
            before = {p.relative_to(project): digest(p)
                      for p in (project / "output").rglob("*") if p.is_file()}
            model = project / "model.py"
            model.write_text(model.read_text(encoding="utf-8") + "\n# Pending source edit.\n",
                             encoding="utf-8")
            result = self.run_cli(["-B", "-m", "cadkit", "status", "--json"], project)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["qualification"]["status"], "stale")
            self.assertEqual(report["qualification"]["reasons"], ["source_changed"])
            self.assertEqual(before, {p.relative_to(project): digest(p)
                                     for p in (project / "output").rglob("*") if p.is_file()})

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"),
                         "Set CADKIT_BROWSER and install playwright for browser checks")
    def test_generated_project_offline_viewer(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = new_project.create_project(root / "viewer project")
            result = self.run_cli([project / "model.py"], root)
            self.assertEqual(result.returncode, 0, result.stderr)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                    args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
                )
                page = browser.new_page(viewport={"width": 1400, "height": 1000})
                errors, remote = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: remote.append(request.url)
                        if request.url.startswith(("http://", "https://")) else None)
                page.goto((project / "output" / "viewer.html").as_uri(), wait_until="load")
                page.wait_for_function(
                    "document.getElementById('status').textContent.startsWith('6 / 6')"
                )
                self.assertEqual(page.locator("#components .part").count(), 6)
                self.assertIn("gap: 32 mm (assumed;", page.locator("#assumptions").text_content())
                self.assertIn("+Z up", page.locator("#conventions").text_content())
                self.assertTrue(page.locator("#error").is_hidden())
                pixels = page.evaluate("""()=>{
                    draw();
                    const bytes=new Uint8Array(canvas.width*canvas.height*4);
                    gl.readPixels(0,0,canvas.width,canvas.height,gl.RGBA,gl.UNSIGNED_BYTE,bytes);
                    let colored=0;
                    for(let i=0;i<bytes.length;i+=4){
                        if(Math.max(bytes[i],bytes[i+1],bytes[i+2])-
                           Math.min(bytes[i],bytes[i+1],bytes[i+2])>45)colored++;
                    }
                    return colored;
                }""")
                self.assertGreater(pixels, 1000)
                self.assertTrue(page.locator("#component-panel").is_hidden())
                page.get_by_role("button", name="Components", exact=True).click()
                page.locator("#search").fill("standoff_2")
                self.assertEqual(page.locator("#components .part:visible").count(), 1)
                page.locator("#components .part:visible button").click()
                self.assertIn("nominal bore", page.locator("#selected").inner_text())
                page.locator("#isolate").click()
                self.assertTrue(page.locator("#status").inner_text().startswith("1 / 6"))
                self.assertEqual(page.evaluate("gl.getError()"), 0)
                self.assertFalse(errors, errors)
                self.assertFalse(remote, remote)
                browser.close()


if __name__ == "__main__":
    unittest.main()
