import ast
import importlib.util
import inspect
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import lookup
import new_project


class LookupTests(unittest.TestCase):
    def run_lookup(self, *arguments, script=None, cwd=None):
        return subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(script or ROOT / "scripts" / "lookup.py"),
             *map(str, arguments)], cwd=cwd, capture_output=True, timeout=30)

    def assert_budget(self, text):
        self.assertLessEqual(len(text), 5000)
        self.assertLessEqual(len(text.splitlines()), 120)

    def test_exact_cards_and_every_complete_contract_page_are_bounded(self):
        index = json.loads((ROOT / "references" / "lookup-index.json").read_text())
        self.assert_budget(lookup.lookup())
        for topic, entry in index.items():
            with self.subTest(topic=topic):
                result = self.run_lookup(topic)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.decode(), lookup.lookup(topic))
                self.assert_budget(result.stdout.decode())
                original = lookup.section(ROOT / "references" / entry["contract_file"],
                                          entry["contract_heading"])
                pages = lookup.contract_pages(original)
                self.assertEqual("".join(pages), original)
                for number, content in enumerate(pages, 1):
                    page = lookup.lookup(topic, contract=True, page=number)
                    self.assert_budget(page)
                    self.assertIn(content, page)
                    self.assertIn(f"{number}/{len(pages)}", page)
                final = self.run_lookup(topic, "--contract", "--page", len(pages))
                self.assertEqual(final.returncode, 0, final.stderr)
                self.assertEqual(final.stdout.decode(),
                                 lookup.lookup(topic, contract=True, page=len(pages)))

    def test_invalid_queries_and_broken_resources_fail_without_partial_success(self):
        for arguments in (
            ["unknown"], ["../geometry.py"], ["Assembly"], ["assembly", "--list"],
            ["--contract"], ["--page", "1"], ["assembly", "--page", "2"],
            ["assembly", "--contract", "--page", "0"],
            ["assembly", "--contract", "--page", "999"],
            ["assembly", "--contract", "--page", "bad"],
        ):
            with self.subTest(arguments=arguments):
                result = self.run_lookup(*arguments)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"error:", result.stderr)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script = root / "scripts" / "lookup.py"
            script.parent.mkdir()
            shutil.copyfile(ROOT / "scripts" / "lookup.py", script)
            result = self.run_lookup("assembly", script=script)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")
            with self.assertRaises(FileNotFoundError):
                lookup.lookup("assembly", root=root)
        with patch.object(lookup, "MAX_CHARACTERS", 20):
            with self.assertRaisesRegex(ValueError, "No output emitted"):
                lookup.lookup("assembly")
        with self.assertRaisesRegex(ValueError, "line exceeds"):
            lookup.contract_pages("X" * 5000)

    def test_initial_model_delivers_workflow_and_exact_recipe_without_an_extra_read(self):
        result = self.run_lookup("initial-model")
        self.assertEqual(result.returncode, 0, result.stderr)
        text = result.stdout.decode()
        self.assert_budget(text)
        generic = lookup.section(ROOT / "references" / "lookup-cards.md", "## Initial model")
        for token in ("ask and wait", "Existing project", "One creator once",
                      "new_project.py", "doctor --compact", "design_brief.json", "checks.py",
                      "incremental qualify", "incremental verify", "geometry-only",
                      "the user chooses Apply", "Execution plans/read records"):
            self.assertIn(token, generic)
        for forbidden in ("drilled", "plate_with_holes", "hole_type", "60", "40", "52"):
            self.assertNotIn(forbidden, generic)
        recipe = (ROOT / "recipes" / "drilled-plate" / "README.md").read_text(encoding="utf-8")
        self.assertIn(recipe.replace("](input.schema.json)",
                                     "](recipes/drilled-plate/input.schema.json)").rstrip(), text)
        self.assertIn("scripts\\drilled_plate.py", text)
        schema = json.loads((ROOT / "recipes" / "drilled-plate" / "input.schema.json").read_text())
        for required in schema["required"]:
            self.assertIn(f"`{required}`", text)
        for link in re.findall(r"\[[^]]+\]\(([^)]+)\)", text):
            self.assertTrue((ROOT / link).is_file(), link)
        self.assertIn("Complete contract: initial-model --contract --page 1", text)
        decision = recipe.split("## After current verification\n", 1)[1]
        self.assertIn(decision.rstrip(), text)
        for token in ("successful qualify + freshness verify", "actual validation",
                      "source/brief/exports stay unchanged", "missing requirements",
                      "errors, contradictions", "stale hashes", "bounded exact API",
                      "inventory once only if needed", "not `Format-Table`",
                      "launch success is not observed rendering", "not_run`/denied",
                      "no bypass", "Only the user chooses Apply"):
            self.assertIn(token, decision)
        checks = lookup.lookup("checks")
        for token in ("current freshness verify", "exactly covered checks", "stale",
                      "not a parallel guessed SDK/reload pipeline", "denied/not_run"):
            self.assertIn(token, checks)
        self.assert_budget(checks)

    def test_initial_discovery_absence_partial_resources_and_overflow_are_explicit(self):
        resources = ["scripts/drilled_plate.py"] + [
            "recipes/drilled-plate/" + name
            for name in ("README.md", "PROJECT_README.md", "input.schema.json",
                         "model.py", "checks.py", "plate_spec.py")]
        with tempfile.TemporaryDirectory() as directory:
            skill = Path(directory) / "skill"
            for name in ["scripts/lookup.py", "references/lookup-index.json",
                         "references/lookup-cards.md", "references/workflow-status.md",
                         "references/public-api.md", "scripts/foundation/cadkit/validation.py"]:
                target = skill / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            script = skill / "scripts" / "lookup.py"
            absent = self.run_lookup("initial-model", script=script)
            self.assertEqual(absent.returncode, 0, absent.stderr)
            self.assertIn(b"No bundled geometry recipe is available", absent.stdout)
            self.assertNotIn(b"drilled_plate.py", absent.stdout)
            self.assertNotIn(b"recipes/initial-tracked-model.md", absent.stdout)
            self.assert_budget(absent.stdout.decode())
            checks = self.run_lookup("checks", script=script)
            self.assertEqual(checks.returncode, 0, checks.stderr)
            self.assertIn(b"current freshness verify", checks.stdout)
            self.assertNotIn(b"drilled_plate.py", checks.stdout)
            for name in resources:
                target = skill / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            for name in resources:
                path = skill / name
                data = path.read_bytes()
                path.unlink()
                result = self.run_lookup("initial-model", script=script)
                self.assertNotEqual(result.returncode, 0, name)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"Incomplete installed geometry recipe", result.stderr)
                self.assertIn(name.encode(), result.stderr)
                other = self.run_lookup("revision", script=script)
                self.assertEqual(other.returncode, 0, other.stderr)
                self.assertEqual(other.stdout.decode(), lookup.lookup("revision"))
                path.write_bytes(data)
            for oversized in ("X" * 5001, "X\n" * 121):
                (skill / "recipes" / "drilled-plate" / "README.md").write_text(oversized)
                result = self.run_lookup("initial-model", script=script)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"No output emitted", result.stderr)

    def test_initial_discovery_matches_physical_availability_in_every_relocated_host(self):
        spec = importlib.util.spec_from_file_location("discovery_release", ROOT.parent / "tools" / "release.py")
        release = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(release)
        spec = importlib.util.spec_from_file_location("discovery_installer", ROOT.parent / "install.py")
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for workflow, geometry in ((False, False), (True, False), (False, True), (True, True)):
                package = root / f"package-{workflow}-{geometry}"
                release.build(ROOT.parent, package)
                inventory = json.loads((package / "file-hashes.json").read_text())
                removed = []
                if not workflow:
                    removed.append("cad-design/recipes/initial-tracked-model.md")
                if not geometry:
                    removed += [name for name in inventory
                                if name.startswith("cad-design/recipes/drilled-plate/")]
                    removed.append("cad-design/scripts/drilled_plate.py")
                for name in removed:
                    (package / name).unlink()
                    del inventory[name]
                router = package / "cad-design" / "SKILL.md"
                lines = router.read_text(encoding="utf-8").splitlines(keepends=True)
                router.write_text("".join(line for line in lines if not (
                    (not workflow and line.startswith("| Opt-in initial workflow recipe |")) or
                    (not geometry and line.startswith("| Opt-in drilled-plate geometry recipe |")))),
                    encoding="utf-8")
                (package / "file-hashes.json").write_text(json.dumps(inventory), encoding="utf-8")
                release.refresh_inventory(package)
                manifest, _ = installer.verified_package(package)
                for host, config in manifest["hosts"].items():
                    with self.subTest(workflow=workflow, geometry=geometry, host=host):
                        installed = root / f"installed-{workflow}-{geometry}-{host}"
                        installer.install(package, installed, host)
                        moved = root / f"relocated-{workflow}-{geometry}-{host}"
                        shutil.move(str(installed), moved)
                        skill = moved / config["skill"]
                        before = {p.relative_to(moved): p.read_bytes()
                                  for p in moved.rglob("*") if p.is_file()}
                        result = self.run_lookup("initial-model",
                                                 script=skill / "scripts" / "lookup.py", cwd=moved)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        text = result.stdout.decode()
                        self.assert_budget(text)
                        self.assertIn("One creator once", text)
                        self.assertEqual("scripts\\drilled_plate.py" in text, geometry)
                        self.assertEqual("No bundled geometry recipe is available" in text, not geometry)
                        self.assertEqual((skill / "recipes" / "initial-tracked-model.md").is_file(), workflow)
                        if geometry:
                            self.assertIn("1-64 separate circular +Z through holes", text)
                            self.assertIn("No blind", text)
                            for link in re.findall(r"\[[^]]+\]\(([^)]+)\)", text):
                                self.assertTrue((skill / link).is_file(), link)
                        for topic in ("revision", "assembly"):
                            other = self.run_lookup(topic, script=skill / "scripts" / "lookup.py", cwd=moved)
                            self.assertEqual(other.returncode, 0, other.stderr)
                            self.assertEqual(other.stdout.decode(), lookup.lookup(topic))
                        contract = self.run_lookup("initial-model", "--contract",
                                                   script=skill / "scripts" / "lookup.py", cwd=moved)
                        self.assertEqual(contract.returncode, 0, contract.stderr)
                        self.assertEqual(contract.stdout.decode(),
                                         lookup.lookup("initial-model", contract=True))
                        self.assertEqual(before, {p.relative_to(moved): p.read_bytes()
                                                  for p in moved.rglob("*") if p.is_file()})

    def test_ast_signatures_match_actual_runtime_and_snippets_execute(self):
        sys.path.insert(0, str(ROOT / "scripts" / "foundation"))
        from cadkit import assembly, geometry, validation
        modules = {"assembly.py": assembly, "geometry.py": geometry, "validation.py": validation}
        index = json.loads((ROOT / "references" / "lookup-index.json").read_text())
        for topic, entry in index.items():
            for filename, symbol in entry.get("symbols", []):
                with self.subTest(symbol=symbol):
                    actual = modules[filename]
                    for part in symbol.split("."):
                        actual = getattr(actual, part)
                    rendered = lookup.signature(ROOT, filename, symbol)
                    scope = {}
                    exec("def sampled(" + rendered.split("(", 1)[1] + ":\n    pass\n", scope)
                    self.assertEqual(inspect.signature(scope["sampled"]), inspect.signature(actual))
                    self.assertIn(rendered, lookup.lookup(topic))
        assembly_card = lookup.lookup("assembly")
        assembly_code = re.search(r"```python\n(.*?)```", assembly_card, re.S)[1]
        for topic in index:
            card = lookup.section(ROOT / "references" / "lookup-cards.md",
                                  "## " + index[topic]["title"])
            for code in re.findall(r"```python\n(.*?)```", card, re.S):
                with self.subTest(snippet=topic):
                    ast.parse(code)
                    scope = {}
                    exec(assembly_code, scope)
                    exec(code, scope)
                    if "check" in scope:
                        result = scope["check"](validation.Context(scope["a"]))
                        self.assertIsInstance(result, dict)
                    if topic in ("box", "cylinder", "plate_with_holes", "blind_bore_tool"):
                        solid = scope["solid"]
                        self.assertGreater(solid.volume(), 0)
                        self.assertEqual(len(solid.decompose()), 1)
                        if topic == "blind_bore_tool":
                            floor = geometry.box(2, 2, 2).translate((14, 11, 0))
                            void = geometry.box(2, 2, 4).translate((14, 11, 3.5))
                            self.assertAlmostEqual((solid ^ floor).volume(), 8)
                            self.assertAlmostEqual((solid ^ void).volume(), 0)
                        elif topic in ("cylinder", "plate_with_holes"):
                            x, y = (10, 6) if topic == "cylinder" else (10, 15)
                            probe = geometry.cylinder(1, 10).translate((x, y, -1))
                            self.assertAlmostEqual((solid ^ probe).volume(), 0)

    def check_project_docs(self, project):
        readme = (project / "README.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(readme), 6000)
        self.assertLessEqual(len(readme.splitlines()), 120)
        self.assertLess(readme.index("cadkit doctor"), readme.index("Install only"))
        for filename in ("README.md", "PROJECT_GUIDE.md"):
            text = (project / filename).read_text(encoding="utf-8")
            for target in re.findall(r"\[[^]]+\]\(([^)]+)\)", text):
                relative, _, anchor = target.partition("#")
                path = project / relative if relative else project / filename
                self.assertTrue(path.is_file(), target)
                if anchor:
                    headings = re.findall(r"^#+ (.+)$", path.read_text(encoding="utf-8"), re.M)
                    slugs = [re.sub(r"[^\w -]", "", heading).lower().replace(" ", "-")
                             for heading in headings]
                    self.assertIn(anchor, slugs, target)

    def test_relocated_project_retains_companion_and_all_entry_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = new_project.create_project(root / "original")
            self.assertEqual((project / "PROJECT_GUIDE.md").read_bytes(),
                             (ROOT / "templates" / "PROJECT_GUIDE.md").read_bytes())
            relocated = root / "relocated with spaces" / "project"
            relocated.parent.mkdir()
            shutil.move(str(project), relocated)
            self.check_project_docs(relocated)
            self.assertFalse((relocated / "output").exists())
            self.assertFalse((relocated / ".cadkit-local").exists())

    def test_relocated_lookup_is_portable_but_creation_requires_fresh_host_install(self):
        spec = importlib.util.spec_from_file_location("lookup_installer", ROOT.parent / "install.py")
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
        spec = importlib.util.spec_from_file_location("lookup_release", ROOT.parent / "tools" / "release.py")
        release = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(release)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "clean package"
            release.build(ROOT.parent, package)
            manifest, _ = installer.verified_package(package)
            for host, config in manifest["hosts"].items():
                with self.subTest(host=host):
                    self.check_installed_host(installer, package, root / host, host, config)

    def check_installed_host(self, installer, package, root, host, config):
        root.mkdir()
        installer.install(package, root / "installed", host)
        moved = root / "relocated workspace"
        shutil.move(str(root / "installed"), moved)
        skill = moved / config["skill"]
        result = self.run_lookup("blind_bore_tool", script=skill / "scripts" / "lookup.py",
                                 cwd=moved)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.decode(), lookup.lookup("blind_bore_tool"))
        project = moved / "project"
        scaffold = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(skill / "scripts" / "new_project.py"),
             str(project)], cwd=moved, capture_output=True, timeout=30)
        self.assertNotEqual(scaffold.returncode, 0)
        self.assertFalse(project.exists())
        approved = root / "fresh approved workspace"
        installer.install(package, approved, host)
        skill = approved / config["skill"]
        project = approved / "project"
        scaffold = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(skill / "scripts" / "new_project.py"),
             str(project)], cwd=approved, capture_output=True, timeout=30)
        self.assertEqual(scaffold.returncode, 0, scaffold.stderr)
        self.check_project_docs(project)


if __name__ == "__main__":
    unittest.main()
