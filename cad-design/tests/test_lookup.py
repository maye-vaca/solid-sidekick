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

    def test_installed_lookup_and_scaffold_work_after_all_host_relocations(self):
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
        project = root / "portable project"
        scaffold = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(skill / "scripts" / "new_project.py"),
             str(project)], cwd=moved, capture_output=True, timeout=30)
        self.assertEqual(scaffold.returncode, 0, scaffold.stderr)
        self.check_project_docs(project)


if __name__ == "__main__":
    unittest.main()
