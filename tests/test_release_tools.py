import json
from contextlib import redirect_stderr
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import release


ROOT = Path(__file__).absolute().parents[1]


def fixture(root):
    root.mkdir()
    files = {
        "install.py": (ROOT / "install.py").read_bytes(),
        "VERSION": b"1.0\n", "LICENSE": b"license\n", "THIRD_PARTY_NOTICES": b"notices\n",
        "cad-design/SKILL.md": b"skill\n",
        "cad-design/VERSION": b"runtime 1.0\n",
        "cad-design/scripts/new_project.py": b"synthetic binding-only scaffold fixture\n",
        "cad-design/scripts/foundation/cadkit/workspace.py": b"synthetic binding-only guard fixture\n",
        "examples/preserved/file-hashes.json": b'{ "historical": "do not reformat" }\r\n',
        "examples/preserved/evidence.bin": b"\x00historical\r\n",
    }
    manifest = {"schema_version": 1, "name": "test-kit", "version": "1.0",
                "canonical_skill": "cad-design", "default_execution_request": "discover",
                "execution_requests": ["discover", "local", "remote", "manual"], "hosts": {}}
    for host in release.HOSTS:
        manifest["hosts"][host] = {
            "skill": f".{host}/skills/cad-design", "profile": f".{host}/profile.md",
            "guide": f".{host}/guide.md", "template": f"adapters/{host}/profile.md",
            "guide_template": f"adapters/{host}/guide.md", "status": "not natively qualified",
        }
        files[f"adapters/{host}/profile.md"] = b"Skill {{SKILL_PATH}}, guide {{HOST_GUIDE}}\n"
        files[f"adapters/{host}/guide.md"] = b"Execution {{EXECUTION_REQUEST}}\n"
    files["toolkit.json"] = release.json_bytes(manifest)
    for name, data in files.items():
        target = root / Path(*name.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (root / release.INVENTORY).write_bytes(
        release.json_bytes({name: release.digest(data) for name, data in files.items()}))
    return root


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix=".release-tests-", dir=ROOT)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = fixture(self.base / "source")

    def test_build_ignores_unlisted_git_and_preserves_every_allowlisted_byte(self):
        (self.source / ".git").mkdir()
        (self.source / ".git" / "secret").write_bytes(b"not distributable")
        (self.source / "private.txt").write_bytes(b"private")
        before = release.package_content(self.source)
        with self.assertRaisesRegex(ValueError, "Unlisted"):
            release.installer(self.source)
        result = release.build(self.source, self.base / "clean")
        self.assertEqual(result["native_acceptance"], "unverified")
        self.assertEqual(set(release.snapshot(self.base / "clean")), set(before))
        for name, data in before.items():
            self.assertEqual(release.read_file(self.base / "clean", name), data)
        with self.assertRaises(FileExistsError):
            release.build(self.source, self.base / "clean")

    def test_cli_refusal_has_structured_code(self):
        error = io.StringIO()
        with redirect_stderr(error):
            code = release.main(["build", "--root", str(self.source),
                                 "--output", str(self.source)])
        self.assertEqual(code, 1)
        report = json.loads(error.getvalue())
        self.assertEqual(report["status"], "refused")
        self.assertEqual(report["error_code"], "package_build_failed")
        self.assertIn("Output", report["error"])

    def test_refresh_is_explicit_and_never_rewrites_historical_inventory(self):
        preserved = release.read_file(self.source, "examples/preserved/file-hashes.json")
        (self.source / "new.py").write_bytes(b"new")
        (self.source / "private.txt").write_bytes(b"not included")
        release.refresh_inventory(self.source, ["new.py"])
        self.assertIn("new.py", release.inventory(self.source))
        self.assertNotIn("private.txt", release.inventory(self.source))
        self.assertEqual(release.read_file(self.source, "examples/preserved/file-hashes.json"), preserved)
        (self.source / "new.py").write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            release.build(self.source, self.base / "rejected")
        self.assertFalse((self.base / "rejected").exists())

    def test_unsafe_inventory_names_and_case_collisions_are_rejected_before_output(self):
        original = (self.source / release.INVENTORY).read_bytes()
        for name in ("../escape", "/absolute", "C:/drive", "folder\\file", "x//file", "./file",
                     ".git/config", ".GIT/config", "x/../file", "nul.txt", "a. /b",
                     "file-hashes.json"):
            with self.subTest(name=name):
                entries = json.loads(original)
                entries[name] = "0" * 64
                (self.source / release.INVENTORY).write_bytes(release.json_bytes(entries))
                with self.assertRaises(ValueError):
                    release.build(self.source, self.base / "never-created")
        (self.source / release.INVENTORY).write_bytes(b'{"x":"' + b"0" * 64 + b'","x":"' + b"0" * 64 + b'"}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            release.inventory(self.source)
        entries = json.loads(original)
        entries["version"] = entries["VERSION"]
        (self.source / release.INVENTORY).write_bytes(release.json_bytes(entries))
        with self.assertRaisesRegex(ValueError, "collision"):
            release.inventory(self.source)
        self.assertFalse((self.base / "never-created").exists())

    def test_allowlisted_link_or_linked_output_is_rejected(self):
        real = self.base / "real"
        real.mkdir()
        link = self.source / "linked"
        if os.name == "nt":
            result = subprocess.run([os.environ["ComSpec"], "/c", "mklink", "/J", str(link), str(real)],
                                    capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0)
            self.addCleanup(link.rmdir)
        else:
            link.symlink_to(real, target_is_directory=True)
            self.addCleanup(link.unlink)
        (real / "secret").write_bytes(b"outside allowlist")
        with self.assertRaisesRegex(ValueError, "Links"):
            release.refresh_inventory(self.source, ["linked/secret"])
        with self.assertRaisesRegex(ValueError, "Links"):
            release.build(self.source, link / "output")
        self.assertFalse((real / "output").exists())

    def test_all_host_installs_and_existing_target_refusal_are_real_subprocess_checks(self):
        report = release.check_installs(self.source, self.base / "checks")
        self.assertEqual(set(report["hosts"]), set(release.HOSTS))
        self.assertFalse(report["release_ready"])
        self.assertEqual(report["native_acceptance"], "unverified")
        self.assertEqual(release.read_json(self.base / "checks" / "packaging-checks.json"), report)
        for host in release.HOSTS:
            self.assertEqual(report["hosts"][host]["existing_target_refusal"], "pass")

    def test_migration_reports_modifications_missing_files_untracked_and_versions_without_writes(self):
        installed = self.base / "installed"
        module = release.installer(self.source)
        module["install"](self.source, installed, "copilot")
        skill = installed / ".copilot" / "skills" / "cad-design"
        (skill / "SKILL.md").write_bytes(b"local customization")
        (skill / "VERSION").unlink()
        (skill / "customer.txt").write_bytes(b"preserve me")
        before = release.snapshot(installed)
        # Fail the preview if it tries any file write, directory creation, or installer install.
        original_open = Path.open

        def read_only(path, mode="r", *args, **kwargs):
            if any(flag in mode for flag in "wax+"):
                raise AssertionError(f"Preview attempted write: {path}")
            return original_open(path, mode, *args, **kwargs)

        with patch.object(Path, "open", read_only), patch.object(Path, "mkdir", side_effect=AssertionError):
            report = release.migration_preview(self.source, installed, "copilot")
        by_name = {item["path"]: item for item in report["changes"]}
        self.assertEqual(by_name[".copilot/skills/cad-design/SKILL.md"]["local_state"], "modified")
        self.assertEqual(by_name[".copilot/skills/cad-design/VERSION"]["local_state"], "missing")
        self.assertEqual(report["installed_receipt_version"], "1.0")
        self.assertEqual(report["proposed_version"], "1.0")
        self.assertIn(".copilot/skills/cad-design/customer.txt", report["untracked_skill_files_preserved"])
        self.assertFalse(report["installed_writes"])
        self.assertEqual(release.snapshot(installed), before)
        self.assertFalse((self.base / "nonexistent").exists())
        report = release.migration_preview(self.source, self.base / "nonexistent", "manual")
        self.assertIsNone(report["installed_receipt_version"])
        self.assertFalse((self.base / "nonexistent").exists())

    def test_migration_refuses_receipt_traversal_without_writing(self):
        installed = self.base / "installed"
        release.installer(self.source)["install"](self.source, installed, "manual")
        receipt_path = installed / ".mechanical-design-toolkit" / "manual.json"
        receipt = release.read_json(receipt_path)
        receipt["files"]["../../outside"] = "0" * 64
        receipt_path.write_bytes(release.json_bytes(receipt))
        before = release.snapshot(installed)
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            release.migration_preview(self.source, installed, "manual")
        self.assertEqual(release.snapshot(installed), before)


if __name__ == "__main__":
    unittest.main()
