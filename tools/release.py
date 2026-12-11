"""Allowlisted release preparation; never updates an installed runtime."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import stat
import subprocess
import sys
import uuid


HOSTS = ("copilot", "opencode", "openai", "manual")
INVENTORY = "file-hashes.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def check_path(path):
    path = Path(path).absolute()
    if os.name == "nt" and not str(path).startswith("\\\\?\\"):
        raw = str(path)
        path = Path("\\\\?\\UNC\\" + raw[2:] if raw.startswith("\\\\") else "\\\\?\\" + raw)
    for candidate in (*reversed(path.parents), path):
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        ):
            raise ValueError(f"Links/reparse points refused: {candidate}")
        if candidate != path and not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"Non-directory parent: {candidate}")
    return path


def relative_name(name):
    if not isinstance(name, str) or not name or "\\" in name or ":" in name:
        raise ValueError(f"Unsafe relative path: {name!r}")
    parts = name.split("/")
    if PurePosixPath(name).is_absolute() or any(
        p in ("", ".", "..") or p.endswith((" ", ".")) for p in parts
    ):
        raise ValueError(f"Unsafe relative path: {name!r}")
    if any(p.casefold() in (".git", "__pycache__", ".venv") for p in parts):
        raise ValueError(f"Development/private path refused: {name!r}")
    if any(re.match(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", p, re.I) for p in parts):
        raise ValueError(f"Reserved path refused: {name!r}")
    if any(any(c in p for c in '<>"|?*\x00') or any(ord(c) < 32 for c in p) for p in parts):
        raise ValueError(f"Unsafe relative path: {name!r}")
    return Path(*parts)


def read_json(path):
    check_path(path)

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique)


def inventory(root):
    root = check_path(root)
    entries = read_json(root / INVENTORY)
    if not isinstance(entries, dict) or not entries:
        raise ValueError("Inventory must be a nonempty object")
    seen = set()
    for name, value in entries.items():
        relative_name(name)
        folded = name.casefold()
        if folded == INVENTORY or folded in seen:
            raise ValueError(f"Self-reference or case collision: {name}")
        seen.add(folded)
        if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
            raise ValueError(f"Invalid SHA256: {name}")
    return entries


def read_file(root, name):
    path = check_path(Path(root) / relative_name(name))
    if not path.is_file():
        raise ValueError(f"Not a regular package file: {name}")
    return path.read_bytes()


def refresh_inventory(root, include=()):
    """Rehash the existing explicit allowlist plus individually named additions."""
    root = check_path(root)
    entries = inventory(root)
    original_names = set(entries)
    for name in include:
        relative_name(name)
        if name.casefold() == INVENTORY:
            raise ValueError("Inventory cannot include itself")
        entries[name] = "0" * 64
    if len({n.casefold() for n in entries}) != len(entries):
        raise ValueError("Case-colliding inventory paths")
    updated = {name: digest(read_file(root, name)) for name in sorted(entries)}
    target = check_path(root / INVENTORY)
    # Only the top-level inventory is rewritten. Historical inventories are data.
    pending = root / f".file-hashes-{uuid.uuid4().hex}.pending"
    try:
        with pending.open("xb") as stream:
            stream.write(json_bytes(updated))
        check_path(target)
        pending.replace(target)
    finally:
        if pending.exists():
            pending.unlink()
    return {"status": "inventory_refreshed", "files": len(updated),
            "added": sorted(set(include) - original_names)}


def package_content(root):
    root = check_path(root)
    entries = inventory(root)
    content = {}
    for name, expected in entries.items():
        data = read_file(root, name)
        if digest(data) != expected:
            raise ValueError(f"Inventory mismatch: {name}; refresh explicitly after review")
        content[name] = data
    content[INVENTORY] = read_file(root, INVENTORY)
    return content


def package_binding(root):
    content = package_content(root)
    return digest(json_bytes({name: digest(data) for name, data in content.items()}))


def installer(root):
    # The unmodified verifier remains authoritative for a clean distribution.
    package_content(root)
    module = runpy.run_path(str(Path(root) / "install.py"))
    module["verified_package"](Path(root))
    return module


def fresh_directory(path):
    path = check_path(path)
    if path.exists():
        raise FileExistsError(f"Output already exists; choose a fresh path: {path}")
    path.mkdir(parents=True)
    return path


def build(root, output):
    root = check_path(root)
    output = check_path(output)
    content = package_content(root)
    if root == output or root.is_relative_to(output):
        raise ValueError("Output must not contain the source")
    for name in content:
        source = root / relative_name(name)
        if source == output or source.is_relative_to(output):
            raise ValueError("Output overlaps an allowlisted source file")
    output = fresh_directory(output)
    for name, data in content.items():
        target = output / relative_name(name)
        check_path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
    installer(output)
    return {"status": "clean_package_built", "files": len(content),
            "package": str(output), "package_sha256": package_binding(output),
            "native_acceptance": "unverified"}


def snapshot(root):
    result = {}
    root = check_path(root)
    for parent, directories, files in os.walk(root, followlinks=False):
        for name in directories:
            check_path(Path(parent) / name)
        for name in files:
            path = check_path(Path(parent) / name)
            result[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    return result


def check_installs(package, output):
    package = check_path(package)
    module = installer(package)
    manifest, _ = module["verified_package"](package)
    if set(manifest["hosts"]) != set(HOSTS):
        raise ValueError("Expected exactly the four supported host layouts")
    output = check_path(output)
    if package == output or package.is_relative_to(output) or output.is_relative_to(package):
        raise ValueError("Install checks must be outside the package")
    fresh_directory(output)
    results = {}
    for host in HOSTS:
        destination = output / host
        command = [sys.executable, "-B", str(package / "install.py"),
                   "--host", host, "--destination", str(destination)]
        first = subprocess.run(command, capture_output=True, text=True, timeout=120)
        if first.returncode:
            raise ValueError(f"{host} installation failed: {first.stderr}")
        receipt = read_json(destination / ".mechanical-design-toolkit" / f"{host}.json")
        _, _, plan, _ = module["plan_install"](package, output / f"plan-{host}", host)
        for name, data in plan.items():
            if read_file(destination, name.as_posix()) != data:
                raise ValueError(f"{host} installed bytes differ: {name}")
        if receipt["execution_capabilities_verified"] is not False:
            raise ValueError(f"{host} receipt claims untested native capabilities")
        before = snapshot(destination)
        second = subprocess.run(command, capture_output=True, text=True, timeout=120)
        if second.returncode == 0 or "conflict" not in second.stderr.lower():
            raise ValueError(f"{host} did not explicitly refuse an existing target")
        if snapshot(destination) != before:
            raise ValueError(f"{host} refusal modified installed files")
        results[host] = {"install": "pass", "byte_comparison": "pass", "existing_target_refusal": "pass"}
    report = {"schema_version": 1, "status": "packaging_pass",
              "package_sha256": package_binding(package), "hosts": results,
              "native_acceptance": "unverified", "release_ready": False}
    (output / "packaging-checks.json").write_bytes(json_bytes(report))
    return report


def migration_preview(package, destination, host):
    package = check_path(package)
    destination = check_path(destination)
    module = installer(package)
    manifest, content = module["verified_package"](package)
    receipt_path = destination / ".mechanical-design-toolkit" / f"{host}.json"
    receipt = read_json(receipt_path) if receipt_path.exists() else None
    if receipt is not None and (
        not isinstance(receipt, dict)
        or receipt.get("host") != host or receipt.get("toolkit") != manifest["name"]
        or not isinstance(receipt.get("files"), dict)
    ):
        raise ValueError("Invalid or mismatched installation receipt")
    execution = receipt.get("requested_execution") if receipt else None
    # Plan against a nonexistent lexical destination, never the existing installation.
    plan_root = package.parent / ("preview-only-" + digest(str(destination).encode())[:16])
    if plan_root.exists():
        raise ValueError("Preview planning sentinel already exists")
    _, _, plan, _ = module["plan_install"](package, plan_root, host, execution)
    proposed = {name.as_posix(): data for name, data in plan.items()
                if name.parts[0] != ".mechanical-design-toolkit"}
    old_files = receipt["files"] if receipt else {}
    for name, expected in old_files.items():
        relative_name(name)
        if not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected):
            raise ValueError(f"Invalid receipt hash: {name}")
    seen = set()
    changes = []
    for name in sorted(set(old_files) | set(proposed)):
        if name.casefold() in seen:
            raise ValueError(f"Case-colliding installed paths: {name}")
        seen.add(name.casefold())
        target = check_path(destination / relative_name(name))
        current = digest(target.read_bytes()) if target.is_file() else None
        if target.exists() and not target.is_file():
            raise ValueError(f"Installed file is not regular: {name}")
        previous = old_files.get(name)
        wanted = digest(proposed[name]) if name in proposed else None
        action = ("remove_candidate" if wanted is None else "add" if current is None
                  else "unchanged" if current == wanted else "replace_candidate")
        changes.append({"path": name, "installed_sha256": current, "receipt_sha256": previous,
                        "proposed_sha256": wanted, "proposed_action": action,
                        "local_state": "untracked" if previous is None else "missing" if current is None
                        else "modified" if previous != current else "matches_receipt"})
    skills = {manifest["hosts"][host]["skill"]}
    if receipt and isinstance(receipt.get("skill"), str):
        relative_name(receipt["skill"])
        skills.add(receipt["skill"])
    runtime_versions = []
    known = set(old_files) | set(proposed)
    untracked = []
    for skill in sorted(skills):
        skill_root = check_path(destination / relative_name(skill))
        if skill_root.exists():
            for name in snapshot(skill_root):
                full = f"{skill}/{name}"
                if full not in known:
                    untracked.append(full)
            for marker in ("VERSION", "toolkit.json", "scripts/foundation/cadkit/__init__.py"):
                path = skill_root / relative_name(marker)
                if path.is_file():
                    data = read_file(skill_root, marker)
                    if marker == "VERSION":
                        version = data.decode("utf-8").strip()
                    elif marker == "toolkit.json":
                        version = read_json(path).get("version")
                    else:
                        match = re.search(r"""(?m)^__version__\s*=\s*['"]([^'"]+)['"]""",
                                          data.decode("utf-8"))
                        version = match[1] if match else None
                    runtime_versions.append({"path": f"{skill}/{marker}", "sha256": digest(data),
                                             "observed_version": version})
    return {"schema_version": 1, "status": "preview_only", "installed_writes": False,
            "host": host, "installed_receipt_version": receipt.get("version") if receipt else None,
            "proposed_version": manifest["version"], "runtime_markers": runtime_versions,
            "installed_runtime_versions": sorted({r["observed_version"] for r in runtime_versions
                                                  if isinstance(r["observed_version"], str)}),
            "runtime_version_status": "observed_marker" if any(r["observed_version"] for r in runtime_versions)
            else "unknown_no_version_marker",
            "runtime_version_note": "Receipt identifies installed toolkit version; marker bytes are observations, not proof of provenance.",
            "proposed_package_sha256": package_binding(package), "changes": changes,
            "untracked_skill_files_preserved": sorted(untracked),
            "receipt_change": "would require a new receipt after a separately approved migration",
            "next_step": "No migration is performed. Back up/custom-review changes; install into a fresh approved workspace."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    refresh = commands.add_parser("inventory", help="Refresh only existing entries plus explicit files")
    refresh.add_argument("--root", type=Path, default=Path(__file__).absolute().parents[1])
    refresh.add_argument("--include", action="append", default=[], metavar="FILE")
    make = commands.add_parser("build", help="Copy only hash-verified inventory entries")
    make.add_argument("--root", type=Path, default=Path(__file__).absolute().parents[1])
    make.add_argument("--output", type=Path, required=True)
    check = commands.add_parser("check", help="Four fresh installs and unchanged existing-target refusal")
    check.add_argument("--package", type=Path, required=True)
    check.add_argument("--output", type=Path, required=True)
    preview = commands.add_parser("migration-preview", help="Read-only comparison; never applies")
    preview.add_argument("--package", type=Path, required=True)
    preview.add_argument("--destination", type=Path, required=True)
    preview.add_argument("--host", choices=HOSTS, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "inventory":
            result = refresh_inventory(args.root, args.include)
        elif args.command == "build":
            result = build(args.root, args.output)
        elif args.command == "check":
            result = check_installs(args.package, args.output)
        else:
            result = migration_preview(args.package, args.destination, args.host)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        codes = {"inventory": "inventory_refresh_failed", "build": "package_build_failed",
                 "check": "installation_check_failed", "migration-preview": "migration_preview_failed"}
        print(json.dumps({"status": "refused", "error_code": codes[args.command],
                          "error": str(error)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
