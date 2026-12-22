"""Focused union-before-cut regression; synthetic geometry, not the fish design."""

from pathlib import Path
import os
import sys
import tempfile
import unittest

import manifold3d as m
import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "foundation"))
from cadkit import Assembly, Instance, Part
from cadkit.geometry import box
from cadkit.validation import Context, boolean_volume, check_exports, mesh_solid, require
from cadkit.revision import advance_revision, make_snapshot


IDS = {"middle_bump", "near_bump", "far_bump"}


def fixture(middle_x=1.5):
    body = box(8, 8, 2).translate((-4, -4, -2))
    cutter = box(.6, 8, 1).translate((-.3, -4, -.5))
    protected = {
        name: m.Manifold.sphere(.75, circular_segments=32).translate(center)
        for name, center in (
            ("middle_bump", (middle_x, 0, 0)),
            ("near_bump", (1.5, -2, 0)),
            ("far_bump", (1.5, 2, 0)),
        )
    }
    union = body
    for detail in protected.values():
        union += detail
    final = union - cutter
    assembly = Assembly("Synthetic seam and raised details", "+X right, +Y back, +Z up; mm")
    assembly.add_part(Part("body", final, "Body", "Unrated fixture", "#70c7d7"))
    assembly.add_instance(Instance("body", "body"))
    return assembly, body, cutter, protected, union


def check_details(final, body, cutter, protected):
    """Project-specific pattern for checks.py; no feature registry or runtime API."""
    require(set(protected) == IDS, "Expected all three named protected details")
    gaps, losses = {}, {}
    for name, detail in protected.items():
        require(boolean_volume(detail ^ cutter, f"{name} cutter intersection") < 1e-8,
                f"Cutter intersects {name}")
        gap = detail.min_gap(cutter, 2)
        require(gap > 1e-5, f"{name} needs positive seam separation")
        cap = detail - body
        require(boolean_volume(cap, f"{name} intended cap") > .1, f"{name} has no meaningful exposed cap")
        loss = boolean_volume(cap - final, f"{name} exposed cap")
        require(loss < 1e-7, f"Exposed cap of {name} was cut")
        gaps[name], losses[name] = float(gap), float(loss)
    return {"protected_ids": sorted(protected), "gap_mm": gaps,
            "cap_loss_mm3": losses, "minimum_gap_mm": min(gaps.values())}


class FeaturePreservationTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for neighbor-inclusive views")
    def test_comparable_oblique_view_keeps_changed_bump_seam_and_neighbors_in_frame(self):
        from playwright.sync_api import sync_playwright
        from test_revision import brief

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            root = Path(directory)
            source = brief()
            source["name"] = "Synthetic raised-detail preservation"
            before, *_ = fixture(middle_x=.4)
            before.revision = make_snapshot(source)
            old_output = before.export(root / "before")
            after, *_ = fixture()
            after.revision = make_snapshot(advance_revision(
                source, "clearance-02", "Move middle bump only; retain both neighbors"))
            output = after.export(root / "after", previous_output=old_output)
            browser = pw.chromium.launch(
                executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page(viewport={"width": 1900, "height": 1100})
                page.goto((output / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                page.locator("#show-comparison").check()
                for name in ("current", "previous"):
                    page.frame(name=name).wait_for_function("typeof initialized!=='undefined' && initialized")
                page.frame(name="current").evaluate("""()=>{
                    const f=model.reviewFrame;
                    yaw=.2;pitch=.9;center=[.5,0,0].map((v,i)=>(v-f.origin_mm[i])/f.scale_mm);
                    span=1.1;zoom=1;pan=[0,0];draw();
                }""")
                page.wait_for_function("cadReview.getState().view.camera.yaw===.2")
                previous = page.frame(name="previous")
                previous.wait_for_function("yaw===.2 && pitch===.9 && span===1.1")
                cameras = []
                for name, middle in (("current", 1.5), ("previous", .4)):
                    frame = page.frame(name=name)
                    result = frame.evaluate("""middle=>{
                        draw();const f=model.reviewFrame;
                        const points=[[middle,0,.7],[1.5,-2,.7],[1.5,2,.7],[.3,0,.45]];
                        const scale=Math.min(canvas.clientWidth,canvas.clientHeight)/span*zoom;
                        const pixels=points.map(point=>{
                            const q=point.map((v,i)=>(v-f.origin_mm[i])/f.scale_mm-center[i]);
                            const along=q[0]*Math.sin(yaw)+q[1]*Math.cos(yaw);
                            return [canvas.clientWidth/2+(q[0]*Math.cos(yaw)-q[1]*Math.sin(yaw))*scale,
                                canvas.clientHeight/2-(q[2]*Math.cos(pitch)-along*Math.sin(pitch))*scale];
                        });
                        return {camera:reviewState().camera,pixels,width:canvas.clientWidth,
                            height:canvas.clientHeight,error:gl.getError(),visible:parts.every(p=>p.visible)};
                    }""", middle)
                    self.assertTrue(result["visible"])
                    self.assertEqual(result["error"], 0)
                    for x, y in result["pixels"]:
                        self.assertGreater(x, 30)
                        self.assertLess(x, result["width"] - 30)
                        self.assertGreater(y, 30)
                        self.assertLess(y, result["height"] - 30)
                    cameras.append(result["camera"])
                self.assertEqual(*cameras)
                capture = root / "changed-feature-and-neighbors.png"
                page.locator("#model-views").screenshot(path=str(capture))
                self.assertGreater(capture.stat().st_size, 10000)
            finally:
                browser.close()

    def test_corrected_placement_preserves_named_caps_in_final_and_reloaded_stl(self):
        assembly, body, cutter, protected, _ = fixture()
        measured = check_details(assembly.parts["body"].solid, body, cutter, protected)
        self.assertAlmostEqual(measured["minimum_gap_mm"], .45, places=5)
        self.assertEqual(measured["protected_ids"], sorted(IDS))
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(Context(assembly), output)
            reloaded = mesh_solid(trimesh.load_mesh(output / "parts" / "body.stl"))
            self.assertEqual(check_details(reloaded, body, cutter, protected), measured)

    def test_old_placement_is_valid_and_edit_local_but_fails_feature_preservation(self):
        assembly, body, cutter, protected, union = fixture(middle_x=.4)
        final = assembly.parts["body"].solid
        self.assertEqual(final.status(), m.Error.NoError)
        self.assertEqual(len(final.decompose()), 1)
        context = Context(assembly)
        self.assertTrue(context.local["body"].is_volume)
        self.assertEqual(context.check_interferences()["pairs"], 0)
        self.assertLess(((union - final) - cutter).volume(), 1e-8)
        cap = protected["middle_bump"] - body
        self.assertGreater((cap - final).volume() / cap.volume(), .05)
        with tempfile.TemporaryDirectory() as directory:
            output = assembly.export(directory)
            check_exports(context, output)
            reloaded = mesh_solid(trimesh.load_mesh(output / "parts" / "body.stl"))
            self.assertGreater((cap - reloaded).volume() / cap.volume(), .05)
        with self.assertRaisesRegex(ValueError, "Cutter intersects middle_bump"):
            check_details(final, body, cutter, protected)

    def test_positive_gap_does_not_hide_cap_loss_or_missing_named_detail(self):
        assembly, body, cutter, protected, _ = fixture()
        top_cut = box(2, 2, 1).translate((.5, -1, .4))
        damaged = assembly.parts["body"].solid - top_cut
        self.assertGreater(protected["middle_bump"].min_gap(cutter, 2), .4)
        with self.assertRaisesRegex(ValueError, "Exposed cap of middle_bump"):
            check_details(damaged, body, cutter, protected)
        with self.assertRaisesRegex(ValueError, "all three named"):
            check_details(damaged, body, cutter, {k: v for k, v in protected.items()
                                                if k != "middle_bump"})

    def test_tangent_detail_has_no_overlap_but_fails_positive_gap(self):
        assembly, body, cutter, protected, _ = fixture(middle_x=1.05)
        self.assertLess((protected["middle_bump"] ^ cutter).volume(), 1e-8)
        with self.assertRaisesRegex(ValueError, "positive seam separation"):
            check_details(assembly.parts["body"].solid, body, cutter, protected)


if __name__ == "__main__":
    unittest.main()
