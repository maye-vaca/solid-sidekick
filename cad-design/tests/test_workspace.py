"""Actual Windows path containment, source-only creation and no-write refusals."""

import hashlib
from copy import deepcopy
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


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    return module


installer = load("workspace_installer", ROOT.parent / "install.py")
scaffold = load("workspace_scaffold", ROOT / "scripts" / "new_project.py")
guard = scaffold.workspace


def snapshot(root):
    result = {}
    for parent, directories, files in os.walk(root, followlinks=False):
        for name in (*directories, *files):
            path = Path(parent) / name
            info = path.lstat()
            linked = bool(getattr(info, "st_file_attributes", 0) & 0x400) or path.is_symlink()
            result[path.relative_to(root).as_posix()] = (
                info.st_mtime_ns, info.st_size,
                hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() and not linked else None)
            if linked and name in directories:
                directories.remove(name)
    return result


def input_spec():
    return {"name": "Workspace regression", "source": "Synthetic test", "status": "confirmed",
            "unit": "mm", "width": 40, "depth": 30, "thickness": 5, "hole_type": "through",
            "holes": [{"x": 10, "y": 10, "diameter": 3}]}


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="ss-workspace-")
        cls.base = Path(cls.temp.name)
        cls.package = cls.base / "package"
        release = load("workspace_release", ROOT.parent / "tools" / "release.py")
        release.build(ROOT.parent, cls.package)
        cls.manifest = json.loads((cls.package / "toolkit.json").read_bytes())

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def install(self, root, host="opencode"):
        workspace = root / host
        installer.install(self.package, workspace, host)
        skill = workspace / self.manifest["hosts"][host]["skill"]
        return workspace, skill

    def run_script(self, script, arguments, cwd, success=True):
        process = subprocess.run([sys.executable, "-I", "-S", "-B", str(script), *map(str, arguments)],
            cwd=cwd, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=60)
        if success:
            self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        else:
            self.assertNotEqual(process.returncode, 0, process.stdout)
        return process

    def test_all_hosts_bound_entries_absolute_relative_existing_and_read_only_state(self):
        with tempfile.TemporaryDirectory(prefix="ss-valid-") as directory:
            root = Path(directory)
            for host in self.manifest["hosts"]:
                with self.subTest(host=host):
                    workspace, skill = self.install(root, host)
                    spec = workspace / "input.json"
                    spec.write_text(json.dumps(input_spec()), encoding="utf-8")
                    project = workspace / "project"
                    self.run_script(skill / "scripts" / "new_project.py", [project], workspace)
                    self.assertTrue((project / guard.PROJECT_POINTER).is_file())
                    self.run_script(skill / "scripts" / "drilled_plate.py",
                        ["--input", spec, "--destination", workspace / "plate"], workspace)
                    self.run_script(skill / "scripts" / "new_project.py", ["relative-project"], workspace)
                    if os.name == "nt":
                        self.run_script(skill / "scripts" / "new_project.py",
                            ["\\\\?\\" + str(workspace / "extended-path-project")], workspace)
                    before = snapshot(root)
                    result = self.run_script(skill / "scripts" / "new_project.py", [project], workspace, False)
                    self.assertIn("exists", result.stderr)
                    self.assertEqual(snapshot(root), before)
                    code = (
                        "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));"
                        "runpy.run_module('cadkit',run_name='__main__')")
                    for arguments in (["status", "--compact"], ["execution", "show"]):
                        process = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", code,
                            str(project), *arguments], cwd=project, capture_output=True, text=True)
                        self.assertEqual(process.returncode, 0, process.stderr)
                        self.assertIn('"bound"', process.stdout)
                        self.assertLessEqual(len(process.stdout), 4000)
                    self.assertEqual(snapshot(root), before)

    def test_installed_candidate_model_and_independent_geometry_reload(self):
        with tempfile.TemporaryDirectory(prefix="ss-checked-") as directory:
            workspace, skill = self.install(Path(directory), "openwebui")
            spec = workspace / "input.json"
            spec.write_text(json.dumps(input_spec()), encoding="utf-8")
            project = workspace / "plate"
            self.run_script(skill / "scripts" / "drilled_plate.py",
                            ["--input", spec, "--destination", project], workspace)
            (project / "verify.py").write_text(
                "import json\nfrom pathlib import Path\nimport numpy as np\nimport trimesh\n"
                "manifest=json.loads(Path('output/manifest.json').read_text())\n"
                "assert len(manifest['parts']) == 1\n"
                "path=Path('output')/manifest['parts'][0]['stl']\n"
                "mesh=trimesh.load(path, force='mesh')\n"
                "assert mesh.is_watertight and mesh.is_winding_consistent\n"
                "assert np.allclose(mesh.extents, [40,30,5])\n"
                "assert abs(mesh.volume - (40*30*5 - np.pi*1.5**2*5)) < 0.1\n"
                "Path('verified.json').write_text(json.dumps({'bounds_mm': mesh.extents.tolist()}))\n",
                encoding="utf-8")
            receipt = workspace / ".mechanical-design-toolkit" / "openwebui.json"
            attempt = workspace / "attempt"
            completed = subprocess.run(
                [sys.executable, "-I", "-B", str(skill / "scripts" / "run_checked.py"),
                 "--receipt", str(receipt), "--receipt-sha256",
                 hashlib.sha256(receipt.read_bytes()).hexdigest(),
                 "--python", sys.executable, "--project", str(project),
                 "--evidence", str(attempt), "model.py", "verify.py"],
                cwd=project, capture_output=True, text=True, timeout=120)
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            result = json.loads((attempt / "result.json").read_bytes())
            self.assertEqual(result["status"], "passed")
            self.assertEqual([step["exit_code"] for step in result["steps"]], [0, 0])
            self.assertTrue((project / "verified.json").is_file())
            for number in (1, 2):
                provenance = json.loads((attempt / f"step-{number}" / "process.json").read_bytes())
                self.assertEqual(Path(provenance["cadkit"]),
                                 skill / "scripts" / "foundation" / "cadkit" / "__init__.py")

    def test_wrong_root_input_cwd_and_lexical_escapes_leave_every_byte_unchanged(self):
        with tempfile.TemporaryDirectory(prefix="ss-refuse-") as directory:
            root = Path(directory)
            workspace, skill = self.install(root)
            outside = root / "outside"
            outside.mkdir()
            source = workspace / "input.json"
            source.write_text(json.dumps(input_spec()), encoding="utf-8")
            external_input = outside / "input.json"
            external_input.write_bytes(source.read_bytes())
            for generator in (False, True):
                script = skill / "scripts" / ("drilled_plate.py" if generator else "new_project.py")
                for destination, input_path, cwd in (
                    (outside / "new-parent" / "project", source, workspace),
                    (workspace / ".." / "escape" / "project", source, workspace),
                    (workspace / "new" / "project", external_input, workspace),
                    (workspace / "new" / "project", source, outside),
                    (workspace / "new" / "project:stream", source, workspace),
                    (workspace / "NUL" / "project", source, workspace),
                    ("C:drive-relative", source, workspace),
                    ("\\root-relative", source, workspace),
                    ("\\\\?\\C:\\extended", source, workspace),
                    (workspace / "new." / "project", source, workspace),
                    ("\\\\?\\GLOBALROOT\\Device\\escape", source, workspace),
                ):
                    if not generator and input_path == external_input:
                        continue
                    arguments = (["--input", input_path, "--destination", destination] if generator else [destination])
                    before = snapshot(root)
                    with self.subTest(generator=generator, destination=destination, cwd=cwd):
                        self.run_script(script, arguments, cwd, False)
                        self.assertEqual(snapshot(root), before)

    def test_foreign_windows_roots_fail_before_native_path_resolution(self):
        with patch.object(guard.os, "name", "posix"), patch.object(guard, "Path") as native:
            for value in (r"\root-relative", r"C:\absolute", r"C:drive-relative",
                          r"\\?\C:\extended", r"\\host\share\project",
                          r"\\?\UNC\host\share\project"):
                with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Windows host"):
                    guard.checked_path(value)
            native.assert_not_called()

    def test_posix_absolute_roots_reach_native_path_validation(self):
        with patch.object(guard.os, "name", "posix"):
            for value in ("/tmp/project", "//tmp/project"):
                with self.subTest(value=value), patch.object(
                        guard, "Path", side_effect=RuntimeError("native validation")) as native:
                    with self.assertRaisesRegex(RuntimeError, "^native validation$"):
                        guard.checked_path(value)
                    native.assert_called_once_with(value)

    def test_manifest_relocated_skill_paths_bind_both_creators_for_every_host(self):
        manifest, content = installer.verified_package(self.package)
        manifest = deepcopy(manifest)
        with tempfile.TemporaryDirectory(prefix="ss-paths-") as directory:
            root = Path(directory)
            for host, config in manifest["hosts"].items():
                with self.subTest(host=host):
                    config["skill"] = f"custom toolkit/{host}/skill"
                    workspace = root / host
                    with patch.object(installer, "verified_package", return_value=(manifest, content)):
                        installer.install(self.package, workspace, host)
                    skill = workspace / config["skill"]
                    source = workspace / "input.json"
                    source.write_text(json.dumps(input_spec()), encoding="utf-8")
                    self.run_script(skill / "scripts" / "new_project.py", [workspace / "starter"], workspace)
                    self.run_script(skill / "scripts" / "drilled_plate.py",
                        ["--input", source, "--destination", workspace / "plate"], workspace)
                    self.assertEqual(guard.for_skill(skill)["installed_toolkit"], str(skill))

    @unittest.skipUnless(os.name == "nt", "Actual junction/reparse checks require Windows")
    def test_actual_windows_junctions_reject_input_destination_and_staging(self):
        with tempfile.TemporaryDirectory(prefix="ss-junction-") as directory:
            root = Path(directory)
            workspace, skill = self.install(root)
            outside = root / "outside"
            outside.mkdir()
            (outside / "input.json").write_text(json.dumps(input_spec()), encoding="utf-8")
            junction = workspace / "junction"
            process = subprocess.run([os.environ["ComSpec"], "/c", "mklink", "/J", str(junction), str(outside)],
                                     capture_output=True, text=True)
            self.assertEqual(process.returncode, 0, process.stderr)
            try:
                source = workspace / "input.json"
                source.write_text(json.dumps(input_spec()), encoding="utf-8")
                cases = [
                    ("new_project.py", [junction / "project"]),
                    ("drilled_plate.py", ["--input", source, "--destination", junction / "plate"]),
                    ("drilled_plate.py", ["--input", junction / "input.json", "--destination", workspace / "plate"]),
                ]
                for script, arguments in cases:
                    before = snapshot(root)
                    self.run_script(skill / "scripts" / script, arguments, workspace, False)
                    self.assertEqual(snapshot(root), before)
                context = guard.for_skill(skill)
                before = snapshot(root)
                with self.assertRaisesRegex(ValueError, "link/reparse"):
                    guard.preflight(workspace / "target", context=context, temporary_paths=[junction / "stage"])
                self.assertEqual(snapshot(root), before)
            finally:
                junction.rmdir()

    def test_temporary_escapes_and_invalid_resource_refuse_before_parent_creation(self):
        with tempfile.TemporaryDirectory(prefix="ss-temp-") as directory:
            root = Path(directory)
            workspace, skill = self.install(root)
            context = guard.for_skill(skill)
            before = snapshot(root)
            for temporary in (root / "out" / "stage", workspace / ".." / "stage",
                              workspace / "stage:stream"):
                with patch.object(guard.Path, "cwd", return_value=workspace), self.assertRaises(ValueError):
                    guard.preflight(workspace / "missing-parent" / "target", context=context,
                                    temporary_paths=[temporary])
                self.assertEqual(snapshot(root), before)
            installed_scaffold = load("installed_stage_scaffold", skill / "scripts" / "new_project.py")
            recipe = load("installed_stage_recipe", skill / "scripts" / "drilled_plate.py")
            source = workspace / "input.json"
            source.write_text(json.dumps(input_spec()), encoding="utf-8")
            before = snapshot(root)
            for module, call in (
                (installed_scaffold, lambda: installed_scaffold.create_project(workspace / "missing" / "target")),
                (recipe, lambda: recipe.generate(source, workspace / "missing" / "target")),
            ):
                with patch.object(Path, "cwd", return_value=workspace), patch.object(module.uuid, "uuid4") as identifier:
                    identifier.return_value.hex = "stage\\..\\..\\outside"
                    with self.assertRaisesRegex(ValueError, "traversal"):
                        call()
                self.assertEqual(snapshot(root), before)
            source = workspace / "bad.json"
            source.write_text('{"hole_type":"blind"}', encoding="utf-8")
            before = snapshot(root)
            self.run_script(skill / "scripts" / "drilled_plate.py",
                ["--input", source, "--destination", workspace / "missing-parent" / "target"], workspace, False)
            self.assertEqual(snapshot(root), before)
            # Missing copy resources must fail before even the destination parent is created.
            (skill / "templates" / "model.py").unlink()
            source = workspace / "input.json"
            for script, arguments in (
                ("new_project.py", [workspace / "missing-parent" / "target"]),
                ("drilled_plate.py", ["--input", source, "--destination", workspace / "missing-parent" / "target"]),
            ):
                before = snapshot(root)
                self.run_script(skill / "scripts" / script, arguments, workspace, False)
                self.assertEqual(snapshot(root), before)

    def test_stale_project_continuation_is_read_only_and_refuses_ledger_writes(self):
        with tempfile.TemporaryDirectory(prefix="ss-continuation-") as directory:
            root = Path(directory)
            workspace, skill = self.install(root)
            project = workspace / "project"
            self.run_script(skill / "scripts" / "new_project.py", [project], workspace)
            moved = root / "outside-project"
            project.rename(moved)
            code = (
                "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));"
                "runpy.run_module('cadkit',run_name='__main__')")
            before = snapshot(root)
            for arguments in (["status", "--compact"], ["doctor", "--compact"],
                              ["execution", "show"]):
                result = subprocess.run([sys.executable, "-I", "-B", "-c", code,
                    str(moved), *arguments], cwd=moved, capture_output=True, text=True)
                self.assertEqual(result.returncode, 1 if arguments[0] == "doctor" else 0,
                                 result.stdout + result.stderr)
                self.assertIn('"stale"', result.stdout)
                self.assertLessEqual(len(result.stdout), 4000)
                self.assertEqual(snapshot(root), before)
            result = subprocess.run([sys.executable, "-I", "-B", "-c", code,
                str(moved), "execution", "plan", "--next", "inspect_environment"], cwd=moved, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("stale", result.stderr.lower())
            self.assertEqual(snapshot(root), before)
            pointer = moved / guard.PROJECT_POINTER
            pointer.write_text('{"schema_version":1,"contract":"missing"}', encoding="utf-8")
            before = snapshot(root)
            result = subprocess.run([sys.executable, "-I", "-B", "-c", code,
                str(moved), "status", "--compact"], cwd=moved, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("workspace", result.stderr.lower())
            self.assertEqual(snapshot(root), before)

    def test_relocated_or_tampered_installed_contract_refuses_without_rebinding(self):
        with tempfile.TemporaryDirectory(prefix="ss-stale-") as directory:
            root = Path(directory)
            workspace, skill = self.install(root)
            relative = skill.relative_to(workspace)
            moved = root / "moved"
            workspace.rename(moved)
            before = snapshot(root)
            self.run_script(moved / relative / "scripts" / "new_project.py", [moved / "project"], moved, False)
            self.assertEqual(snapshot(root), before)
            # A fresh host-authorized install at the new location is a distinct valid contract.
            approved = root / "fresh"
            installer.install(self.package, approved, "opencode")
            self.run_script(approved / relative / "scripts" / "new_project.py", [approved / "project"], approved)
            contract = approved / relative / "scripts" / guard.CONTRACT
            contract.unlink()
            before = snapshot(root)
            self.run_script(approved / relative / "scripts" / "new_project.py", [approved / "second"], approved, False)
            self.assertEqual(snapshot(root), before)

    def test_uninstalled_explicit_external_destination_remains_supported(self):
        with tempfile.TemporaryDirectory(prefix="ss-standalone-") as directory:
            root = Path(directory)
            project = root / "explicit-external"
            self.run_script(ROOT / "scripts" / "new_project.py", [project], root)
            self.assertFalse((project / guard.PROJECT_POINTER).exists())
            source = root / "input.json"
            source.write_text(json.dumps(input_spec()), encoding="utf-8")
            result = self.run_script(ROOT / "scripts" / "drilled_plate.py",
                ["--input", source, "--destination", root / "plate"], root)
            self.assertEqual(json.loads(result.stdout)["workspace"]["status"], "unbound")


if __name__ == "__main__":
    unittest.main()
