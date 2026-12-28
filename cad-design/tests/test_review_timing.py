from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import mock_open, patch
import zipfile

from test_revision import ROOT, brief, fixture
import new_project
import run_session as runner
import test_runner as runner_tests
from cadkit.preview import export_preview
from cadkit.review import read_packet
from cadkit.revision import advance_revision, verify_export
from cadkit.timing import stage
from cadkit.validation import Context, check_exports


def click_frame_control(locator):
    # Let Chromium update iframe hit testing after nested document scrolling.
    locator.hover()
    locator.click()


class TimingTests(unittest.TestCase):
    def test_primary_error_survives_failed_stage_evidence_without_exception_notes(self):
        class Python310Error(ValueError):
            @property
            def add_note(self):
                raise AttributeError("add_note is unavailable on Python 3.10")

        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            path = Path(directory) / "stages.jsonl"
            for error_type in (ValueError, Python310Error):
                with self.subTest(error_type=error_type.__name__):
                    primary = error_type("geometry failure")
                    telemetry = OSError("stage evidence unavailable")
                    with patch.dict(os.environ, {"CADKIT_STAGE_FILE": str(path)}), patch.object(
                            Path, "open", side_effect=[mock_open().return_value, telemetry]):
                        with self.assertRaises(ValueError) as failure:
                            with stage("geometry"):
                                raise primary
                    self.assertIs(failure.exception, primary)
                    if callable(getattr(primary, "add_note", None)):
                        self.assertIn("Stage evidence also failed: stage evidence unavailable", primary.__notes__)
                    else:
                        self.assertFalse(hasattr(primary, "__notes__"))
                        self.assertIs(primary.__cause__, telemetry)

    def test_runner_collects_real_cad_tool_stages_and_does_not_invent_visible_preview(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            new_project.create_project(root / "design")
            fake = root / "fake_cli.py"
            fake.write_text(runner_tests.FAKE_CLI)
            options = runner_tests.RunnerTests().options(root, "pipeline")
            environment = dict(os.environ)
            environment.pop("CADKIT_BROWSER", None)
            with patch.dict(os.environ, environment, clear=True), patch.object(
                    runner, "find_cli", return_value=[sys.executable, str(fake)]):
                result = runner.execute(options)
            pipeline = result["timings"]["pipeline"]
            self.assertEqual(pipeline["stages"]["geometry"][0]["status"], "passed")
            self.assertEqual(pipeline["stages"]["export_checks"][0]["status"], "passed")
            self.assertEqual(result["first_visible_preview"]["status"], "not_observed")
            self.assertGreater(result["first_ready_orchestration_seconds"], result["timings"]["cli_probe_seconds"])

    def test_first_host_open_is_separate_from_ready_and_survives_republishing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / "fake_cli.py"
            fake.write_text(runner_tests.FAKE_CLI)
            options = runner_tests.RunnerTests().options(root, "previews-open")
            options.await_preview = True
            with patch.object(runner, "find_cli", return_value=[sys.executable, str(fake)]):
                result = runner.execute(options)
            self.assertEqual(result["first_visible_preview"]["build_id"], "first")
            self.assertEqual(result["attempts"][0]["latest_preview"]["build_id"], "second")
            self.assertGreaterEqual(result["first_visible_preview"]["orchestration_seconds"],
                                    result["first_ready_orchestration_seconds"])

    def test_activity_spans_preserve_overlaps_and_incomplete_observations(self):
        state = runner.Progress(10)
        state.accept({"type": "model.call_start"}, 11)
        state.accept({"type": "tool.execution_start", "data": {"toolCallId": "a"}}, 12)
        state.accept({"type": "tool.execution_complete", "data": {"toolCallId": "a"}}, 14)
        state.accept({"type": "model.call_finished"}, 15)
        state.accept({"type": "tool.execution_start", "data": {"toolCallId": "b"}}, 16)
        timings = state.timings()
        self.assertEqual(timings["model_activity"]["spans"][0]["elapsed_seconds"], 4)
        self.assertEqual(timings["tool_execution"]["spans"][0]["elapsed_seconds"], 2)
        self.assertEqual(timings["tool_execution"]["spans"][1]["status"], "incomplete")
        self.assertNotIn("elapsed_seconds", timings["tool_execution"]["spans"][1])
        self.assertEqual(timings["compaction"]["status"], "not_observed")

    def test_stage_failures_and_packaging_are_measured_without_changing_primary_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "stages.jsonl"
            with patch.dict(os.environ, {"CADKIT_STAGE_FILE": str(path), "CADKIT_PREVIEW_RUN_ID": "timed"}):
                with self.assertRaisesRegex(ValueError, "geometry failure"):
                    with stage("geometry"):
                        raise ValueError("geometry failure")
                with stage("packaging"):
                    with zipfile.ZipFile(Path(directory) / "package.zip", "w") as archive:
                        archive.writestr("fact.json", '{"value":1}')
            evidence = runner.pipeline_timings(path, "timed")
            self.assertEqual(evidence["stages"]["geometry"][0]["status"], "failed")
            self.assertEqual(evidence["stages"]["packaging"][0]["status"], "passed")
            self.assertGreaterEqual(evidence["stages"]["packaging"][0]["elapsed_seconds"], 0)
            path.write_text('{"run_id":"timed","event":"cadkit.stage"}\n')
            self.assertEqual(runner.pipeline_timings(path, "timed")["status"], "invalid_evidence")

    def test_actual_scaffold_pipeline_records_geometry_export_and_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            project = new_project.create_project(Path(directory) / "project")
            path = project / "stages.jsonl"
            env = {**os.environ, "CADKIT_STAGE_FILE": str(path), "CADKIT_PREVIEW_RUN_ID": "pipeline"}
            env.pop("CADKIT_BROWSER", None)
            for command in (["model.py"], ["validate.py"]):
                result = subprocess.run([sys.executable, *command], cwd=project, env=env,
                                        capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
            evidence = runner.pipeline_timings(path, "pipeline")
            for name in ("geometry", "export", "validation", "validation_rebuild", "project_checks", "export_checks",
                         "interference_checks", "validation_report"):
                self.assertEqual(evidence["stages"][name][0]["status"], "passed", name)
            self.assertEqual(evidence["stages"]["browser_checks"], [])
            marker = json.loads((project / "output" / "preview-ready.json").read_text())
            self.assertEqual(Path(marker["viewer"]).name, "review.html")
            self.assertIn("export_seconds", marker["timings"])


class ReviewTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for review storage checks")
    def test_review_storage_failures_disable_retries_without_losing_open_page_state(self):
        from playwright.sync_api import Error, sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            _, _, _, _, after, last = self.revisions(Path(directory))
            packet = json.loads((last / "review-state.json").read_text())
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                for failure in ("access", "read", "save", "quota", "unexpected-read", "unexpected-save"):
                    with self.subTest(failure=failure):
                        context = browser.new_context(offline=True)
                        try:
                            context.add_init_script("""(()=>{
                                if(window!==top)return;
                                const failure=__FAILURE__;
                                window.storageCalls={access:0,read:0,save:0};
                                const fail=()=>{
                                    if(failure.startsWith("unexpected"))throw Error("Test unexpected failure");
                                    throw new DOMException("Test storage denial",
                                        failure==="quota"?"QuotaExceededError":"SecurityError");
                                };
                                Object.defineProperty(window,"sessionStorage",{get(){
                                    storageCalls.access++;
                                    if(failure==="access")fail();
                                    return {getItem(){
                                        storageCalls.read++;
                                        if(failure.endsWith("read"))fail();
                                        return null;
                                    },setItem(){storageCalls.save++;fail();}};
                                }});
                            })();""".replace("__FAILURE__", json.dumps(failure)))
                            page = context.new_page()
                            errors = []
                            page.on("pageerror", lambda error: errors.append(str(error)))
                            page.goto((after / "review.html").as_uri())
                            page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                            current = page.frame(name="current")
                            current.wait_for_function("typeof initialized!=='undefined' && initialized")
                            status = page.locator("#storage-status").inner_text()
                            self.assertIn("cannot survive reload", status)
                            if failure.startswith("unexpected"):
                                self.assertIn("failed: Test unexpected failure", status)
                                self.assertNotIn("storage is unavailable", status)
                            else:
                                self.assertIn("UI state storage is unavailable", status)
                            calls = page.evaluate("storageCalls")
                            self.assertEqual(calls, {
                                "access": 1, "read": int(failure != "access"),
                                "save": int(failure in ("save", "quota", "unexpected-save"))})
                            self.assertEqual(page.locator("#message").inner_text(), "")
                            page.locator("#show-comparison").check()
                            current.evaluate("parts[0].visible=false;zoom=1.3;draw()")
                            page.wait_for_function("cadReview.getState().view.camera.zoom===1.3")
                            before = page.evaluate("cadReview.getState().view")
                            self.assertFalse(before["visibility"]["plate"])
                            self.assertEqual(page.evaluate("p=>cadReview.load(p)", packet)["status"], "pending")
                            self.assertIn("waiting", page.locator("#message").inner_text())
                            page.evaluate("cadReview.preset('front');cadReview.preset('top')")
                            self.assertIn("waiting", page.locator("#message").inner_text())
                            before = page.evaluate("cadReview.getState().view")
                            self.assertEqual(page.evaluate("cadReview.apply()")["status"], "applied")
                            self.assertEqual(page.evaluate("cadReview.getState().revision.id"), "widest")
                            self.assertEqual(page.evaluate("cadReview.getState().view"), before)
                            self.assertTrue(page.locator("#show-comparison").is_checked())
                            with self.assertRaises(Error):
                                page.evaluate("p=>cadReview.load(p)", dict(packet, sha256="0" * 64))
                            with self.assertRaises(Error):
                                page.evaluate("p=>cadReview.load(p)", json.loads(
                                    (after / "review-state.json").read_text()))
                            self.assertEqual(page.evaluate("cadReview.getState().revision.id"), "widest")
                            self.assertIsNone(page.evaluate("cadReview.getState().pending"))
                            self.assertEqual(page.evaluate("storageCalls"), calls)
                            self.assertEqual(page.locator("#storage-status").inner_text(), status)
                            self.assertFalse(errors, errors)
                        finally:
                            context.close()
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for review storage checks")
    def test_review_available_storage_restores_preferences_and_stale_revision_floor(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            _, _, _, _, after, last = self.revisions(Path(directory))
            packet = json.loads((last / "review-state.json").read_text())
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page()
                page.goto((after / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                page.frame(name="current").wait_for_function("typeof initialized!=='undefined' && initialized")
                page.locator("#show-comparison").check()
                page.evaluate("cadReview.preset('top')")
                state = page.evaluate("cadReview.getState()")
                saved = page.evaluate("JSON.parse(sessionStorage.getItem(key))")
                self.assertEqual(saved["view"], state["view"])
                self.assertEqual(saved["identity"], state["revision"])
                self.assertEqual(saved["ancestors"], json.loads(packet["payload"])["previous"][
                    "snapshot"]["brief"]["revision"]["ancestors"])
                self.assertTrue(saved["comparing"])
                page.reload()
                page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                self.assertEqual(page.evaluate("cadReview.getState().view"), state["view"])
                self.assertTrue(page.locator("#show-comparison").is_checked())
                self.assertEqual(page.locator("#storage-status").inner_text(), "")
                page.evaluate("p=>cadReview.load(p)", packet)
                self.assertEqual(page.evaluate("cadReview.apply()")["status"], "applied")
                page.reload()
                page.wait_for_function("cadReview.getState().blocked")
                self.assertIn("Blocked stale", page.locator("#identity").inner_text())
                self.assertEqual(page.frame(name="current").locator("canvas").count(), 0)
                self.assertEqual(page.evaluate("p=>cadReview.load(p)", packet)["status"], "pending")
                self.assertEqual(page.evaluate("cadReview.apply()")["status"], "applied")
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for review storage checks")
    def test_review_invalid_saved_json_is_reported_without_disabling_available_storage(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            _, _, _, _, after, _ = self.revisions(Path(directory))
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                context = browser.new_context(offline=True)
                context.add_init_script("""if(window===top)
                    sessionStorage.setItem("cad-review-ui:"+location.href.split("#")[0],"{");""")
                page = context.new_page()
                page.goto((after / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                self.assertIn("Saved UI state is invalid:", page.locator("#storage-status").inner_text())
                self.assertNotIn("storage is unavailable", page.locator("#storage-status").inner_text())
                page.evaluate("cadReview.preset('side')")
                self.assertEqual(page.evaluate("JSON.parse(sessionStorage.getItem(key)).view"),
                                 page.evaluate("cadReview.getState().view"))
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for sandboxed review checks")
    def test_review_in_opaque_origin_sandbox_keeps_storage_optional(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            root = Path(directory)
            _, _, _, _, after, _ = self.revisions(root)
            host = root / "host.html"
            host.write_text('<iframe name="review-shell" sandbox="allow-scripts" src="' +
                            (after / "review.html").as_uri() + '"></iframe>', encoding="utf-8")
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(host.as_uri())
                shell = page.frame(name="review-shell")
                shell.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                self.assertEqual(shell.evaluate("""()=>{
                    try{window.sessionStorage;return "available";}catch(error){return error.name;}
                }"""), "SecurityError")
                self.assertIn("UI state storage is unavailable", shell.locator("#storage-status").inner_text())
                shell.evaluate("cadReview.preset('top');cadReview.preset('side')")
                self.assertEqual(shell.locator("#message").inner_text(), "")
                self.assertTrue(shell.evaluate("!!cadReview.getState().view.camera"))
                self.assertEqual(page.locator("iframe").get_attribute("sandbox"), "allow-scripts")
                self.assertFalse(errors, errors)
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for layout checks")
    def test_components_panel_fills_model_and_controls_rows(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            _, _, _, _, after, _ = self.revisions(Path(directory))
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page(viewport={"width": 1600, "height": 900})
                for filename in ("viewer.html", "review.html"):
                    page.goto((after / filename).as_uri())
                    frame = page.main_frame if filename == "viewer.html" else page.frame(name="current")
                    frame.wait_for_function("document.getElementById('status').textContent.startsWith('1 / 1')")
                    click_frame_control(frame.get_by_role("button", name="Components", exact=True))
                    camera = frame.evaluate("({yaw,pitch,center,span,zoom,pan})")
                    for width in (1600, 1000, 320):
                        page.set_viewport_size({"width": width, "height": 900})
                        for expanded in (False, True, False):
                            with self.subTest(view=filename, width=width, expanded=expanded):
                                frame.evaluate("""open=>{
                                    el("navigation-controls").open=open;
                                    if(el("mesh-inspection"))el("mesh-inspection").open=open;
                                }""", expanded)
                                layout = frame.evaluate("""()=>{
                                    const box=s=>document.querySelector(s).getBoundingClientRect();
                                    const model=box(".viewport"),tray=box(".toolbar"),panel=box("aside");
                                    return {wide:innerWidth>850,
                                        top:panel.top-model.top,bottom:panel.bottom-tray.bottom,
                                        following:panel.top>=tray.bottom,right:tray.right-model.right,
                                        gap:tray.top-model.bottom,
                                        fits:document.documentElement.scrollWidth<=innerWidth};
                                }""")
                                self.assertTrue(layout["fits"], layout)
                                self.assertLessEqual(abs(layout["right"]), 1, layout)
                                self.assertAlmostEqual(layout["gap"], 12, delta=1)
                                if layout["wide"]:
                                    self.assertLessEqual(abs(layout["top"]), 1, layout)
                                    self.assertLessEqual(abs(layout["bottom"]), 1, layout)
                                else:
                                    self.assertTrue(layout["following"], layout)
                                self.assertEqual(frame.evaluate("({yaw,pitch,center,span,zoom,pan})"), camera)
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for touch checks")
    def test_native_emulated_pinch_capture_picking_and_pending_apply(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            _, _, _, _, after, last = self.revisions(Path(directory))
            packet = json.loads((last / "review-state.json").read_text())
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                context = browser.new_context(offline=True, has_touch=True,
                                              viewport={"width": 1600, "height": 1000})
                page = context.new_page()
                errors, remote = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: remote.append(request.url)
                        if request.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
                page.goto((after / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view")
                page.locator("#show-comparison").check()
                current, previous = page.frame(name="current"), page.frame(name="previous")
                for frame in (current, previous):
                    frame.wait_for_function("typeof initialized!=='undefined' && initialized")
                page.locator("#top").click()
                current.wait_for_function("pitch===Math.PI/2")
                current.evaluate("select(0)")
                page.wait_for_function("cadReview.getState().view.selected==='plate'")
                page.evaluate("p=>cadReview.load(p)", packet)
                initial = page.evaluate("cadReview.getState()")
                model_state = current.evaluate("reviewState()")
                session = context.new_cdp_session(page)
                for picking in (False, True):
                    with self.subTest(picking=picking):
                        if picking:
                            current.evaluate(
                                "setInspectionEnabled(true);pickInspection(canvas.clientWidth/2,canvas.clientHeight/2)")
                            self.assertEqual(current.evaluate("inspection.points.length"), 1)
                        points = current.evaluate("inspection.points")
                        current.locator("#view").hover(position={"x": 180, "y": 120})
                        bounds = current.locator("#view").bounding_box()
                        x, y = bounds["x"] + 180, bounds["y"] + 120
                        a = {"id": 1, "x": x, "y": y}
                        b = {"id": 2, "x": x + 80, "y": y}
                        camera = current.evaluate("({yaw,pitch,center,span,pan,zoom})")

                        def touch(kind, points):
                            session.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})

                        touch("touchStart", [a])
                        touch("touchStart", [a, b])
                        touch("touchMove", [a, dict(b, x=x + 160)])
                        current.wait_for_function("(zoomBefore)=>zoom>zoomBefore", arg=camera["zoom"])
                        self.assertAlmostEqual(current.evaluate("zoom"), camera["zoom"] * 2, delta=.01)
                        self.assertTrue(current.evaluate(
                            "pointers.size===2 && [...pointers.keys()].every(id=>canvas.hasPointerCapture(id))"))
                        self.assertEqual(current.evaluate("({yaw,pitch,center,span,pan})"),
                                         {k: v for k, v in camera.items() if k != "zoom"})
                        self.assertEqual(current.evaluate("inspection.points"), points)
                        previous.wait_for_function("(zoom)=>Math.abs(window.reviewState().camera.zoom-zoom)<.01",
                                                   arg=camera["zoom"] * 2)
                        page.wait_for_function("cadReview.getState().interacting.includes('current')")
                        self.assertEqual(page.evaluate("cadReview.apply().status"), "interaction_active")
                        touch("touchEnd", [a])
                        current.wait_for_function("pointers.size===1")
                        self.assertEqual(page.evaluate("cadReview.apply().status"), "interaction_active")
                        if picking:
                            touch("touchMove", [dict(a, x=x + 10)])
                            self.assertEqual(current.evaluate("yaw"), camera["yaw"])
                        touch("touchCancel" if picking else "touchEnd", [])
                        page.wait_for_function("cadReview.getState().interacting.length===0")
                        self.assertEqual(current.evaluate("inspection.points"), points)
                        state = page.evaluate("cadReview.getState()")
                        self.assertEqual(state["revision"], initial["revision"])
                        self.assertEqual(state["pending"], initial["pending"])
                        self.assertEqual(state["view"]["visibility"], model_state["visibility"])
                        self.assertEqual(state["view"]["selected"], model_state["selected"])
                        pan_camera = current.evaluate("({yaw,pitch,center,span,pan:[...pan],zoom})")
                        touch("touchStart", [a])
                        touch("touchStart", [a, b])
                        moved_a, moved_b = dict(a, x=x + 30, y=y + 20), dict(b, x=x + 110, y=y + 20)
                        touch("touchMove", [moved_a, moved_b])
                        current.wait_for_function(
                            "(before)=>Math.abs(pan[0]-before[0]-30)<.1 && Math.abs(pan[1]-before[1]-20)<.1",
                            arg=pan_camera["pan"])
                        self.assertEqual(current.evaluate("({yaw,pitch,center,span,zoom})"),
                                         {k: v for k, v in pan_camera.items() if k != "pan"})
                        self.assertEqual(current.evaluate("inspection.points"), points)
                        previous.wait_for_function(
                            "(expected)=>Math.abs(pan[0]-expected[0])<.1 && Math.abs(pan[1]-expected[1])<.1",
                            arg=[pan_camera["pan"][0] + 30, pan_camera["pan"][1] + 20])
                        page.wait_for_function("cadReview.getState().interacting.includes('current')")
                        self.assertEqual(page.evaluate("cadReview.apply().status"), "interaction_active")
                        touch("touchEnd", [moved_a])
                        current.wait_for_function("pointers.size===1")
                        self.assertEqual(page.evaluate("cadReview.apply().status"), "interaction_active")
                        touch("touchEnd", [])
                        page.wait_for_function("cadReview.getState().interacting.length===0")
                        self.assertEqual(current.evaluate("inspection.points"), points)
                touch("touchStart", [a])
                current.wait_for_function("!!inspection.gesture")
                current.evaluate('window.dispatchEvent(new Event("blur"))')
                page.wait_for_function("cadReview.getState().interacting.length===0")
                self.assertFalse(current.evaluate("!!inspection.gesture || pointers.size>0"))
                touch("touchEnd", [])
                self.assertEqual(current.evaluate("inspection.points"), points)
                session.detach()
                self.assertEqual(page.evaluate("cadReview.apply().status"), "applied")
                page.wait_for_function("cadReview.getState().revision.id==='widest'")
                self.assertFalse(errors, errors)
                self.assertFalse(remote, remote)
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for accessibility checks")
    def test_input_boundary_contrast_and_live_filter_results(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            _, _, _, _, after, last = self.revisions(Path(directory))
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                context = browser.new_context(offline=True, viewport={"width": 1440, "height": 1000})
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                for filename in ("viewer.html", "review.html"):
                    page.goto((after / filename).as_uri())
                    if filename == "review.html":
                        page.wait_for_function("cadReview.getState().view")
                        page.locator("#show-comparison").check()
                        frames = [page.frame(name="current"), page.frame(name="previous")]
                        for frame in frames:
                            frame.wait_for_function("typeof initialized!=='undefined' && initialized")
                        page.locator("#load").set_input_files(last / "review-state.json")
                        page.wait_for_function("!!cadReview.getState().pending")
                        review_state = page.evaluate("cadReview.getState()")
                    else:
                        page.wait_for_function("document.getElementById('status').textContent.startsWith('1 / 1')")
                        frames = [page.main_frame]
                    for frame in frames:
                        click_frame_control(frame.get_by_role("button", name="Components", exact=True))
                        if frame.locator("#mesh-inspection").count():
                            frame.locator("#mesh-inspection > summary").click()
                            frame.locator("#mesh-section > summary").click()
                    for theme in ("light", "dark"):
                        page.get_by_label("Theme", exact=True).select_option(theme)
                        for frame in frames:
                            frame.wait_for_function("(theme)=>viewerTheme.current===theme", arg=theme)
                            with self.subTest(view=filename, frame=frame.name, theme=theme, criterion="1.4.11"):
                                ratios = frame.locator("input[type=search],input[type=number]").evaluate_all(
                                    """fields=>fields.map(e=>{
                                        const luminance=color=>color.match(/[\\d.]+/g).slice(0,3)
                                            .map(v=>Number(v)/255)
                                            .map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
                                            .reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
                                        const contrast=(a,b)=>{
                                            const [low,high]=[luminance(a),luminance(b)].sort((a,b)=>a-b);
                                            return (high+.05)/(low+.05);
                                        };
                                        const style=getComputedStyle(e);let parent=e.parentElement;
                                        while(getComputedStyle(parent).backgroundColor==="rgba(0, 0, 0, 0)")
                                            parent=parent.parentElement;
                                        return {id:e.id,visible:!!e.getClientRects().length,
                                            inside:contrast(style.borderTopColor,style.backgroundColor),
                                            outside:contrast(style.borderTopColor,getComputedStyle(parent).backgroundColor)};
                                    })""")
                                self.assertTrue(ratios)
                                for ratio in ratios:
                                    self.assertTrue(ratio["visible"], ratio)
                                    self.assertGreaterEqual(ratio["inside"], 3, ratio)
                                    self.assertGreaterEqual(ratio["outside"], 3, ratio)
                            with self.subTest(view=filename, frame=frame.name, theme=theme, criterion="4.1.3"):
                                state = frame.evaluate(
                                    "({yaw,pitch,center,span,zoom,pan,selected,visible:parts.map(p=>p.visible)})")
                                model = frame.locator("#model").text_content()
                                search, status = frame.locator("#search"), frame.locator("#filterStatus")
                                for query, count in (("no-such-component", 0), ("plate", 1), ("", 1)):
                                    search.fill(query)
                                    self.assertEqual(frame.locator("#components .part:visible").count(), count)
                                    self.assertTrue(status.inner_text().startswith(f"{count} filenames listed."))
                                    self.assertIn("- status:", status.aria_snapshot())
                                    self.assertTrue(search.evaluate("e=>e===document.activeElement"))
                                self.assertEqual(frame.evaluate(
                                    "({yaw,pitch,center,span,zoom,pan,selected,visible:parts.map(p=>p.visible)})"), state)
                                self.assertEqual(frame.locator("#model").text_content(), model)
                                if filename == "viewer.html":
                                    session = context.new_cdp_session(page)
                                    root = session.send("DOM.getDocument")["root"]["nodeId"]
                                    node = session.send("DOM.querySelector",
                                                        {"nodeId": root, "selector": "#filterStatus"})["nodeId"]
                                    ax = session.send("Accessibility.getPartialAXTree",
                                                      {"nodeId": node, "fetchRelatives": False})["nodes"][0]
                                    self.assertEqual(ax["role"]["value"], "status")
                                    properties = {p["name"]: p["value"]["value"] for p in ax["properties"]}
                                    self.assertEqual(properties["live"], "polite")
                                    self.assertTrue(properties["atomic"])
                                    session.detach()
                        if filename == "review.html":
                            self.assertEqual(page.evaluate("cadReview.getState()"), review_state)
                self.assertFalse(errors, errors)
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for theme checks")
    def test_themes_preserve_pending_review_inspection_and_sync_new_frames(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            _, _, _, _, after, last = self.revisions(Path(directory))
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                context = browser.new_context(offline=True, color_scheme="dark",
                                              viewport={"width": 1440, "height": 1000})
                page = context.new_page()
                errors, remote = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: remote.append(request.url)
                        if request.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
                page.goto((after / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view")
                current = page.frame(name="current")
                current.wait_for_function("typeof initialized!=='undefined' && initialized && viewerTheme.current==='dark'")
                page.locator("#show-comparison").check()
                previous = page.frame(name="previous")
                previous.wait_for_function("typeof initialized!=='undefined' && initialized && viewerTheme.current==='dark'")
                self.assertTrue(current.locator(".theme-control").is_hidden())
                page.locator("#top").click()
                click_frame_control(current.get_by_role("button", name="Components", exact=True))
                current.locator("#components button").first.click()
                current.locator("#mesh-inspection > summary").click()
                current.locator("#mesh-inspection-toggle").click()
                point = current.evaluate("""()=>{
                    const p=[72,5,2].map((v,a)=>(v-model.reviewFrame.origin_mm[a])/model.reviewFrame.scale_mm);
                    const [x,y]=inspectionProject(p);return {x,y};
                }""")
                current.locator("#view").click(position=point)
                page.keyboard.press("ArrowRight")
                page.keyboard.press("Enter")
                self.assertEqual(current.evaluate("inspection.points.length"), 2)
                current.locator("#mesh-section > summary").click()
                current.locator("#mesh-section-enabled").check()
                section = current.evaluate("meshSection.segments")
                points = current.evaluate("inspection.points")
                self.assertTrue(section)
                page.locator("#load").set_input_files(last / "review-state.json")
                page.wait_for_function("!!cadReview.getState().pending")
                staged = page.evaluate("cadReview.getState()")
                packet = page.locator("#review-data").text_content()
                theme = page.get_by_label("Theme", exact=True)
                click_frame_control(current.get_by_role("button", name="Components", exact=True))
                self.assertTrue(current.locator("#component-panel").is_hidden())
                for value in ("light", "dark"):
                    theme.select_option(value)
                    for frame in (current, previous):
                        frame.wait_for_function("(value)=>viewerTheme.current===value", arg=value)
                    self.assertEqual(page.evaluate("cadReview.getState()"), staged)
                    self.assertEqual(page.locator("#review-data").text_content(), packet)
                    self.assertEqual(current.evaluate("inspection.points"), points)
                    self.assertEqual(current.evaluate("meshSection.segments"), section)
                    self.assertTrue(current.evaluate("inspection.enabled && meshSection.enabled"))
                    self.assertTrue(current.locator("#component-panel").is_hidden())
                    click_frame_control(current.get_by_role("button", name="Components", exact=True))
                    self.assertTrue(current.locator("#component-panel").is_visible())
                    self.assertEqual(page.evaluate("cadReview.getState()"), staged)
                    self.assertGreater(current.evaluate(
                        "getComputedStyle(document.getElementById('mesh-section-path')).stroke.length"), 0)
                    for width in (1440, 375, 320):
                        page.set_viewport_size({"width": width, "height": 1000})
                        for frame in (page.main_frame, current, previous):
                            self.assertTrue(frame.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                            failures = frame.evaluate("""()=>{
                                const luminance=color=>{
                                    const rgb=color.match(/[\\d.]+/g).slice(0,3).map(Number).map(v=>v/255);
                                    return rgb.map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
                                        .reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
                                };
                                return [...document.body.querySelectorAll("*")]
                                    .filter(e=>e.getClientRects().length&&!e.closest("button:disabled")&&
                                        !["SCRIPT","STYLE"].includes(e.tagName)&&
                                        [...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))
                                    .flatMap(e=>{
                                        const style=getComputedStyle(e);let parent=e,bg="rgba(0, 0, 0, 0)";
                                        while(parent&&bg==="rgba(0, 0, 0, 0)"){
                                            bg=getComputedStyle(parent).backgroundColor;parent=parent.parentElement;}
                                        const [low,high]=[luminance(style.color),luminance(bg)].sort((a,b)=>a-b);
                                        const ratio=(high+.05)/(low+.05);
                                        return ratio>=4.5?[]:[{id:e.id,tag:e.tagName,ratio}];
                                    });
                            }""")
                            self.assertFalse(failures, (value, width, frame.name, failures))
                        self.assertTrue(current.evaluate("""()=>{
                            const model=canvas.getBoundingClientRect();
                            const tray=document.querySelector(".toolbar").getBoundingClientRect();
                            return model.height>=300&&tray.top>=model.bottom;
                        }"""))
                    current.get_by_role("button", name="Components", exact=True).click()
                page.locator("#apply").click()  # Isolated automated fixture, not user acceptance.
                page.wait_for_function("cadReview.getState().revision.id==='widest'")
                for frame in (current, previous):
                    frame.wait_for_function("typeof initialized!=='undefined' && initialized && viewerTheme.current==='dark'")
                self.assertEqual(page.evaluate("cadReview.getState().view"), staged["view"])
                self.assertEqual(theme.input_value(), "dark")
                page.reload()
                page.wait_for_function("cadReview.getState().blocked")
                self.assertEqual(theme.input_value(), "dark")
                page.locator("#load").set_input_files(last / "review-state.json")
                page.locator("#apply").click()
                page.wait_for_function("!cadReview.getState().blocked")
                page.frame(name="current").wait_for_function(
                    "typeof initialized!=='undefined' && initialized && viewerTheme.current==='dark'")
                self.assertEqual(page.evaluate("cadReview.getState().view"), staged["view"])
                self.assertFalse(errors, errors)
                self.assertFalse(remote, remote)
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for accessible review checks")
    def test_single_view_comparison_keyboard_controls_and_narrow_reflow(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            _, _, _, before, after, last = self.revisions(Path(directory))
            packet = json.loads((last / "review-state.json").read_text())
            final_hash = json.loads(packet["payload"])["current"]["snapshot"]["identity"]["brief_sha256"]
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page(viewport={"width": 1600, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto((after / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                current = page.frame(name="current")
                current.wait_for_function("typeof initialized!=='undefined' && initialized")
                self.assertFalse(page.locator("#review-details").evaluate("e=>e.open"))
                self.assertTrue(page.locator("#identity").is_hidden())
                self.assertTrue(page.locator("#comparison-controls").is_hidden())
                self.assertTrue(page.locator("#previous-panel").is_hidden())
                full_width = page.locator("#current").bounding_box()["width"]
                self.assertGreater(full_width, 1500)
                self.assertLessEqual(current.locator("header h1").bounding_box()["height"], 1)
                self.assertTrue(current.locator("#model-details").evaluate("e=>!e.open"))
                self.assertTrue(current.locator("#component-panel").is_hidden())

                canvas = current.locator("#view")
                canvas.focus()
                yaw = current.evaluate("yaw")
                page.keyboard.press("ArrowRight")
                current.wait_for_function("(old)=>yaw>old", arg=yaw)
                page.keyboard.press("Shift+ArrowUp")
                self.assertLess(current.evaluate("pan[1]"), 0)
                page.keyboard.press("+")
                self.assertGreater(current.evaluate("zoom"), 1)
                page.keyboard.press("Tab")
                self.assertFalse(canvas.evaluate("e=>e===document.activeElement"))
                current.locator("#navigation-controls > summary").click()
                current.locator('[data-camera="pan-right"]').click()
                self.assertGreater(current.evaluate("pan[0]"), 0)
                current.get_by_role("button", name="Components", exact=True).click()
                current.locator('#components button').first.click()
                self.assertEqual(current.locator('#components button').first.get_attribute("aria-pressed"), "true")
                page.wait_for_function("cadReview.getState().view.selected==='plate'")
                state = page.evaluate("cadReview.getState()")
                compare = page.locator("#show-comparison")
                compare.focus()
                page.keyboard.press("Space")
                self.assertTrue(compare.is_checked())
                self.assertTrue(page.locator("#previous-panel").is_visible())
                self.assertTrue(page.locator("#front").is_visible())
                self.assertLess(page.locator("#current").bounding_box()["width"], full_width * .55)
                previous = page.frame(name="previous")
                previous.wait_for_function("typeof initialized!=='undefined' && initialized && selected===0")
                self.assertTrue(previous.locator("#component-panel").is_hidden())
                previous.get_by_role("button", name="Components", exact=True).click()
                self.assertEqual(previous.locator('#components button').first.get_attribute("aria-pressed"), "true")
                self.assertIn("plate | Size", previous.locator("#selected").text_content())
                self.assertEqual(page.evaluate("cadReview.getState()"), state)
                compare.focus()
                page.keyboard.press("Space")
                self.assertTrue(page.locator("#previous-panel").is_hidden())
                self.assertEqual(page.evaluate("cadReview.getState()"), state)

                page.evaluate("p=>cadReview.load(p)", packet)
                self.assertTrue(page.locator("#review-details").evaluate("e=>e.open"))
                self.assertTrue(page.locator("#previous-panel").is_hidden())
                page.locator("#apply").click()
                current.wait_for_function("(hash)=>typeof initialized!=='undefined' && initialized && model.reviewIdentity===hash", arg=final_hash)
                self.assertTrue(page.locator("#previous-panel").is_hidden())
                self.assertEqual(page.evaluate("cadReview.getState().view"), state["view"])
                compare.check()
                page.reload()
                page.wait_for_function("cadReview.getState().blocked")
                self.assertTrue(page.locator("#previous-panel").is_hidden())
                page.evaluate("p=>cadReview.load(p)", packet)
                page.locator("#apply").click()
                current = page.frame(name="current")
                current.wait_for_function("(hash)=>typeof initialized!=='undefined' && initialized && model.reviewIdentity===hash", arg=final_hash)
                page.frame(name="previous").wait_for_function("typeof initialized!=='undefined' && initialized")
                for frame in (current, page.frame(name="previous")):
                    self.assertTrue(frame.locator("#component-panel").is_hidden())
                    frame.get_by_role("button", name="Components", exact=True).click()
                self.assertTrue(compare.is_checked())
                self.assertTrue(page.locator("#previous-panel").is_visible())
                current.locator("#mesh-inspection").evaluate("e=>e.open=true")
                current.locator("#mesh-section").evaluate("e=>e.open=true")

                def contrast(foreground, background):
                    def luminance(color):
                        channels = [int(value) / 255 for value in re.findall(r"\d+", color)[:3]]
                        linear = [value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4
                                  for value in channels]
                        return sum(weight * value for weight, value in zip((.2126, .7152, .0722), linear))
                    low, high = sorted((luminance(foreground), luminance(background)))
                    return (high + .05) / (low + .05)

                for frame in (page.main_frame, current, page.frame(name="previous")):
                    colors = frame.evaluate("""()=>[...document.body.querySelectorAll("*")]
                        .filter(e=>e.getClientRects().length && !e.closest("button:disabled") &&
                            [...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()))
                        .map(e=>{
                            const s=getComputedStyle(e);let parent=e,bg="rgba(0, 0, 0, 0)";
                            while(parent&&bg==="rgba(0, 0, 0, 0)"){
                                bg=getComputedStyle(parent).backgroundColor;parent=parent.parentElement;}
                            return {tag:e.tagName,id:e.id,color:s.color,background:bg,
                                large:parseFloat(s.fontSize)>=24||
                                    (parseFloat(s.fontSize)>=18.66&&parseInt(s.fontWeight)>=700)};
                        })""")
                    for color in colors:
                        if color["tag"] in ("SCRIPT", "STYLE"):
                            continue
                        self.assertGreaterEqual(contrast(color["color"], color["background"]),
                                                3 if color["large"] else 4.5, color)
                    for control in frame.locator("button:visible,input[type=checkbox]:visible,summary:visible").all():
                        self.assertGreaterEqual(control.bounding_box()["height"], 24)
                placeholder = current.locator("#search").evaluate(
                    "e=>[getComputedStyle(e,'::placeholder').color,getComputedStyle(e).backgroundColor]")
                self.assertGreaterEqual(contrast(*placeholder), 4.5)

                for width in (1600, 320):
                    page.set_viewport_size({"width": width, "height": 1000})
                    for frame in (page.main_frame, current, page.frame(name="previous")):
                        self.assertTrue(frame.evaluate("document.documentElement.scrollWidth<=innerWidth"),
                                        (width, frame.name, frame.evaluate(
                                            "()=>({width:innerWidth,scroll:document.documentElement.scrollWidth})")))
                        # Exercise the text-spacing override on expanded and collapsed content.
                        frame.add_style_tag(content="*{line-height:1.5!important;letter-spacing:.12em!important;"
                                                   "word-spacing:.16em!important}p{margin-bottom:2em!important}")
                        self.assertTrue(frame.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                    layout = current.evaluate("""()=>{
                        const box=s=>document.querySelector(s).getBoundingClientRect();
                        const model=box(".viewport"),tray=box(".toolbar");
                        return {height:model.height,below:tray.top>=model.bottom};
                    }""")
                    self.assertGreaterEqual(layout["height"], 300)
                    self.assertTrue(layout["below"], layout)
                    compare.uncheck()
                    self.assertTrue(page.locator("#previous-panel").is_hidden())
                    compare.check()
                page.goto((before / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view")
                self.assertTrue(compare.is_disabled())
                self.assertIn("No prior revision", page.locator("#comparison-hint").inner_text())
                self.assertTrue(page.locator("#previous-panel").is_hidden())
                self.assertFalse(errors, errors)
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for review interaction checks")
    def test_review_notes_collapse_without_changing_pending_revision_or_camera(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            root = Path(directory)
            source = brief()
            first = fixture(source)
            first.assumptions = ["Baseline provenance " * 100]
            before = first.export(root / "before")
            revised = advance_revision(source, "next", "Next concept")
            second = fixture(revised)
            second.assumptions = ["Current limitations " * 100]
            after = second.export(root / "after", previous_output=before)
            packet = json.loads((after / "review-state.json").read_text())
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page(viewport={"width": 375, "height": 800})
                page.goto((before / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view")
                current = page.frame(name="current")
                current.wait_for_function("initialized")
                self.assertFalse(current.locator("#assumptions-section").evaluate("e=>e.open"))
                page.evaluate("p=>cadReview.load(p)", packet)
                state = page.evaluate("cadReview.getState()")
                click_frame_control(current.locator("#assumptions-section > summary"))
                current.wait_for_function("document.getElementById('assumptions-section').open")
                self.assertEqual(current.locator("#assumptions").inner_text(), first.assumptions[0].strip())
                self.assertEqual(page.evaluate("cadReview.getState()"), state)
                click_frame_control(current.locator("#assumptions-section > summary"))
                current.wait_for_function("!document.getElementById('assumptions-section').open")
                page.locator("#apply").click()
                current.wait_for_function("typeof initialized!=='undefined' && initialized && model.assumptions[0].startsWith('Current')")
                self.assertFalse(current.locator("#assumptions-section").evaluate("e=>e.open"))
                self.assertEqual(page.evaluate("cadReview.getState().revision.id"), "next")
                self.assertIsNone(page.evaluate("cadReview.getState().pending"))
                self.assertEqual(page.evaluate("cadReview.getState().view"), state["view"])
                click_frame_control(current.locator("#assumptions-section > summary"))
                current.wait_for_function("document.getElementById('assumptions-section').open")
                self.assertEqual(current.locator("#assumptions").inner_text(), second.assumptions[0].strip())
            finally:
                browser.close()

    def test_user_text_cannot_replace_review_template_tokens_or_close_script_payload(self):
        source = brief()
        source["name"] = "__RENDERER__ __BRIDGE__ </script><script>throw Error('not code')</script>"
        with tempfile.TemporaryDirectory() as directory:
            output = fixture(source).export(directory)
            html = (output / "review.html").read_text()
            payload = re.search(r'<script id="review-data" type="application/json">(.*?)</script>', html, re.S)[1]
            self.assertEqual(json.loads(payload), json.loads((output / "review-state.json").read_text()))
            self.assertNotIn("</script><script>throw Error('not code')</script>", payload)
    def revisions(self, root):
        source = brief()
        first = fixture(source)
        before = first.export(root / "before")
        revised = advance_revision(source, "wider", "Correct width",
                                   updates={"width": dict(source["dimensions"]["width"], value=144)})
        after = fixture(revised).export(root / "after", previous_output=before)
        newest = advance_revision(revised, "widest", "Second width correction",
                                  updates={"width": dict(revised["dimensions"]["width"], value=168)})
        last = fixture(newest).export(root / "last", previous_output=after)
        return source, revised, newest, before, after, last

    def test_history_is_source_bound_self_contained_and_same_revision_reexport_is_stable(self):
        with tempfile.TemporaryDirectory() as directory:
            source, revised, _, before, after, _ = self.revisions(Path(directory))
            state = read_packet(after / "review-state.json")
            self.assertEqual(state["previous"]["snapshot"], fixture(source).revision)
            self.assertEqual(state["current"]["snapshot"], fixture(revised).revision)
            self.assertEqual(state["frame"]["bounds_mm"], [[0., 0., 0.], [144., 10., 2.]])
            original = (after / "review.html").read_bytes()
            fixture(revised).export(after)
            self.assertEqual(original, (after / "review.html").read_bytes())
            check_exports(Context(fixture(revised)), after)
            (after / "review-state.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                verify_export(fixture(revised).revision, after)
            self.assertTrue((before / "review.html").is_file())

    def test_incompatible_history_or_mutated_prior_artifact_is_not_silently_adopted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = brief()
            before = fixture(source).export(root / "before")
            unrelated = deepcopy(source)
            unrelated["revision"]["id"] = "unrelated"
            with self.assertRaisesRegex(ValueError, "newer or unrelated"):
                fixture(unrelated).export(root / "bad", previous_output=before)
            revised = advance_revision(source, "next", "Next")
            (before / "review.html").write_text("changed")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                fixture(revised).export(root / "bad", previous_output=before)
            self.assertFalse((root / "bad" / "manifest.json").exists())

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for mesh inspection checks")
    def test_mesh_picking_distance_visibility_and_revision_isolation(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            _, _, _, _, after, last = self.revisions(Path(directory))
            packet = json.loads((last / "review-state.json").read_text())
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                context = browser.new_context(offline=True, has_touch=True,
                                              viewport={"width": 1600, "height": 1100})
                page = context.new_page()
                errors, remote = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: remote.append(request.url)
                        if request.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
                page.goto((after / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                current = page.frame(name="current")
                current.wait_for_function("typeof initialized!=='undefined' && initialized")
                current.get_by_role("button", name="Components", exact=True).click()
                current.locator("#components button").first.click()
                page.evaluate("cadReview.preset('top')")
                current.evaluate("zoom=1.3;pan=[14,8];draw()")
                current.locator("#mesh-inspection > summary").click()
                current.locator("#mesh-inspection-toggle").click()
                self.assertIn("not sourced or nominal", current.locator("#mesh-inspection").inner_text())
                before = page.evaluate("cadReview.getState()")
                current.evaluate("""window.addEventListener("pointerdown",event=>{
                    if(event.target!==canvas)return;
                    const rect=canvas.getBoundingClientRect();
                    window.testMeshPointer=[event.clientX-rect.left,event.clientY-rect.top];
                },true)""")

                def click_world(x, y, touch=False):
                    # Intersect the actual pointer ray analytically with the known z=2 plate face.
                    canvas = current.locator("canvas")
                    canvas.scroll_into_view_if_needed()
                    position = current.evaluate("""([x,y])=>{
                        const f=model.reviewFrame,scale=Math.min(canvas.clientWidth,canvas.clientHeight)/span*zoom;
                        const q=[x,y,2].map((v,i)=>(v-f.origin_mm[i])/f.scale_mm-center[i]);
                        const along=q[0]*Math.sin(yaw)+q[1]*Math.cos(yaw);
                        return {x:canvas.clientWidth/2+(q[0]*Math.cos(yaw)-q[1]*Math.sin(yaw))*scale+pan[0],
                                y:canvas.clientHeight/2-(q[2]*Math.cos(pitch)-along*Math.sin(pitch))*scale+pan[1]};
                    }""", [x, y])
                    if touch:
                        canvas.tap(position=position)
                    else:
                        canvas.click(position=position)
                    return current.evaluate("""()=>{
                        const [x,y]=window.testMeshPointer,f=model.reviewFrame;
                        const scale=Math.min(canvas.clientWidth,canvas.clientHeight)/span*zoom;
                        const u=(x-canvas.clientWidth/2-pan[0])/scale;
                        const up=-(y-canvas.clientHeight/2-pan[1])/scale;
                        const z=(2-f.origin_mm[2])/f.scale_mm-center[2];
                        const along=(z*Math.cos(pitch)-up)/Math.sin(pitch);
                        return [u*Math.cos(yaw)+along*Math.sin(yaw),
                                -u*Math.sin(yaw)+along*Math.cos(yaw),z]
                                .map((v,i)=>(v+center[i])*f.scale_mm+f.origin_mm[i]);
                    }""")

                expected_a = click_world(24, 3, touch=True)
                a = current.evaluate("inspection.points[0].world")
                for actual, expected in zip(a, expected_a):
                    self.assertAlmostEqual(actual, expected, delta=1e-4)
                expected_b = click_world(48, 7)
                b = current.evaluate("inspection.points[1].world")
                for actual, expected in zip(b, expected_b):
                    self.assertAlmostEqual(actual, expected, delta=1e-4)
                text = current.locator("#mesh-inspection-result").inner_text()
                distance = float(re.search(r": ([\d.e+-]+) mm", text)[1])
                self.assertAlmostEqual(distance, sum((b-a)**2 for a, b in zip(expected_a, expected_b))**.5,
                                       delta=1e-4)
                self.assertEqual(page.evaluate("cadReview.getState()"), before)

                points = current.evaluate("inspection.points")
                marker = current.locator("#mesh-inspection-a").get_attribute("transform")
                page.set_viewport_size({"width": 1100, "height": 1100})
                current.wait_for_function(
                    "document.querySelector('.mesh-inspection-overlay').viewBox.baseVal.width===canvas.clientWidth")
                self.assertNotEqual(current.locator("#mesh-inspection-a").get_attribute("transform"), marker)
                self.assertEqual(current.evaluate("inspection.points"), points)
                self.assertEqual(page.evaluate("cadReview.getState()"), before)
                current.locator("canvas").click(position={"x": 5, "y": 5})
                self.assertIn("No visible mesh", current.locator("#mesh-inspection-result").inner_text())
                self.assertEqual(current.evaluate("inspection.points"), points)
                current.locator("#components input").first.uncheck()
                self.assertIn("component hidden", current.locator("#mesh-inspection-points").inner_text())
                self.assertEqual(current.locator("#mesh-inspection-a").get_attribute("visibility"), "hidden")
                click_world(24, 3)
                self.assertEqual(current.evaluate("inspection.points"), points)
                current.locator("#components input").first.check()

                page.locator("#show-comparison").check()
                previous = page.frame(name="previous")
                previous.wait_for_function("typeof initialized!=='undefined' && initialized")
                self.assertEqual(previous.evaluate("inspection.points"), [])
                page.locator("#show-comparison").uncheck()
                self.assertEqual(current.evaluate("inspection.points"), points)
                self.assertEqual(page.evaluate("p=>cadReview.load(p)", packet)["status"], "pending")
                self.assertEqual(current.evaluate("inspection.points"), points)
                self.assertEqual(page.evaluate("cadReview.getState().revision.id"), "wider")
                self.assertEqual(page.evaluate("cadReview.getState().view"), before["view"])

                canvas = current.locator("canvas")
                canvas.focus()
                cursor = current.evaluate("inspection.cursor")
                page.keyboard.press("ArrowRight")
                self.assertEqual(current.evaluate("inspection.cursor[0]"), cursor[0]+10)
                self.assertEqual(page.evaluate("cadReview.getState().view"), before["view"])
                click_world(24, 3)
                self.assertEqual(current.evaluate("inspection.points.length"), 1)
                page.keyboard.press("Enter")
                self.assertEqual(current.evaluate("inspection.points.length"), 2)
                self.assertIn("0.000000 mm", current.locator("#mesh-inspection-result").inner_text())

                box = canvas.bounding_box()
                page.mouse.move(box["x"]+50, box["y"]+50)
                page.mouse.down()
                page.wait_for_function("cadReview.getState().interacting.length>0")
                self.assertEqual(page.evaluate("cadReview.apply()")["status"], "interaction_active")
                page.mouse.move(box["x"]+80, box["y"]+80)
                page.mouse.up()
                page.wait_for_function("cadReview.getState().interacting.length===0")
                self.assertEqual(current.evaluate("inspection.points.length"), 2)
                self.assertEqual(page.evaluate("cadReview.getState().view"), before["view"])
                page.keyboard.press("Escape")
                self.assertEqual(current.locator("#mesh-inspection-toggle").get_attribute("aria-pressed"), "false")
                current.locator("#mesh-inspection-clear").click()
                self.assertEqual(current.evaluate("inspection.points"), [])
                self.assertEqual(page.evaluate("cadReview.getState().view"), before["view"])
                canvas.focus()
                page.keyboard.press("ArrowRight")
                page.wait_for_function("(yaw)=>cadReview.getState().view.camera.yaw!==yaw",
                                       arg=before["view"]["camera"]["yaw"])

                page.evaluate("cadReview.preset('iso')")
                current.locator("#mesh-inspection-toggle").click()
                expected = click_world(60, 5)
                self.assertEqual(current.evaluate("inspection.points.length"), 1)
                for actual, value in zip(current.evaluate("inspection.points[0].world"), expected):
                    self.assertAlmostEqual(actual, value, delta=1e-4)
                current.locator("#mesh-inspection-pick").click()
                self.assertEqual(current.evaluate("inspection.points.length"), 2)
                applied_view = page.evaluate("cadReview.getState().view")
                page.locator("#apply").click()
                current.wait_for_function("typeof initialized!=='undefined' && initialized && model.reviewIdentity!=="+json.dumps(
                    before["revision"]["brief_sha256"]))
                self.assertEqual(current.evaluate("inspection.points"), [])
                self.assertFalse(current.evaluate("inspection.enabled"))
                self.assertEqual(page.evaluate("cadReview.getState().view"), applied_view)
                self.assertIsNone(page.evaluate("cadReview.getState().pending"))
                self.assertFalse(errors, errors)
                self.assertFalse(remote, remote)
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for mesh section checks")
    def test_mesh_sections_axis_planes_empty_coplanar_and_pending_state(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            _, _, _, _, after, last = self.revisions(Path(directory))
            packet = json.loads((last / "review-state.json").read_text())
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                context = browser.new_context(offline=True, viewport={"width": 1400, "height": 1100})
                page = context.new_page()
                errors, remote = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: remote.append(request.url)
                        if request.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
                page.goto((after / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                current = page.frame(name="current")
                current.wait_for_function("typeof initialized!=='undefined' && initialized")
                current.get_by_role("button", name="Components", exact=True).click()
                current.locator("#components button").first.click()
                before = page.evaluate("cadReview.getState()")
                mesh = current.evaluate("model.parts.map(p=>p.vertices)")
                current.locator("#mesh-inspection > summary").click()
                current.locator("#mesh-section > summary").click()
                current.locator("#mesh-section-enabled").check()

                def world_lines():
                    return current.evaluate("""meshSection.segments.map(pair=>pair.map(
                        p=>p.map((v,i)=>v*model.reviewFrame.scale_mm+model.reviewFrame.origin_mm[i])))""")

                lines = world_lines()
                initial_lines = lines
                self.assertTrue(lines)
                points = [p for pair in lines for p in pair]
                for axis, low, high in ((0, 0, 144), (1, 0, 10), (2, 1, 1)):
                    self.assertAlmostEqual(min(p[axis] for p in points), low, delta=1e-4)
                    self.assertAlmostEqual(max(p[axis] for p in points), high, delta=1e-4)
                self.assertTrue(current.locator("#mesh-section-path").get_attribute("d"))
                self.assertTrue(current.locator("#mesh-section-overlay").get_attribute("d"))
                self.assertIn("X range", current.locator("#mesh-section-stats").inner_text())
                self.assertIn("not a cut solid or sourced", current.locator("#mesh-section").inner_text())
                self.assertEqual(page.evaluate("cadReview.getState()"), before)
                self.assertEqual(current.evaluate("model.parts.map(p=>p.vertices)"), mesh)

                current.locator("#mesh-section-axis").select_option("0")
                lines = world_lines()
                points = [p for pair in lines for p in pair]
                for axis, low, high in ((0, 72, 72), (1, 0, 10), (2, 0, 2)):
                    self.assertAlmostEqual(min(p[axis] for p in points), low, delta=1e-4)
                    self.assertAlmostEqual(max(p[axis] for p in points), high, delta=1e-4)
                current.locator("#mesh-section-axis").select_option("1")
                points = [p for pair in world_lines() for p in pair]
                self.assertTrue(points)
                self.assertTrue(all(abs(p[1]-5) < 1e-4 for p in points))

                current.locator("#mesh-section-axis").select_option("2")
                current.locator("#mesh-section-offset").fill("2")
                current.locator("#mesh-section-update").click()
                self.assertTrue(world_lines())
                self.assertIn("2 coplanar triangles omitted", current.locator("#mesh-section-stats").inner_text())
                self.assertTrue(all(abs(p[2]-2) < 1e-4 for pair in world_lines() for p in pair))
                retained = world_lines()
                current.locator("#mesh-section-offset").fill("")
                current.locator("#mesh-section-update").click()
                self.assertIn("finite world offset", current.locator("#mesh-section-error").inner_text())
                self.assertEqual(world_lines(), retained)
                current.locator("#mesh-section-offset").fill("20")
                current.locator("#mesh-section-update").click()
                self.assertEqual(world_lines(), [])
                self.assertEqual(current.locator("#mesh-section-path").get_attribute("d"), "")
                self.assertIn("No line intersection", current.locator("#mesh-section-stats").inner_text())

                current.locator("#mesh-section-offset").fill("1")
                current.locator("#mesh-section-update").click()
                self.assertTrue(world_lines())
                current.locator("#components input").first.uncheck()
                self.assertEqual(world_lines(), [])
                current.locator("#components input").first.check()
                self.assertEqual(world_lines(), initial_lines)
                self.assertTrue(world_lines())
                self.assertEqual(page.evaluate("cadReview.getState()"), before)

                page.locator("#show-comparison").check()
                previous = page.frame(name="previous")
                previous.wait_for_function("typeof initialized!=='undefined' && initialized")
                self.assertFalse(previous.evaluate("meshSection.enabled"))
                page.locator("#show-comparison").uncheck()
                self.assertTrue(current.evaluate("meshSection.enabled"))
                retained = world_lines()
                page.evaluate("p=>cadReview.load(p)", packet)
                self.assertEqual(world_lines(), retained)
                self.assertEqual(page.evaluate("cadReview.getState().view"), before["view"])
                page.locator("#apply").click()
                current.wait_for_function("typeof initialized!=='undefined' && initialized && model.reviewIdentity!=="+json.dumps(
                    before["revision"]["brief_sha256"]))
                self.assertFalse(current.evaluate("meshSection.enabled"))
                self.assertEqual(current.evaluate("meshSection.segments"), [])
                self.assertEqual(page.evaluate("cadReview.getState().view"), before["view"])
                self.assertFalse(errors, errors)
                self.assertFalse(remote, remote)
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for mesh highlighting checks")
    def test_approximate_highlights_unchanged_changed_remeshed_and_renamed(self):
        from playwright.sync_api import sync_playwright
        from cadkit.review import write_review

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            root = Path(directory)
            _, revised, _, before, after, last = self.revisions(root)
            unchanged_brief = advance_revision(revised, "same-mesh", "Revision without geometry edits")
            unchanged = fixture(unchanged_brief).export(root / "unchanged", previous_output=after)
            remeshed_brief = advance_revision(revised, "remeshed", "Same shape, different triangulation")
            assembly = fixture(remeshed_brief)
            manifest = json.loads((after / "manifest.json").read_text())
            mesh = assembly.meshes()[1]["plate"]
            remeshed = root / "remeshed"
            remeshed.mkdir()
            write_review(assembly.revision, {"plate": mesh.subdivide()}, manifest, remeshed, after)
            renamed_brief = advance_revision(revised, "renamed", "Same shape, renamed mesh instance")
            renamed_assembly = fixture(renamed_brief)
            renamed_manifest = deepcopy(manifest)
            renamed_manifest["instances"][0]["id"] = "renamed-plate"
            renamed = root / "renamed"
            renamed.mkdir()
            write_review(renamed_assembly.revision, {"renamed-plate": mesh},
                         renamed_manifest, renamed, after)
            reordered_mesh = mesh.copy()
            reordered_mesh.faces = reordered_mesh.faces[::-1][:, [1, 2, 0]]
            small_motion = mesh.copy()
            small_motion.apply_translation([144*2**-22, 0, 0])
            comparison_cases = []
            for name, visual_mesh in (("reordered", reordered_mesh), ("below-tolerance", small_motion)):
                source = advance_revision(revised, name, "Visual comparison precision fixture")
                output = root / name
                output.mkdir()
                write_review(fixture(source).revision, {"plate": visual_mesh}, manifest, output, after)
                comparison_cases.append((name, output, False))
            packet = json.loads((last / "review-state.json").read_text())
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                context = browser.new_context(offline=True, viewport={"width": 1500, "height": 1100})
                errors, remote = [], []
                context.on("page", lambda page: page.on("pageerror", lambda error: errors.append(str(error))))
                context.on("request", lambda request: remote.append(request.url)
                           if request.url.startswith(("http:", "https:", "ws:", "wss:")) else None)

                def raster(frame):
                    return frame.evaluate("""()=>{
                        draw();const b=new Uint8Array(canvas.width*canvas.height*4);
                        gl.readPixels(0,0,canvas.width,canvas.height,gl.RGBA,gl.UNSIGNED_BYTE,b);
                        let hash=2166136261;
                        for(const v of b)hash=Math.imul(hash^v,16777619)>>>0;
                        return hash;
                    }""")

                cases = [("unchanged", unchanged, False), ("changed", after, True),
                         ("remeshed", remeshed, True), ("renamed", renamed, True), *comparison_cases]
                for name, output, differs in cases:
                    with self.subTest(case=name):
                        page = context.new_page()
                        page.goto((output / "review.html").as_uri())
                        page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                        current = page.frame(name="current")
                        current.wait_for_function("typeof initialized!=='undefined' && initialized")
                        current.get_by_role("button", name="Components", exact=True).click()
                        current.locator("#components button").first.click()
                        state = page.evaluate("cadReview.getState()")
                        pixels = raster(current)
                        self.assertIsNone(page.evaluate("meshDifference.result"))
                        page.locator("#mesh-difference > summary").click()
                        page.locator("#mesh-difference-enabled").check()
                        current.wait_for_function("meshHighlight!==null")
                        counts = page.evaluate(
                            "[meshDifference.result.current.count,meshDifference.result.previous.count]")
                        self.assertEqual(all(count > 0 for count in counts), differs)
                        if not differs:
                            self.assertEqual(counts, [0, 0])
                            self.assertEqual(raster(current), pixels)
                        else:
                            self.assertNotEqual(raster(current), pixels)
                        self.assertIn("Remeshing or component-ID changes",
                                      page.locator("#mesh-difference").inner_text())
                        self.assertIn("tolerance", page.locator("#mesh-difference-status").inner_text())
                        self.assertEqual(page.evaluate("cadReview.getState()"), state)
                        current.locator("#components input").first.uncheck()
                        hidden_pixels = raster(current)
                        page.locator("#mesh-difference-enabled").uncheck()
                        current.wait_for_function("meshHighlight===null")
                        self.assertEqual(raster(current), hidden_pixels)
                        visible_name = "renamed-plate" if name == "renamed" else "plate"
                        self.assertFalse(page.evaluate(
                            "(name)=>cadReview.getState().view.visibility[name]", visible_name))
                        current.locator("#components input").first.check()
                        self.assertEqual(raster(current), pixels)
                        page.locator("#mesh-difference-enabled").check()
                        current.wait_for_function("meshHighlight!==null")
                        result = page.evaluate("meshDifference.result")
                        page.locator("#show-comparison").check()
                        previous = page.frame(name="previous")
                        previous.wait_for_function("typeof meshHighlight!=='undefined' && meshHighlight!==null")
                        page.locator("#show-comparison").uncheck()
                        self.assertEqual(page.evaluate("meshDifference.result"), result)
                        if name == "changed":
                            page.evaluate("p=>cadReview.load(p)", packet)
                            self.assertEqual(page.evaluate("meshDifference.result"), result)
                            self.assertTrue(page.locator("#mesh-difference-enabled").is_checked())
                            self.assertEqual(page.evaluate("cadReview.getState().view"), state["view"])
                            page.locator("#apply").click()
                            current.wait_for_function("typeof initialized!=='undefined' && initialized && model.reviewIdentity!=="+json.dumps(
                                state["revision"]["brief_sha256"]))
                            self.assertIsNone(page.evaluate("meshDifference.result"))
                            self.assertFalse(page.locator("#mesh-difference-enabled").is_checked())
                            self.assertIsNone(current.evaluate("meshHighlight"))
                            self.assertEqual(page.evaluate("cadReview.getState().view"), state["view"])
                        page.close()
                page = context.new_page()
                page.goto((before / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                page.locator("#mesh-difference > summary").click()
                self.assertTrue(page.locator("#mesh-difference-enabled").is_disabled())
                self.assertFalse(errors, errors)
                self.assertFalse(remote, remote)
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for review raster/interaction checks")
    def test_blocked_reload_rejects_intermediate_packet_and_recovers_to_last_seen_or_newer(self):
        from playwright.sync_api import Error, sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            root = Path(directory)
            _, revised, newest, before, after, last = self.revisions(root)
            next_brief = advance_revision(newest, "fourth", "Next review")
            fourth = fixture(next_brief).export(root / "fourth", previous_output=last)
            conflict = deepcopy(newest)
            conflict["dimensions"]["width"]["value"] += 1
            conflicting = fixture(conflict).export(root / "conflicting", previous_output=after)
            branch = fixture(advance_revision(revised, "other-branch", "Divergent branch")).export(
                root / "branch", previous_output=after)
            packets = {name: json.loads((output / "review-state.json").read_text())
                       for name, output in (("B", after), ("C", last), ("D", fourth),
                                            ("conflict", conflicting), ("branch", branch))}
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page()
                page.goto((before / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                page.evaluate("p=>cadReview.load(p)", packets["C"])
                self.assertEqual(page.evaluate("cadReview.apply()")["status"], "applied")
                page.reload()
                page.wait_for_function("cadReview.getState().blocked")
                for rejected in ("B", "conflict", "branch"):
                    with self.subTest(rejected=rejected), self.assertRaises(Error):
                        page.evaluate("p=>cadReview.load(p)", packets[rejected])
                self.assertTrue(page.evaluate("cadReview.getState().blocked"))
                self.assertIsNone(page.evaluate("cadReview.getState().pending"))
                self.assertEqual(page.frame(name="current").locator("canvas").count(), 0)
                self.assertEqual(page.evaluate("p=>cadReview.load(p)", packets["C"])["status"], "pending")
                self.assertEqual(page.evaluate("cadReview.apply()")["status"], "applied")
                self.assertEqual(page.evaluate("cadReview.getState().revision.id"), "widest")
                page.reload()
                page.wait_for_function("cadReview.getState().blocked")
                page.evaluate("p=>cadReview.load(p)", packets["D"])
                self.assertEqual(page.evaluate("cadReview.apply()")["status"], "applied")
                self.assertEqual(page.evaluate("cadReview.getState().revision.id"), "fourth")
            finally:
                browser.close()

    @unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER for review raster/interaction checks")
    def test_offline_review_fixed_frame_user_state_pending_updates_and_stale_reload(self):
        from playwright.sync_api import Error, sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            _, _, _, _, after, last = self.revisions(Path(directory))
            packet = json.loads((last / "review-state.json").read_text())
            browser = pw.chromium.launch(executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                                        args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page(viewport={"width": 1600, "height": 1000})
                errors, remote = [], []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("request", lambda r: remote.append(r.url) if r.url.startswith(("http:", "https:")) else None)
                page.goto((after / "review.html").as_uri())
                page.wait_for_function("cadReview.getState().view && !cadReview.getState().blocked")
                page.locator("#show-comparison").check()
                current, previous = page.frame(name="current"), page.frame(name="previous")
                for frame in (current, previous):
                    frame.wait_for_function("typeof initialized!=='undefined' && initialized")
                    pixels = frame.evaluate("""()=>{
                        draw();const b=new Uint8Array(canvas.width*canvas.height*4);
                        gl.readPixels(0,0,canvas.width,canvas.height,gl.RGBA,gl.UNSIGNED_BYTE,b);
                        let count=0;for(let i=0;i<b.length;i+=4)if(Math.max(b[i],b[i+1],b[i+2])-Math.min(b[i],b[i+1],b[i+2])>45)count++;
                        return count;}""")
                    self.assertGreater(pixels, 100)
                self.assertEqual(current.evaluate("center"), previous.evaluate("center"))
                self.assertEqual(current.evaluate("span"), previous.evaluate("span"))
                self.assertEqual(current.evaluate("parts[0].bounds[0][0]"), previous.evaluate("parts[0].bounds[0][0]"))
                for defect in ("frame", "lineage"):
                    data = json.loads(packet["payload"])
                    if defect == "frame":
                        data["frame"]["origin_mm"][0] += 20
                    else:
                        data["previous"] = data["current"]
                    payload = json.dumps(data)
                    inconsistent = dict(packet, payload=payload,
                                        sha256=hashlib.sha256(payload.encode()).hexdigest())
                    with self.assertRaises(Error):
                        page.evaluate("p=>cadReview.load(p)", inconsistent)
                    self.assertIn("wider", page.locator("#identity").text_content())
                click_frame_control(current.get_by_role("button", name="Components", exact=True))
                current.locator("#components input").first.hover()
                current.locator("#components input").first.uncheck()
                previous.wait_for_function("parts[0].visible===false")
                current.evaluate("yaw+=.2;zoom=1.3;pan=[14,8];draw()")
                page.wait_for_function("cadReview.getState().view.camera.zoom===1.3")
                before = page.evaluate("cadReview.getState().view")
                current.evaluate("pointers.set(1,{x:0,y:0,pan:false,orbit:true});draw()")
                page.wait_for_function("cadReview.getState().interacting.length>0")
                self.assertEqual(page.evaluate("p=>cadReview.load(p)", packet)["status"], "pending")
                self.assertEqual(page.evaluate("cadReview.apply()")["status"], "interaction_active")
                self.assertIn("wider", page.locator("#identity").inner_text())
                current.evaluate("pointers.clear();draw()")
                page.wait_for_function("cadReview.getState().interacting.length===0")
                self.assertEqual(page.evaluate("cadReview.apply()")["status"], "applied")
                current.wait_for_function("typeof initialized!=='undefined' && initialized && model.reviewIdentity===JSON.parse(document.getElementById('model').textContent).reviewIdentity")
                page.wait_for_function("cadReview.getState().revision.id==='widest'")
                self.assertEqual(page.evaluate("cadReview.getState().view.camera"), before["camera"])
                self.assertFalse(page.evaluate("cadReview.getState().view.visibility.plate"))
                bad = dict(packet, sha256="0"*64)
                with self.assertRaises(Error):
                    page.evaluate("p=>cadReview.load(p)", bad)
                self.assertIn("rejected", page.locator("#message").inner_text())
                page.reload()
                page.wait_for_function("cadReview.getState().blocked")
                self.assertIn("Blocked stale", page.locator("#identity").text_content())
                page.evaluate("cadReview.preset('front')")
                page.reload()
                page.wait_for_function("cadReview.getState().blocked")
                self.assertEqual(page.frame(name="current").locator("canvas").count(), 0)
                self.assertFalse(errors, errors)
                self.assertFalse(remote, remote)
            finally:
                browser.close()
