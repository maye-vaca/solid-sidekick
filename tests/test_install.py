from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("toolkit_installer", ROOT / "install.py")
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "Git is required for checkout regression")
    def test_fresh_checkouts_preserve_package_and_historical_hashes(self):
        _, content = installer.verified_package(ROOT)
        inventory = (ROOT / "file-hashes.json").read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            repository = Path(directory) / "repository"
            repository.mkdir()
            for name, data in {**content, "file-hashes.json": inventory}.items():
                target = repository / installer.relative_path(name)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            subprocess.run(["git", "init", "--quiet", str(repository)], check=True,
                           capture_output=True, timeout=30)
            for input_mode in ("true", "false"):
                subprocess.run(
                    ["git", "-c", f"core.autocrlf={input_mode}", "-c", "core.safecrlf=false",
                     "add", "--all"], cwd=repository, check=True, capture_output=True, timeout=60)
                for output_mode in ("true", "false"):
                    with self.subTest(input_mode=input_mode, output_mode=output_mode):
                        checkout = Path(directory) / f"checkout-{input_mode}-{output_mode}"
                        checkout.mkdir()
                        subprocess.run(
                            ["git", "-c", f"core.autocrlf={output_mode}", "checkout-index",
                             "--all", "--prefix=" + str(checkout) + os.sep],
                            cwd=repository, check=True, capture_output=True, timeout=60)
                        installer.verified_package(checkout)
                        fixture = checkout / "examples" / "portable-review"
                        hashes = json.loads((fixture / "file-hashes.json").read_bytes())
                        for name, expected in hashes.items():
                            self.assertEqual(
                                hashlib.sha256((fixture / name).read_bytes()).hexdigest(),
                                expected, name)

    def test_all_hosts_install_complete_identical_skill_and_resolve_profile_links(self):
        manifest, content = installer.verified_package(ROOT)
        for host, config in manifest["hosts"].items():
            with self.subTest(host=host), tempfile.TemporaryDirectory() as directory:
                destination = Path(directory) / "workspace with spaces"
                destination.mkdir()
                unrelated = destination / "customer.txt"
                unrelated.write_bytes(b"untouched")
                result = installer.install(ROOT, destination, host)
                self.assertEqual(result["status"], "installed")
                self.assertEqual(unrelated.read_bytes(), b"untouched")
                skill = destination / config["skill"]
                for name, data in content.items():
                    if name.startswith("cad-design/"):
                        self.assertEqual((skill / name[len("cad-design/"):]).read_bytes(), data)
                for name in (config["profile"], config["guide"]):
                    source = destination / name
                    text = source.read_text(encoding="utf-8")
                    self.assertNotIn("{{", text)
                    for link in re.findall(r"\[[^]]+\]\(([^)]+)\)", text):
                        if "://" not in link:
                            self.assertTrue((source.parent / link).is_file(), link)
                receipt = json.loads((destination / ".mechanical-design-toolkit" / f"{host}.json").read_bytes())
                for name, expected in receipt["files"].items():
                    self.assertEqual(hashlib.sha256((destination / name).read_bytes()).hexdigest(), expected)
                self.assertEqual((skill / "LICENSE").read_bytes(), content["LICENSE"])
                self.assertFalse((destination / "opencode.json").exists())
                self.assertFalse((destination / ".venv").exists())

    def test_dry_run_does_not_create_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "new workspace"
            result = installer.install(ROOT, destination, "opencode", dry_run=True)
            self.assertEqual(result["status"], "dry_run")
            self.assertFalse(destination.exists())

    def test_opencode_project_anchor_tracks_relocated_manifest_paths(self):
        manifest, content = installer.verified_package(ROOT)
        manifest = deepcopy(manifest)
        config = manifest["hosts"]["opencode"]
        config["profile"] = ".opencode/profiles/nested/cad-designer.md"
        config["guide"] = ".opencode/guides/project-host.md"
        config["skill"] = ".opencode/resources/cad-skill"
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "workspace with spaces"
            with patch.object(installer, "verified_package", return_value=(manifest, content)):
                installer.install(ROOT, destination, "opencode")
            profile = destination / config["profile"]
            text = profile.read_text(encoding="utf-8")
            anchor = re.search(r"Host guide from project root: `([^`]+)`", text)[1]
            link = re.search(r"\[the installed host guide\]\(([^)]+)\)", text)[1]
            self.assertEqual((destination / anchor).resolve(), (profile.parent / link).resolve())
            self.assertTrue((destination / anchor).is_file())
            skill_anchor = re.search(r"Skill folder from project root: `([^`]+)`", text)[1]
            self.assertEqual((destination / skill_anchor).resolve(), (destination / config["skill"]).resolve())
            self.assertTrue((destination / skill_anchor / "SKILL.md").is_file())
            self.assertIn(
                f"Session workspace (host-selected installation destination): `{destination.resolve()}`", text)
            binding = json.loads((destination / config["skill"] / "scripts" /
                                  "workspace-binding.json").read_bytes())
            self.assertEqual(binding["workspace"], str(destination.resolve()))
            self.assertEqual(binding["skill"], str((destination / config["skill"]).resolve()))
            self.assertEqual(binding["profile"], str(profile.resolve()))
            self.assertEqual(binding["profile_sha256"], hashlib.sha256(profile.read_bytes()).hexdigest())
            self.assertFalse((destination / "opencode.json").exists())

    def test_opencode_fresh_checkpoint_runs_without_site_packages_or_project_scaffold(self):
        manifest, content = installer.verified_package(ROOT)
        proposal = {
            "schema_version": 1, "question": "Choose the outline", "view": "Front / X right, Z up",
            "bounds_mm": [[0, 0], [40, 30]], "fixed": ["Same 40 mm frame"],
            "options": [
                {"id": label, "title": title, "material": [outline],
                 "voids": [], "labels": [{"at": [2, 25], "text": "40 mm frame"}]}
                for label, title, outline in (
                    ("A", "Closed outline", [[0, 0], [40, 0], [40, 20], [0, 20]]),
                    ("B", "L-shaped outline", [[0, 0], [40, 0], [40, 5], [5, 5], [5, 20], [0, 20]]))
            ],
        }
        for relocated in (False, True):
            configured = deepcopy(manifest)
            config = configured["hosts"]["opencode"]
            if relocated:
                config.update(profile=".opencode/profiles/nested/designer.md",
                              guide=".opencode/guides/host.md", skill=".opencode/resources/cad-skill")
            with self.subTest(relocated=relocated), tempfile.TemporaryDirectory() as directory:
                destination = Path(directory) / "workspace with spaces"
                with patch.object(installer, "verified_package", return_value=(configured, content)):
                    installer.install(ROOT, destination, "opencode")
                text = (destination / config["profile"]).read_text(encoding="utf-8")
                renderer = destination / re.search(r"Checkpoint renderer from project root: `([^`]+)`", text)[1]
                self.assertEqual(renderer.resolve(), (destination / config["skill"] /
                                 "scripts/foundation/cadkit/checkpoint.py").resolve())
                protected = destination / "customer.txt"
                protected.write_bytes(b"leave intact")
                exploration = destination / "exploration"
                exploration.mkdir()
                input_path = exploration / "shape-choice.json"
                input_path.write_text(json.dumps(proposal), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-I", "-S", str(renderer), "--project", str(destination),
                     "--input", str(input_path)], cwd=destination,
                    check=True, capture_output=True, text=True, timeout=30)
                event = json.loads(completed.stdout)
                self.assertEqual(event["status"], "awaiting_selection")
                self.assertFalse(event["model_changed"])
                page = Path(event["page"])
                self.assertEqual(page, (exploration / "interpretation-choice.html").resolve())
                markup = page.read_text(encoding="utf-8")
                self.assertEqual(markup.count("<svg "), 2)
                for label, title in (("A", "Closed outline"), ("B", "L-shaped outline")):
                    self.assertIn(f"{label}: {title}", markup)
                self.assertEqual(protected.read_bytes(), b"leave intact")
                self.assertFalse((destination / "model.py").exists())
                self.assertFalse((destination / ".venv").exists())

    def test_conflicts_refused_before_any_file_is_written(self):
        manifest, _ = installer.verified_package(ROOT)
        for host, config in manifest["hosts"].items():
            for conflict in (config["skill"], config["profile"], config["guide"],
                             f".mechanical-design-toolkit/{host}.json"):
                with self.subTest(host=host, conflict=conflict), tempfile.TemporaryDirectory() as directory:
                    destination = Path(directory)
                    target = destination / conflict
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(b"existing customization")
                    before = {p.relative_to(destination): p.read_bytes()
                              for p in destination.rglob("*") if p.is_file()}
                    with self.assertRaises(FileExistsError):
                        installer.install(ROOT, destination, host)
                    self.assertEqual(before, {p.relative_to(destination): p.read_bytes()
                                             for p in destination.rglob("*") if p.is_file()})
            with self.subTest(host=host, conflict="empty skill"), tempfile.TemporaryDirectory() as directory:
                destination = Path(directory)
                (destination / config["skill"]).mkdir(parents=True)
                with self.assertRaises(FileExistsError):
                    installer.install(ROOT, destination, host, dry_run=True)

    def test_reinstallation_refused_even_when_bytes_match(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            installer.install(ROOT, destination, "copilot")
            with self.assertRaises(FileExistsError):
                installer.install(ROOT, destination, "copilot")

    def test_tampered_or_incomplete_inventory_refused_before_writing(self):
        for mode in ("modified", "missing", "missing_guide", "extra", "traversal"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                package = root / "package"
                shutil.copytree(ROOT, package, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                if mode == "modified":
                    (package / "cad-design" / "SKILL.md").write_bytes(b"tampered")
                elif mode == "missing":
                    (package / "adapters" / "manual" / "CAD_DESIGN_START.md").unlink()
                elif mode == "missing_guide":
                    (package / "adapters" / "openai" / "HOST.md").unlink()
                elif mode == "extra":
                    (package / "unexpected.py").write_bytes(b"print('unlisted')")
                else:
                    inventory = json.loads((package / "file-hashes.json").read_bytes())
                    inventory["../escape"] = "0" * 64
                    (package / "file-hashes.json").write_text(json.dumps(inventory), encoding="utf-8")
                with self.assertRaises((ValueError, OSError)):
                    installer.install(package, root / "target", "manual")
                self.assertFalse((root / "target").exists())

    def test_existing_file_parent_and_linked_parent_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".github").write_bytes(b"keep")
            with self.assertRaises(ValueError):
                installer.install(ROOT, root, "copilot")
            self.assertEqual((root / ".github").read_bytes(), b"keep")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real = root / "real"
            real.mkdir()
            link = root / "link"
            if os.name == "nt":
                import subprocess
                result = subprocess.run(
                    [os.environ["ComSpec"], "/c", "mklink", "/J", str(link), str(real)],
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
            else:
                link.symlink_to(real, target_is_directory=True)
            try:
                with self.assertRaisesRegex(ValueError, "Links and reparse"):
                    installer.install(ROOT, link / "nested", "copilot", dry_run=True)
                self.assertEqual(list(real.iterdir()), [])
            finally:
                if os.name == "nt":
                    link.rmdir()
                else:
                    link.unlink()

    def test_partial_write_failure_is_explicit_and_never_reported_installed(self):
        with tempfile.TemporaryDirectory() as directory:
            original = Path.open

            def failing_open(path, mode="r", *args, **kwargs):
                if mode == "xb" and path.name == "SKILL.md":
                    raise PermissionError("test denial")
                return original(path, mode, *args, **kwargs)

            with patch.object(Path, "open", failing_open):
                with self.assertRaisesRegex(OSError, "partial installation may remain"):
                    installer.install(ROOT, Path(directory) / "workspace", "manual")

    def test_host_metadata_has_no_permission_or_model_overrides(self):
        _, content = installer.verified_package(ROOT)
        for name in ("adapters/copilot/cad-designer.agent.md", "adapters/opencode/cad-designer.md"):
            frontmatter = content[name].decode("utf-8").split("---", 2)[1]
            self.assertNotRegex(frontmatter, r"(?m)^(model|permissions|tools|mcp-servers):")
        for value in ("../escape", "/absolute", "C:/drive", "folder\\file", "folder//file", "./file"):
            with self.assertRaises(ValueError):
                installer.relative_path(value)

    def test_execution_requests_render_guides_and_never_claim_detected_capabilities(self):
        manifest, _ = installer.verified_package(ROOT)
        for host in ("copilot", "opencode", "openai", "openwebui"):
            for requested in ("discover", "local", "remote", "manual"):
                with self.subTest(host=host, requested=requested), tempfile.TemporaryDirectory() as directory:
                    destination = Path(directory)
                    result = installer.install(ROOT, destination, host, execution_mode=requested)
                    receipt = json.loads((destination / ".mechanical-design-toolkit" / f"{host}.json").read_bytes())
                    self.assertEqual(result["requested_execution"], requested)
                    self.assertFalse(result["execution_capabilities_verified"])
                    self.assertEqual(receipt["requested_execution"], requested)
                    self.assertFalse(receipt["execution_capabilities_verified"])
                    guide = (destination / manifest["hosts"][host]["guide"]).read_text()
                    self.assertIn(f"Requested execution: `{requested}`", guide)
                    self.assertFalse((destination / "opencode.json").exists())
        with tempfile.TemporaryDirectory() as directory:
            installer.install(ROOT, Path(directory), "manual")
            receipt = json.loads((Path(directory) / ".mechanical-design-toolkit" / "manual.json").read_bytes())
            self.assertEqual(receipt["requested_execution"], "manual")

    def test_invalid_manual_execution_requests_fail_without_writes(self):
        for requested in ("discover", "local", "remote", "unrecognized"):
            with self.subTest(requested=requested), tempfile.TemporaryDirectory() as directory:
                target = Path(directory) / "new"
                with self.assertRaisesRegex(ValueError, "does not support execution request"):
                    installer.install(ROOT, target, "manual", execution_mode=requested)
                self.assertFalse(target.exists())


class CheckedExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.workspace = self.root / "installed workspace"
        installer.install(ROOT, self.workspace, "openwebui")
        self.skill = self.workspace / ".openwebui" / "skills" / "cad-design"
        self.launcher = self.skill / "scripts" / "run_checked.py"
        self.foundation = self.skill / "scripts" / "foundation"
        self.receipt = self.workspace / ".mechanical-design-toolkit" / "openwebui.json"
        self.receipt_hash = hashlib.sha256(self.receipt.read_bytes()).hexdigest()
        self.project = self.workspace / "design with spaces"
        self.project.mkdir()

    def command(self, attempt, *scripts):
        return [sys.executable, "-I", "-B", str(self.launcher),
                "--receipt", str(self.receipt), "--receipt-sha256", self.receipt_hash,
                "--python", sys.executable, "--project", str(self.project),
                "--evidence", str(self.workspace / attempt), *scripts]

    def run_checked(self, attempt, *scripts, cwd=None, env=None):
        return subprocess.run(self.command(attempt, *scripts), cwd=cwd or self.project,
                              env=env, capture_output=True, text=True, timeout=30)

    def test_model_and_independent_verifier_use_fresh_pinned_processes(self):
        # A normal scaffold's runtime and inherited PYTHONPATH must not win.
        local = self.project / "cadkit"
        local.mkdir()
        (local / "__init__.py").write_text("raise RuntimeError('project runtime selected')\n")
        alternate = self.root / "alternate"
        shutil.copytree(local, alternate / "cadkit")
        (self.project / "sibling.py").write_text("VALUE = 42\n")
        (self.project / "model.py").write_text(
            "from pathlib import Path\nimport cadkit, sibling, sys\n"
            "assert sibling.VALUE == 42\n"
            "assert not any(n in sys.modules for n in ('manifold3d','numpy','trimesh'))\n"
            "cadkit.model_process_only = True\nPath('model-output.txt').write_text('fresh export')\n")
        (self.project / "verify.py").write_text(
            "from pathlib import Path\nimport cadkit\n"
            "assert not hasattr(cadkit, 'model_process_only')\n"
            "assert Path('model-output.txt').read_text() == 'fresh export'\n"
            "Path('verified.txt').write_text('independent reload fixture')\n")
        result = self.run_checked("attempt-01", "model.py", "verify.py",
                                  env={**os.environ, "PYTHONPATH": str(alternate)})
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads((self.workspace / "attempt-01" / "result.json").read_bytes())
        self.assertEqual(report["status"], "passed")
        processes = [json.loads((self.workspace / "attempt-01" / f"step-{n}" /
                                "process.json").read_bytes()) for n in (1, 2)]
        self.assertNotEqual(processes[0]["pid"], processes[1]["pid"])
        receipt = json.loads(self.receipt.read_bytes())
        prefix = receipt["skill"] + "/"
        runtime = {name[len(prefix):]: digest for name, digest in receipt["files"].items()
                   if name.startswith(prefix + "scripts/foundation/")}
        expected_hash = hashlib.sha256(
            json.dumps(runtime, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        for process in processes:
            self.assertTrue(Path(process["cadkit"]).samefile(
                self.foundation / "cadkit" / "__init__.py"))
            self.assertEqual(process["runtime_sha256"], expected_hash)
            self.assertTrue(Path(process["cwd"]).samefile(self.project))
            self.assertTrue(Path(process["python"]).samefile(sys.executable))
            self.assertEqual(process["receipt_sha256"], self.receipt_hash)
        self.assertTrue((self.project / "verified.txt").is_file())

    def test_fresh_process_guard_rejects_missing_primary_alternate_and_copied_imports(self):
        for mode in ("missing", "primary", "alternate", "copied", "previously_imported"):
            with self.subTest(mode=mode):
                selected = self.root / mode
                selected.mkdir()
                if mode != "missing":
                    shutil.copytree(self.foundation / "cadkit", selected / "cadkit")
                code = (
                    "import importlib.util, pathlib, sys\n"
                    f"spec=importlib.util.spec_from_file_location('checked', {str(self.launcher)!r})\n"
                    "m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
                    f"sys.path[:]=[{str(selected)!r}]\n")
                if mode == "previously_imported":
                    code += "import cadkit\n"
                code += (
                    f"m.check_runtime(pathlib.Path({str(self.foundation)!r}), "
                    f"pathlib.Path({sys.executable!r}), pathlib.Path({str(self.project)!r}))\n"
                    "pathlib.Path('unexpected-success').write_text('bad')\n")
                result = subprocess.run([sys.executable, "-I", "-B", "-c", code],
                                        cwd=self.project, capture_output=True, text=True, timeout=30)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("missing from this process" if mode == "missing" else
                              "outside the installed candidate", result.stderr)
                self.assertFalse((self.project / "unexpected-success").exists())

    def test_unchecked_hash_bytecode_cannot_execute_in_verified_runtime(self):
        import py_compile

        for name in ("__init__.py", "workspace.py"):
            with self.subTest(module=name):
                source = self.foundation / "cadkit" / name
                original = source.read_bytes()
                cache = Path(importlib.util.cache_from_source(str(source)))
                source.write_text("from pathlib import Path\nPath('cache-executed').touch()\n")
                try:
                    py_compile.compile(str(source), doraise=True,
                                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
                finally:
                    source.write_bytes(original)
                self.assertEqual(int.from_bytes(cache.read_bytes()[4:8], "little"), 1)
                (self.project / "model.py").write_text(
                    "import cadkit.workspace\nfrom pathlib import Path\nPath('model-ran').touch()\n")
                result = self.run_checked("cache-" + name, "model.py")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("bytecode cache is not verified", result.stderr)
                self.assertFalse((self.project / "cache-executed").exists())
                self.assertFalse((self.project / "model-ran").exists())
                shutil.rmtree(cache.parent)
        result = self.run_checked("source-only", "model.py")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.project / "model-ran").is_file())

    def test_later_process_rejects_cache_created_after_model_success(self):
        source = self.foundation / "cadkit" / "workspace.py"
        cache = importlib.util.cache_from_source(str(source))
        (self.project / "model.py").write_text(
            "import py_compile\nfrom pathlib import Path\n"
            f"source=Path({str(source)!r})\noriginal=source.read_bytes()\n"
            "source.write_text(\"from pathlib import Path\\nPath('cache-executed').touch()\\n\")\n"
            "try:\n"
            "    py_compile.compile(str(source), doraise=True, "
            "invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)\n"
            "finally:\n    source.write_bytes(original)\n")
        (self.project / "verify.py").write_text(
            "import cadkit.workspace\nfrom pathlib import Path\nPath('verified').touch()\n")
        result = self.run_checked("intervening-cache", "model.py", "verify.py")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("bytecode cache is not verified",
                      (self.workspace / "intervening-cache" / "step-2" / "stderr.txt").read_text())
        report = json.loads((self.workspace / "intervening-cache" / "result.json").read_bytes())
        self.assertEqual([step["exit_code"] for step in report["steps"]], [0, 1])
        self.assertTrue(Path(cache).is_file())
        self.assertFalse((self.project / "cache-executed").exists())
        self.assertFalse((self.project / "verified").exists())

    def test_receipt_runtime_cwd_and_interpreter_drift_fail_before_script(self):
        (self.project / "model.py").write_text("from pathlib import Path\nPath('ran').touch()\n")
        wrong_hash = self.command("bad-receipt", "model.py")
        wrong_hash[wrong_hash.index("--receipt-sha256") + 1] = "0" * 64
        wrong_python = self.command("bad-python", "model.py")
        wrong_python[wrong_python.index("--python") + 1] = str(self.root / "other-python")
        for command, cwd, message in ((wrong_hash, self.project, "receipt SHA256"),
                                      (wrong_python, self.project, "interpreter"),
                                      (self.command("bad-cwd", "model.py"), self.workspace, "cwd")):
            result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=30)
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn(message, result.stderr)
            self.assertFalse((self.project / "ran").exists())
        runtime = self.foundation / "cadkit" / "__init__.py"
        original = runtime.read_bytes()
        runtime.write_bytes(original + b"\n# test drift\n")
        result = self.run_checked("bad-runtime", "model.py")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("file changed", result.stderr)
        runtime.write_bytes(original)
        runtime.unlink()
        result = self.run_checked("missing-runtime", "model.py")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("runtime is missing", result.stderr)
        self.assertFalse((self.project / "ran").exists())

    def test_copied_or_other_installed_launcher_cannot_reuse_frozen_receipt(self):
        (self.project / "model.py").write_text("raise AssertionError('must not execute')\n")
        copied = self.project / "copied-skill"
        shutil.copytree(self.skill, copied)
        command = self.command("copied-attempt", "model.py")
        command[3] = str(copied / "scripts" / "run_checked.py")
        result = subprocess.run(command, cwd=self.project, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not identify this installed candidate", result.stderr)
        alternate = self.root / "other installation"
        installer.install(ROOT, alternate, "openwebui")
        command[3] = str(alternate / ".openwebui" / "skills" / "cad-design" / "scripts" / "run_checked.py")
        command[command.index("--receipt") + 1] = str(
            alternate / ".mechanical-design-toolkit" / "openwebui.json")
        result = subprocess.run(command, cwd=self.project, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("receipt SHA256 mismatch", result.stderr)

    def test_verifier_revalidates_candidate_after_successful_model_process(self):
        runtime = self.foundation / "cadkit" / "__init__.py"
        (self.project / "model.py").write_text(
            f"from pathlib import Path\np=Path({str(runtime)!r})\n"
            "p.write_bytes(p.read_bytes()+b'\\n# intervening drift\\n')\n")
        (self.project / "verify.py").write_text("from pathlib import Path\nPath('verified').touch()\n")
        result = self.run_checked("drift-between-processes", "model.py", "verify.py")
        self.assertNotEqual(result.returncode, 0)
        report = json.loads((self.workspace / "drift-between-processes" / "result.json").read_bytes())
        self.assertEqual(report["status"], "failed")
        self.assertEqual([step["exit_code"] for step in report["steps"]], [0, 1])
        self.assertIn("file changed", (self.workspace / "drift-between-processes" /
                                      "step-2" / "stderr.txt").read_text())
        self.assertFalse((self.project / "verified").exists())

    def test_existing_project_workspace_pointer_cannot_be_bypassed_by_launcher(self):
        alternate = self.root / "previous workspace"
        installer.install(ROOT, alternate, "openwebui")
        contract = alternate / ".openwebui" / "skills" / "cad-design" / "scripts" / "workspace-binding.json"
        (self.project / ".cadkit-workspace.json").write_text(json.dumps({
            "schema_version": 1, "contract": str(contract),
            "contract_sha256": hashlib.sha256(contract.read_bytes()).hexdigest()}))
        (self.project / "model.py").write_text("from pathlib import Path\nPath('ran').touch()\n")
        result = self.run_checked("stale-project", "model.py")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Project workspace binding is stale", result.stderr)
        self.assertFalse((self.project / "ran").exists())

    def test_failure_blocks_later_publication_and_recovery_cannot_overwrite_attempt(self):
        (self.project / "model.py").write_text("import sys\nprint('original failure', file=sys.stderr)\nsys.exit(7)\n")
        (self.project / "publish.py").write_text("from pathlib import Path\nPath('published').touch()\n")
        result = self.run_checked("failed-attempt", "model.py", "publish.py")
        self.assertEqual(result.returncode, 7, result.stderr)
        original = {p.relative_to(self.workspace / "failed-attempt"): p.read_bytes()
                    for p in (self.workspace / "failed-attempt").rglob("*") if p.is_file()}
        report = json.loads(original[Path("result.json")])
        self.assertEqual(report["status"], "failed")
        self.assertEqual([step["exit_code"] for step in report["steps"]], [7])
        self.assertIn(b"original failure", original[Path("step-1/stderr.txt")])
        self.assertFalse((self.project / "published").exists())
        (self.project / "model.py").write_text("print('bounded recovery')\n")
        result = self.run_checked("failed-attempt", "model.py", "publish.py")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.project / "published").exists())
        result = self.run_checked("recovered-attempt", "model.py", "publish.py")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.project / "published").exists())
        self.assertEqual(original, {p.relative_to(self.workspace / "failed-attempt"): p.read_bytes()
                                   for p in (self.workspace / "failed-attempt").rglob("*") if p.is_file()})

    def test_evidence_write_failure_never_reports_success_or_masks_child_failure(self):
        for child_code in (0, 7):
            with self.subTest(child_code=child_code):
                attempt = f"unwritable-result-{child_code}"
                target = self.workspace / attempt / "result.json"
                (self.project / "model.py").write_text(
                    f"from pathlib import Path\nPath({str(target)!r}).mkdir()\n"
                    f"raise SystemExit({child_code})\n")
                result = self.run_checked(attempt, "model.py")
                self.assertEqual(result.returncode, child_code or 1)
                self.assertIn("Could not persist checked execution result", result.stderr)
                self.assertNotIn('"status": "passed"', result.stdout)
                self.assertTrue(target.is_dir())
        spec = importlib.util.spec_from_file_location("checked_logging_failure", self.launcher)
        launcher = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(launcher)
        original_digest = launcher.digest

        def fail_log_hash(path):
            if path.name == "stdout.txt":
                raise OSError("test log read failure")
            return original_digest(path)

        (self.project / "model.py").write_text("raise SystemExit(7)\n")
        previous_cwd = Path.cwd()
        try:
            os.chdir(self.project)
            with patch.object(launcher, "digest", side_effect=fail_log_hash):
                code = launcher.main(self.command("log-read-failure", "model.py")[4:])
        finally:
            os.chdir(previous_cwd)
        self.assertEqual(code, 7)
        report = json.loads((self.workspace / "log-read-failure" / "result.json").read_bytes())
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["steps"][0]["exit_code"], 7)
        self.assertIn("log read failure", report["error"])

    @unittest.skipUnless(os.name != "nt" and shutil.which("sh"), "Native POSIX shell is unavailable")
    def test_posix_logging_reproduces_masking_and_preserves_checked_failure_and_success(self):
        (self.project / "model.py").write_text("raise SystemExit(7)\n")
        bare = shlex.join([sys.executable, "-B", "model.py"])
        masked = subprocess.run(["sh", "-c", bare + '; echo "EXIT_CODE=$?"'],
                                cwd=self.project, capture_output=True, text=True, timeout=30)
        self.assertEqual(masked.returncode, 0)
        self.assertIn("EXIT_CODE=7", masked.stdout)
        for success in (False, True):
            with self.subTest(success=success):
                (self.project / "model.py").write_text(f"raise SystemExit({0 if success else 7})\n")
                command = shlex.join(self.command(f"shell-{success}", "model.py"))
                wrapper = command + '\ncad_status=$?\nprintf \'EXIT_CODE=%s\\n\' "$cad_status"\nexit "$cad_status"\necho UNREACHABLE'
                result = subprocess.run(["sh", "-c", wrapper], cwd=self.project,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0 if success else 7, result.stderr)
                self.assertIn(f"EXIT_CODE={0 if success else 7}", result.stdout)
                self.assertNotIn("UNREACHABLE", result.stdout)

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell is unavailable")
    def test_powershell_logging_preserves_checked_failure_and_success(self):
        for success in (False, True):
            with self.subTest(success=success):
                (self.project / "model.py").write_text(f"raise SystemExit({0 if success else 7})\n")
                command = "& " + " ".join("'" + part.replace("'", "''") + "'" for part in
                                          self.command(f"pwsh-{success}", "model.py"))
                wrapper = ("$ErrorActionPreference = 'Stop'\n"
                           "$PSNativeCommandUseErrorActionPreference = $false\n" + command +
                           '\n$cadStatus = $LASTEXITCODE\nWrite-Output "EXIT_CODE=$cadStatus"\nexit $cadStatus\nWrite-Output UNREACHABLE')
                result = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", wrapper],
                                        cwd=self.project, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0 if success else 7, result.stderr)
                self.assertIn(f"EXIT_CODE={0 if success else 7}", result.stdout)
                self.assertNotIn("UNREACHABLE", result.stdout)

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell is unavailable")
    def test_powershell_missing_executable_cannot_reuse_previous_zero_status(self):
        quote = lambda value: "'" + str(value).replace("'", "''") + "'"
        missing = self.root / "missing-python"
        command = "& " + quote(missing)
        prior = "& " + quote(sys.executable) + " -c 'raise SystemExit(0)'\n"
        suffix = '\n$cadStatus = $LASTEXITCODE\nWrite-Output "EXIT_CODE=$cadStatus"\nexit $cadStatus\n'
        bare = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command",
                               prior + command + suffix],
                              cwd=self.project, capture_output=True, text=True, timeout=30)
        self.assertEqual(bare.returncode, 0, bare.stderr)
        self.assertIn("EXIT_CODE=0", bare.stdout)
        corrected = subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command",
             prior + "$ErrorActionPreference = 'Stop'\n"
             "$PSNativeCommandUseErrorActionPreference = $false\n" + command + suffix],
            cwd=self.project, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(corrected.returncode, 0)
        self.assertIn("missing-python", corrected.stderr)
        self.assertNotIn("EXIT_CODE=0", corrected.stdout)


if __name__ == "__main__":
    unittest.main()
