from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_revision import ROOT, brief
import new_project
from cadkit import Assembly, Instance, Part, Placement, VisualRegion
from cadkit.construction import check_presentation, check_steps, generate, storyboard, validate_plan, verify
from cadkit.geometry import box, cylinder
from cadkit.review import read_packet
from cadkit.revision import make_snapshot


def step(name, moving, start=(0, 0, 0), end=(0, 0, 0)):
    return dict(id=name, title=name, instruction="Synthetic test step", source="Synthetic fixture",
                moving=moving, from_mm=list(start), to_mm=list(end))


class ConstructionTests(unittest.TestCase):
    def test_small_assembly_interference_is_not_hidden(self):
        solids = {"plate": box(4, 4, .1) - cylinder(.48, .3).translate((2, 2, -.1)),
                  "pin": cylinder(.5, 1).translate((2, 2, -.45))}
        with self.assertRaisesRegex(ValueError, "assembly pose interference"):
            check_steps({"steps": [step("place", ["plate", "pin"])]}, solids)

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for presentation checks")
    def test_introduction_ids_display_names_and_far_motion_have_valid_rendered_poses(self):
        from playwright.sync_api import Error, sync_playwright

        assembly = Assembly("Presentation fixture", "+Z up", revision=make_snapshot(brief()))
        assembly.add_part(Part("block", box(10, 10, 10), "Shared display name",
                               "Concept", "#8fc5e8"))
        assembly.add_instance(Instance("base", "block"))
        assembly.add_instance(Instance("constructor", "block", Placement((30, 0, 0))))
        plans = [
            [step("place", ["base"]), step("lower", ["constructor"], (0, 0, 20))],
            [step("lower-start", ["base"], (0, 0, -1000), (0, 0, -1000)),
             step("upper-start", ["constructor"], (0, 0, 1000), (0, 0, 1000)),
             step("raise", ["base"], (0, 0, -1000)),
             step("lower", ["constructor"], (0, 0, 1000))],
        ]
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            app = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                     args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                for regions in (False, True):
                    if regions:
                        assembly.parts["block"] = Part(
                            "block", box(10, 10, 10), "Shared display name", "Concept", "#8fc5e8",
                            visual_regions=(VisualRegion("accent", "Accent", "#deb478", (0, 1)),))
                    output = assembly.export(Path(directory) / ("regions" if regions else "plain"))
                    scene = read_packet(output / "review-state.json")["current"]["scene"]
                    for steps in plans:
                        plan = {"steps": steps, "title": "Synthetic poses", "revision": {"id": "test"}}
                        path = Path(directory) / "assembly.html"
                        path.write_text(storyboard(scene, plan), encoding="utf-8")
                        page = app.new_page()
                        page.goto(path.as_uri())
                        result = check_presentation(page, plan)
                        self.assertEqual(len(result["samples"]), len(steps) * 3 + 1)
                        for seconds in ("NaN", "Infinity", "-1", str(len(steps) * 4 + 1)):
                            with self.subTest(seconds=seconds):
                                with self.assertRaisesRegex(Error, "Seek requires"):
                                    page.evaluate(f"cadConstructionPresentation.seek({seconds})")
                        first = result["samples"][0]["parts"]
                        self.assertEqual({p["id"] for p in first if p["visible"]}, {"base"})
                        if len(steps) == 4:
                            original_span = page.evaluate("span")
                            page.evaluate("span=1")
                            with self.assertRaisesRegex(ValueError, "Invalid assembly presentation"):
                                check_presentation(page, plan)
                            page.evaluate("(value)=>span=value", original_span)
                            page.evaluate("cadConstructionPresentation.seek(0)")
                        page.evaluate("parts.find(p=>(p.physical_instance_id||p.name)==='constructor').visible=true")
                        page.evaluate("cadConstructionPresentation.seek=()=>{}")
                        with self.assertRaisesRegex(ValueError, "Invalid assembly presentation"):
                            check_presentation(page, plan)
                        page.close()
            finally:
                app.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for motion depth checks")
    def test_storyboard_large_positive_and_negative_depth_stays_visible(self):
        import math
        import trimesh
        from playwright.sync_api import sync_playwright
        from cadkit.scene import scene_data
        from cadkit.validation import rendered_pixels

        scene = scene_data([("block", trimesh.creation.box(extents=(100, 100, 100)))],
                           title="Synthetic motion depth", coordinate_system="+Z up; mm")
        plan = dict(title="Synthetic motion depth", revision={"id": "depth-fixture"},
                    steps=[step("cross-depth", ["block"], (0, 0, 1000), (0, 0, -1000)),
                           step("return", ["block"], (0, 0, -1000))])
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            path = Path(directory) / "motion.html"
            path.write_text(storyboard(scene, plan), encoding="utf-8")
            browser = pw.chromium.launch(
                executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page(viewport={"width": 1400, "height": 1000}, offline=True)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                # Sample the existing animation deterministically, without an unmerged seek API.
                page.add_init_script("window.requestAnimationFrame=()=>0")
                page.goto(path.as_uri())
                page.wait_for_function("typeof cadConstructionPresentation!=='undefined'")
                frame = page.evaluate("({center:[...center],span})")
                self.assertGreater(frame["span"], 20)
                self.assertEqual(frame["center"], [0, 0, 0])
                for yaw, pitch in ((math.pi, math.pi / 2), (math.pi, -math.pi / 2),
                                   (math.pi - .5, .85)):
                    for seconds in (0, 1, 2, 3, 4, 6, 8):
                        with self.subTest(yaw=yaw, pitch=pitch, seconds=seconds):
                            page.evaluate("""({yawValue,pitchValue,seconds})=>{
                                yaw=yawValue;pitch=pitchValue;started=0;animate(seconds*1000);
                            }""", dict(yawValue=yaw, pitchValue=pitch, seconds=seconds))
                            self.assertGreater(rendered_pixels(page), 50)
                            self.assertEqual(page.evaluate("({center:[...center],span})"), frame)
                            self.assertEqual(page.evaluate("gl.getError()"), 0)
                self.assertFalse(errors, errors)
            finally:
                browser.close()

    def test_long_spindle_requires_loose_bridge_before_mounting(self):
        solids = {"base": box(20, 20, 2),
                  "bridge": (box(10, 10, 2)-cylinder(1.5, 4).translate((5, 5, -1))).translate((0, 0, 20)),
                  "spindle": cylinder(1, 30).translate((5, 5, 10))}
        bad = {"steps": [step("base", ["base"]), step("mount", ["bridge"]),
                         step("insert", ["spindle"], (0, 0, -30))]}
        with self.assertRaisesRegex(ValueError, "blocked assembly access spindle/base"):
            check_steps(bad, solids)
        good = {"steps": [step("base", ["base"]),
                          step("loose", ["bridge"], (0, 0, 100), (0, 0, 100)),
                          step("insert", ["spindle"], (0, 0, 70), (0, 0, 100)),
                          step("mount", ["bridge", "spindle"], (0, 0, 100))]}
        self.assertEqual(len(check_steps(good, solids)), 4)

    def test_original_wider_bridges_fail_before_guide_publication(self):
        for station in (85, 92):
            solids = {"bridge_y": box(73.5, 25, 10).translate((1.3, station-12.5, 0)),
                      "bridge_x": box(25, 73.5, 10).translate((station-12.5, 1.3, 0))}
            plan = {"steps": [step("place", list(solids))]}
            if station == 85:
                with self.assertRaisesRegex(ValueError, "assembly pose interference"):
                    check_steps(plan, solids)
            else:
                self.assertEqual(check_steps(plan, solids)[0]["status"], "passed")

    def test_sequence_cannot_teleport_previously_placed_parts_or_omit_final_members(self):
        solids = {"one": box(1, 1, 1), "two": box(1, 1, 1).translate((3, 0, 0))}
        with self.assertRaisesRegex(ValueError, "preceding pose"):
            check_steps({"steps": [step("first", ["one"]),
                                   step("teleport", ["one"], (0, 0, 10))]}, solids)
        with self.assertRaisesRegex(ValueError, "every instance"):
            check_steps({"steps": [step("only", ["one"])]}, solids)

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for publication checks")
    def test_bundle_revision_inventory_recording_and_tamper_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            project = new_project.create_project(Path(directory) / "project")
            environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            environment.pop("PYTHONPATH", None)
            command = subprocess.run(
                [sys.executable, "-m", "cadkit.incremental", "qualify",
                 "--browser", os.environ["CADKIT_BROWSER"]],
                cwd=project, env=environment, text=True, capture_output=True, timeout=120)
            self.assertEqual(command.returncode, 0, command.stderr)
            identity = json.loads((project / "output" / "revision-state.json").read_text())["identity"]
            manifest = json.loads((project / "output" / "manifest.json").read_text())
            members = [item["id"] for item in manifest["instances"]]
            plan = dict(schema_version=1, revision=identity, title="Synthetic prototype",
                        source="Synthetic lab, not user acceptance", context_instances=[],
                        items=[dict(id="components", description="Illustrative component",
                                    units=[[name] for name in members], source="Qualified instance inventory", notes="")],
                        steps=[step("base-spacers", [name for name in members if name != "top"]),
                               step("lower-top", ["top"], (0, 0, 20))],
                        limitations=["Static spacers: insertion not checked; no physical acceptance"])
            for mutation in ("stale", "duplicate", "missing", "dimension"):
                bad = deepcopy(plan)
                if mutation == "stale":
                    bad["revision"]["brief_sha256"] = "0"*64
                elif mutation == "duplicate":
                    bad["items"][0]["units"].append([members[0]])
                elif mutation == "missing":
                    bad["items"][0]["units"].pop()
                else:
                    bad["items"][0]["dimension_keys"] = ["absent"]
                with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                    validate_plan(bad, identity, set(members))
            plan_path = project / "construction-plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            output = generate(project, plan_path, project / "construction",
                              browser=Path(os.environ["CADKIT_BROWSER"]))
            self.assertEqual(verify(project, plan_path, output)["revision"], identity)
            self.assertGreater((output / "assembly.webm").stat().st_size, 1000)
            samples = json.loads((output / "presentation-checks.json").read_text())["samples"]
            self.assertEqual(len(samples), len(plan["steps"]) * 3 + 1)
            self.assertNotIn(b"\r\r\n", (output / "parts.csv").read_bytes())
            self.assertIn(identity["brief_sha256"], (output / "guide.html").read_text())
            self.assertIn(",6,", (output / "parts.csv").read_text())
            with self.assertRaisesRegex(ValueError, "new construction destination"):
                generate(project, plan_path, output)
            original = (output / "guide.html").read_bytes()
            (output / "guide.html").write_bytes(original+b"changed")
            with self.assertRaisesRegex(ValueError, "deliverables changed"):
                verify(project, plan_path, output)
            (output / "guide.html").write_bytes(original)
            video = (output / "assembly.webm").read_bytes()
            (output / "assembly.webm").write_bytes(video+b"changed")
            with self.assertRaisesRegex(ValueError, "deliverables changed"):
                verify(project, plan_path, output)
            (output / "assembly.webm").write_bytes(video)
            plan["steps"][0]["instruction"] = "Changed assembly order"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "receipt is stale"):
                verify(project, plan_path, output)


if __name__ == "__main__":
    unittest.main()
