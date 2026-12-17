"""Optional browser checks: set CADKIT_BROWSER to an Edge/Chrome executable."""

import os
from pathlib import Path
import tempfile
import unittest

from example import build
from cadkit import Assembly, Instance, Part
from cadkit.geometry import box
from cadkit.validation import check_browser, rendered_pixels


@unittest.skipUnless(os.environ.get("CADKIT_BROWSER"), "Set CADKIT_BROWSER and install playwright for browser checks")
class BrowserTests(unittest.TestCase):
    def test_pointer_contacts_pinch_cleanup_and_existing_navigation(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            path = build().export(directory) / "viewer.html"
            browser = pw.chromium.launch(
                executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(path.as_uri())
                page.wait_for_function("document.getElementById('status').textContent.startsWith('6 / 6')")
                # Synthetic contacts cannot obtain native capture; exercise the real handlers.
                page.evaluate("""()=>{
                    canvas.setPointerCapture=()=>{};
                    window.pointer=(type,id,x=0,y=0,extra={})=>canvas.dispatchEvent(new PointerEvent(
                        type,{pointerId:id,clientX:x,clientY:y,button:0,pointerType:"touch",...extra}));
                    window.camera=()=>({yaw,pitch,center,span,pan:[...pan]});
                }""")
                camera = page.evaluate("camera()")
                page.evaluate("""()=>{
                    pointer("pointerdown",1,100,100);pointer("pointerdown",2,200,100);
                    pointer("pointermove",2,300,100);
                }""")
                page.wait_for_function("zoom===2")
                self.assertEqual(page.evaluate("zoom"), 2)
                self.assertEqual(page.evaluate("camera()"), camera)
                page.evaluate('pointer("pointermove",99,600,500);pointer("pointercancel",99)')
                self.assertEqual(page.evaluate("pointers.size"), 2)
                self.assertEqual(page.evaluate("camera()"), camera)
                for ending in ("pointerup", "pointercancel", "lostpointercapture"):
                    with self.subTest(ending=ending):
                        page.evaluate("""()=>{
                            pointers.clear();zoom=1;
                            pointer("pointerdown",1,100,100);pointer("pointerdown",2,200,100);
                            pointer("pointermove",2,300,100);
                        }""")
                        page.wait_for_function("zoom===2")
                        before = page.evaluate("yaw")
                        page.evaluate("(ending)=>{pointer(ending,2);pointer('pointermove',1,110,100)}", ending)
                        self.assertAlmostEqual(page.evaluate("yaw"), before + .08)
                        self.assertEqual(page.evaluate("zoom"), 2)
                        page.evaluate('pointer("pointerup",1)')
                        self.assertEqual(page.evaluate("pointers.size"), 0)
                page.evaluate("""()=>{
                    zoom=1;pointer("pointerdown",1,100,100);pointer("pointerdown",2,100,100);
                    pointer("pointermove",2,200,100);pointer("pointerdown",3,300,100);
                    pointer("pointermove",3,700,400);
                }""")
                page.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                self.assertEqual(page.evaluate("zoom"), 1)
                page.evaluate('pointer("pointermove",2,10000000,100)')
                page.wait_for_function("zoom===500")
                self.assertEqual(page.evaluate("zoom"), 500)
                page.evaluate('pointer("pointermove",2,100.001,100)')
                page.wait_for_function("zoom===.02")
                self.assertEqual(page.evaluate("zoom"), .02)
                page.evaluate('pointer("pointercancel",1);pointer("pointercancel",2);pointer("pointercancel",3)')
                page.evaluate('pointer("pointerdown",1,100,100,{button:2});pointer("pointermove",1,120,130)')
                self.assertEqual(page.evaluate("pan"), [20, 30])
                page.evaluate('window.dispatchEvent(new Event("blur"))')
                self.assertEqual(page.evaluate("pointers.size"), 0)
                camera = page.evaluate("camera()")
                page.evaluate('pointer("pointermove",1,500,500)')
                self.assertEqual(page.evaluate("camera()"), camera)
                self.assertFalse(errors, errors)
            finally:
                browser.close()

    def test_two_finger_pan_rejects_zoom_wobble_and_rebases_contact_changes(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            path = build().export(directory) / "viewer.html"
            browser = pw.chromium.launch(
                executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                page = browser.new_page()
                page.goto(path.as_uri())
                page.wait_for_function("typeof pointers!=='undefined'")
                page.evaluate("""()=>{
                    canvas.setPointerCapture=()=>{};
                    window.pointer=(type,id,x=0,y=0)=>canvas.dispatchEvent(new PointerEvent(type,
                        {pointerId:id,clientX:x,clientY:y,button:0,pointerType:"touch"}));
                    window.settle=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
                }""")
                camera = page.evaluate("({yaw,pitch,center,span,zoom})")
                page.evaluate("""()=>{
                    pointer("pointerdown",1,100,100);pointer("pointerdown",2,200,100);
                    pointer("pointermove",1,102,101);pointer("pointermove",2,202,101);
                    return settle();
                }""")
                self.assertEqual(page.evaluate("pan"), [0, 0])
                page.evaluate("""()=>{
                    pointer("pointermove",1,130,120);
                    return new Promise(resolve=>requestAnimationFrame(()=>{
                        pointer("pointermove",2,230,120);resolve();
                    }));
                }""")
                page.evaluate("""()=>{
                    return settle();
                }""")
                self.assertEqual(page.evaluate("pan"), [30, 20])
                page.evaluate("""()=>{
                    pointer("pointermove",1,140,130);pointer("pointermove",2,242,131);
                    pointer("pointerdown",3,400,400);pointer("pointermove",3,900,900);
                    return settle();
                }""")
                self.assertEqual(page.evaluate("pan"), [41, 30.5])
                self.assertEqual(page.evaluate("({yaw,pitch,center,span,zoom})"), camera)
                page.evaluate('pointer("pointerup",2,242,131)')
                before = page.evaluate("({pan:[...pan],zoom})")
                page.evaluate('pointer("pointermove",3,900,900);settle()')
                self.assertEqual(page.evaluate("({pan:[...pan],zoom})"), before)
                page.evaluate("""()=>{
                    pointer("pointermove",1,150,140);pointer("pointermove",3,910,910);
                    return settle();
                }""")
                self.assertEqual(page.evaluate("pan"), [51, 40.5])
                page.evaluate("""()=>{
                    pointer("pointermove",1,200,200);
                    window.dispatchEvent(new Event("blur"));return settle();
                }""")
                self.assertEqual(page.evaluate("pan"), [51, 40.5])
                self.assertEqual(page.evaluate("pointers.size"), 0)
            finally:
                browser.close()

    def test_components_disclosure_preserves_state_and_keyboard_access(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            path = build().export(directory) / "viewer.html"
            browser = pw.chromium.launch(
                executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                context = browser.new_context(offline=True)
                errors, remote = [], []
                context.on("request", lambda request: remote.append(request.url)
                           if request.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
                for theme in ("light", "dark"):
                    for width in (1440, 375, 320):
                        with self.subTest(theme=theme, width=width):
                            page = context.new_page()
                            page.set_viewport_size({"width": width, "height": 900})
                            page.on("pageerror", lambda error: errors.append(str(error)))
                            page.goto(path.as_uri())
                            page.wait_for_function(
                                "document.getElementById('status').textContent.startsWith('6 / 6')")
                            page.get_by_label("Theme", exact=True).select_option(theme)
                            toggle = page.get_by_role("button", name="Components", exact=True)
                            panel = page.get_by_role("complementary", name="Components")
                            self.assertEqual(toggle.get_attribute("aria-controls"), "component-panel")
                            self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
                            self.assertTrue(page.locator("#component-panel").is_hidden())
                            self.assertEqual(page.get_by_role("searchbox").count(), 0)
                            closed_width = page.locator("#view").bounding_box()["width"]
                            camera = page.evaluate("({yaw,pitch,center,span,zoom,pan})")
                            geometry = page.locator("#model").text_content()
                            toggle.focus()
                            page.keyboard.press("Space")
                            self.assertEqual(toggle.get_attribute("aria-expanded"), "true")
                            self.assertTrue(panel.is_visible())
                            self.assertEqual(page.evaluate("({yaw,pitch,center,span,zoom,pan})"), camera)
                            page.keyboard.press("Tab")
                            self.assertTrue(page.locator("#search").evaluate("e=>e===document.activeElement"))
                            layout = page.evaluate("""()=>{
                                const box=s=>document.querySelector(s).getBoundingClientRect();
                                const model=box(".viewport"),tray=box(".toolbar"),panel=box("aside"),
                                    toggle=box("#toggle-components"),fit=box("#fit");
                                return {separate:panel.left>=model.right||panel.top>=tray.bottom,
                                    fits:document.documentElement.scrollWidth<=innerWidth,
                                    rightOfViews:toggle.left>=fit.right||toggle.top>=fit.bottom};
                            }""")
                            self.assertTrue(all(layout.values()), layout)
                            if width > 850:
                                self.assertLess(page.locator("#view").bounding_box()["width"], closed_width)
                            page.locator("#search").fill("standoff_2")
                            self.assertEqual(page.locator("#components .part:visible").count(), 1)
                            page.locator("#components .part:visible button").click()
                            page.locator("#isolate").click()
                            page.locator("#focus").click()
                            self.assertTrue(page.locator("#status").inner_text().startswith("1 / 6"))
                            page.locator("#components .part:visible input").uncheck()
                            state = page.evaluate(
                                "({yaw,pitch,center,span,zoom,pan,selected,visible:parts.map(p=>p.visible)})")
                            page.keyboard.press("Escape")
                            self.assertTrue(page.locator("#component-panel").is_hidden())
                            self.assertTrue(toggle.evaluate("e=>e===document.activeElement"))
                            page.keyboard.press("Enter")
                            self.assertEqual(page.locator("#search").input_value(), "standoff_2")
                            self.assertEqual(page.evaluate(
                                "({yaw,pitch,center,span,zoom,pan,selected,visible:parts.map(p=>p.visible)})"), state)
                            self.assertEqual(page.locator("#components .part:visible button").get_attribute(
                                "aria-pressed"), "true")
                            self.assertFalse(page.locator("#components .part:visible input").is_checked())
                            page.get_by_label("Theme", exact=True).select_option(
                                "dark" if theme == "light" else "light")
                            self.assertTrue(panel.is_visible())
                            page.locator("#showAll").click()
                            self.assertTrue(page.locator("#status").inner_text().startswith("6 / 6"))
                            page.locator("#hideAll").click()
                            self.assertTrue(page.locator("#status").inner_text().startswith("0 / 6"))
                            page.locator("#showAll").click()
                            toggle.click()
                            self.assertTrue(page.locator("#component-panel").is_hidden())
                            self.assertEqual(page.locator("#model").text_content(), geometry)
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                            page.close()
                self.assertFalse(errors, errors)
                self.assertFalse(remote, remote)
            finally:
                browser.close()

    def test_theme_system_preference_local_choice_and_unavailable_storage(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
            path = build().export(directory) / "viewer.html"
            browser = pw.chromium.launch(
                executable_path=os.environ["CADKIT_BROWSER"], headless=True,
                args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            try:
                context = browser.new_context(offline=True, color_scheme="dark")
                page = context.new_page()
                errors, remote = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: remote.append(request.url)
                        if request.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
                page.goto(path.as_uri())
                page.wait_for_function("document.getElementById('status').textContent.startsWith('6 / 6')")
                theme = page.get_by_label("Theme", exact=True)
                self.assertEqual(theme.input_value(), "system")
                self.assertEqual(page.evaluate("viewerTheme.current"), "dark")
                page.emulate_media(color_scheme="light")
                page.wait_for_function("viewerTheme.current==='light'")
                page.get_by_role("button", name="Components", exact=True).click()
                page.locator("#components button").first.click()
                page.locator("#components input").last.uncheck()
                page.locator("#view").focus()
                page.keyboard.press("ArrowRight")
                state = page.evaluate("({yaw,pitch,center,span,zoom,pan,selected,visible:parts.map(p=>p.visible)})")
                geometry = page.locator("#model").text_content()
                theme.focus()
                page.keyboard.press("End")
                page.wait_for_function("viewerTheme.current==='dark'")
                self.assertEqual(theme.input_value(), "dark")
                self.assertEqual(page.evaluate(
                    "({yaw,pitch,center,span,zoom,pan,selected,visible:parts.map(p=>p.visible)})"), state)
                self.assertEqual(page.locator("#model").text_content(), geometry)
                page.emulate_media(color_scheme="dark")
                page.emulate_media(color_scheme="light")
                self.assertEqual(page.evaluate("viewerTheme.current"), "dark")
                self.assertEqual(page.evaluate(
                    "Array.from(gl.getParameter(gl.COLOR_CLEAR_VALUE)).map(v=>Math.round(v*255))"),
                    [16, 25, 35, 255])
                self.assertGreater(rendered_pixels(page), 1000)
                page.reload()
                page.wait_for_function("typeof gl!=='undefined'")
                self.assertEqual(theme.input_value(), "dark")
                self.assertEqual(page.evaluate("viewerTheme.current"), "dark")
                theme.select_option("light")
                self.assertEqual(page.evaluate(
                    "Array.from(gl.getParameter(gl.COLOR_CLEAR_VALUE)).map(v=>Math.round(v*255))"),
                    [240, 243, 246, 255])
                self.assertGreater(rendered_pixels(page), 1000)
                theme.select_option("system")
                page.reload()
                self.assertEqual(theme.input_value(), "system")
                page.emulate_media(color_scheme="dark")
                page.wait_for_function("viewerTheme.current==='dark'")
                self.assertFalse(errors, errors)
                self.assertFalse(remote, remote)
                context.close()

                context = browser.new_context(offline=True, color_scheme="dark")
                context.add_init_script("""Object.defineProperty(window,"localStorage",{
                    get(){throw new DOMException("Test storage denial","SecurityError");}});""")
                page = context.new_page()
                page.goto(path.as_uri())
                page.wait_for_function("typeof gl!=='undefined'")
                self.assertEqual(page.evaluate("viewerTheme.current"), "dark")
                self.assertIn("storage is unavailable", page.locator("#theme-status").inner_text())
                page.get_by_label("Theme", exact=True).select_option("light")
                self.assertEqual(page.evaluate("viewerTheme.current"), "light")
                self.assertIn("could not be saved", page.locator("#theme-status").inner_text())
                self.assertGreater(rendered_pixels(page), 1000)
            finally:
                browser.close()

    def test_achromatic_and_colored_geometry_pass_but_blank_colored_background_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            for color in ("#000000", "#777777", "#ffffff", "#58b9c9"):
                with self.subTest(color=color):
                    assembly = Assembly("Raster regression", "+X right, +Y back, +Z up; mm")
                    assembly.add_part(Part("block", box(40, 30, 20), "Block", "Concept", color))
                    assembly.add_instance(Instance("block", "block"))
                    output = assembly.export(Path(directory) / color[1:])
                    report = check_browser(output, 1, os.environ["CADKIT_BROWSER"])
                    self.assertTrue(all(count > 1000 for count in report["pixels_by_view"].values()))
                    viewer = output / "viewer.html"
                    text = viewer.read_text(encoding="utf-8")
                    viewer.write_text(text.replace("gl.drawArrays(", "if(false)gl.drawArrays("),
                                      encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "no meaningful raster geometry"):
                        check_browser(output, 1, os.environ["CADKIT_BROWSER"])
                    viewer.write_text(
                        text.replace("gl.drawArrays(", "if(false)gl.drawArrays(")
                        .replace("gl.clearColor(...viewerTheme.background,1)", "gl.clearColor(1,0,0,1)"),
                        encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "no meaningful raster geometry"):
                        check_browser(output, 1, os.environ["CADKIT_BROWSER"])

    def test_offline_render_and_controls(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as directory:
            path = build().export(directory) / "viewer.html"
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
                page.goto(Path(path).as_uri(), wait_until="load")
                page.wait_for_function("document.getElementById('status').textContent.startsWith('6 / 6')")
                self.assertEqual(page.locator("#components .part").count(), 6)
                self.assertIn("Millimetres", page.locator("#conventions").text_content())
                self.assertIn("no load rating", page.locator("#assumptions").text_content())
                self.assertTrue(page.locator("#error").is_hidden())
                page.get_by_role("button", name="Components", exact=True).click()
                for preset in ("top", "under", "front", "side", "iso"):
                    page.locator("#"+preset).click()
                    pixels = rendered_pixels(page)
                    self.assertGreater(pixels, 1000, preset)
                page.locator("#search").fill("standoff_2")
                self.assertEqual(page.locator("#components .part:visible").count(), 1)
                page.locator("#components .part:visible button").click()
                self.assertIn("Printed polymer", page.locator("#selected").inner_text())
                self.assertIn("Size (mm)", page.locator("#selected").inner_text())
                page.locator("#isolate").click()
                self.assertTrue(page.locator("#status").inner_text().startswith("1 / 6"))
                page.locator("#iso").click()
                page.locator("#search").fill("")
                self.assertTrue(page.locator("#status").inner_text().startswith("6 / 6"))
                page.locator("#hideAll").click()
                page.locator("#fit").click()
                self.assertTrue(page.evaluate("Number.isFinite(span)"))
                page.locator("#showAll").click()
                page.locator("#components input").first.uncheck()
                self.assertTrue(page.locator("#status").inner_text().startswith("5 / 6"))
                page.locator("#focus").click()
                self.assertTrue(page.evaluate("parts[selected].visible"))
                bounds = page.locator("#view").bounding_box()
                x, y = bounds["x"]+50, bounds["y"]+50
                before = page.evaluate("yaw")
                page.mouse.move(x, y)
                page.mouse.down()
                page.mouse.move(x+50, y+20)
                page.mouse.up()
                self.assertNotEqual(before, page.evaluate("yaw"))
                page.mouse.wheel(0, -100)
                page.wait_for_function("zoom>1")
                page.keyboard.down("Shift")
                page.mouse.down()
                page.mouse.move(x+80, y+50)
                page.mouse.up()
                page.keyboard.up("Shift")
                self.assertNotEqual(page.evaluate("pan"), [0, 0])
                self.assertEqual(page.evaluate("gl.getError()"), 0)
                self.assertFalse(errors, errors)
                self.assertFalse(remote, remote)
                browser.close()


if __name__ == "__main__":
    unittest.main()
