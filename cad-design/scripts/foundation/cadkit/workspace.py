"""Host-installed workspace anchoring and fail-before-write path preflight.

This is an accidental-drift guard, not a sandbox or proof of host permission.
Arbitrary shell/file modification can bypass it; OS/host permissions remain
authoritative. Uninstalled standalone use is explicitly unbound.
"""

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import stat


CONTRACT = "workspace-binding.json"
PROJECT_POINTER = ".cadkit-workspace.json"
BOUNDARY = "Toolkit drift guard only; mutable files are not permission, approval or a sandbox."


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _json(path):
    with path.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError(f"Workspace metadata exceeds 65536 bytes: {path}")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate workspace metadata key")
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=unique), data


def checked_path(value):
    """Validate lexical Windows hazards and every existing ancestor before resolve."""
    raw = os.fspath(value)
    # Release tooling uses the equivalent extended Win32 spelling for long paths.
    # Normalize only filesystem drive/UNC forms, never device namespaces.
    if raw.startswith("\\\\?\\UNC\\"):
        raw = "\\\\" + raw[8:]
    elif raw.startswith("\\\\?\\"):
        raw = raw[4:]
        if not (len(raw) >= 3 and raw[0].isalpha() and raw[1:3] == ":\\"):
            raise ValueError("Unsupported Windows filesystem namespace")
    if not raw or raw.startswith("\\\\.\\"):
        raise ValueError(f"Workspace paths must use ordinary explicit filesystem paths: {raw!r}")
    windows = PureWindowsPath(raw)
    # Leading slashes retain native POSIX semantics, including the // form.
    if (os.name != "nt" and not raw.startswith("/")
            and (windows.drive or raw.startswith("\\"))):
        raise ValueError("Windows drive or root-relative paths require a Windows host")
    if windows.drive and not windows.root:
        raise ValueError("Drive-relative paths are not supported")
    if windows.root and not windows.drive and os.name == "nt":
        raise ValueError("Root-relative paths need an explicit drive")
    components = windows.parts[1:] if windows.anchor else windows.parts
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                *(f"LPT{i}" for i in range(1, 10))}
    for part in components:
        if (part in (".", "..") or PureWindowsPath(part).is_reserved()
                or any(char in part for char in ':<>"|?*') or part.endswith((" ", "."))
                or part.split(".")[0].upper() in reserved or any(ord(char) < 32 for char in part)):
            raise ValueError(f"Ambiguous/traversal/device path component: {part!r}")
    path = Path(raw).absolute()
    for candidate in (*reversed(path.parents), path):
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0)
                & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
            raise ValueError(f"Workspace path contains link/reparse point: {candidate}")
        if candidate != path and not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"Workspace parent is not a directory: {candidate}")
    return path.resolve()


def _inside(path, root, label):
    if not path.is_relative_to(root):
        raise ValueError(f"{label} escapes installed session workspace {root}: {path}")


def load_contract(path):
    path = checked_path(path)
    value, data = _json(path)
    if (not isinstance(value, dict) or set(value) != {
            "schema_version", "workspace", "skill", "profile", "profile_sha256",
            "scaffold_sha256", "guard_sha256", "boundary"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or value["boundary"] != BOUNDARY):
        raise ValueError("Unsupported installed workspace contract")
    root = checked_path(value["workspace"])
    skill = checked_path(value["skill"])
    profile = checked_path(value["profile"])
    if not root.is_dir():
        raise ValueError("Installed session workspace is missing; reinstall under host approval")
    _inside(skill, root, "Installed toolkit")
    _inside(profile, root, "Installed profile")
    if path != skill / "scripts" / CONTRACT:
        raise ValueError("Installed workspace contract moved; reinstall under host approval")
    files = ((profile, "profile_sha256"), (skill / "scripts" / "new_project.py", "scaffold_sha256"),
             (skill / "scripts" / "foundation" / "cadkit" / "workspace.py", "guard_sha256"))
    for filename, key in files:
        filename = checked_path(filename)
        if _hash(filename.read_bytes()) != value[key]:
            raise ValueError(f"Installed workspace binding changed: {key}; inspect/reinstall, do not bypass")
    return {"status": "bound", "workspace": str(root), "installed_toolkit": str(skill),
            "contract": str(path), "contract_sha256": _hash(data), "boundary": BOUNDARY}


def for_skill(skill):
    skill = checked_path(skill)
    path = skill / "scripts" / CONTRACT
    if path.exists() or path.is_symlink():
        context = load_contract(path)
        if checked_path(context["installed_toolkit"]) != skill:
            raise ValueError("Stale installed toolkit anchor; reinstall after relocation")
        return context
    # A missing contract in an installer-owned layout must not silently unbind.
    for parent in skill.parents:
        receipts = parent / ".mechanical-design-toolkit"
        if receipts.is_dir() and any(receipts.glob("*.json")):
            raise ValueError("Installed workspace contract missing; inspect/reinstall under host approval")
    return {"status": "unbound", "workspace": None, "installed_toolkit": str(skill),
            "contract": None, "contract_sha256": None, "boundary": BOUNDARY}


def preflight(destination, *, context, input_path=None, temporary_paths=()):
    target = checked_path(destination)
    paths = [("Destination", target), ("Command cwd", checked_path(Path.cwd()))]
    if input_path is not None:
        source = checked_path(input_path)
        if not source.is_file():
            raise ValueError(f"Recipe input is not a regular file: {source}")
        paths.append(("Input", source))
    for path in temporary_paths:
        paths.append(("Temporary/staging path", checked_path(path)))
    if context["status"] == "bound":
        current = load_contract(context["contract"])
        if current != context:
            raise ValueError("Installed workspace identity changed during command")
        root = checked_path(context["workspace"])
        for label, path in paths:
            _inside(path, root, label)
    if target.exists():
        raise ValueError(f"Destination already exists; nothing overwritten: {target}")
    return target


def pointer(context):
    if context["status"] != "bound":
        return None
    return {"schema_version": 1, "contract": context["contract"],
            "contract_sha256": context["contract_sha256"]}


def inspect_project(project):
    root = checked_path(project)
    path = root / PROJECT_POINTER
    if not path.exists() and not path.is_symlink():
        return {"status": "unbound", "workspace": None, "project": str(root), "boundary": BOUNDARY}
    path = checked_path(path)
    value, _data = _json(path)
    if (not isinstance(value, dict) or set(value) != {"schema_version", "contract", "contract_sha256"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1):
        raise ValueError("Invalid generated-project workspace pointer")
    context = load_contract(value["contract"])
    reasons = []
    if context["contract_sha256"] != value["contract_sha256"]:
        reasons.append("installed_contract_changed")
    if not root.is_relative_to(checked_path(context["workspace"])):
        reasons.append("project_outside_workspace")
    if not checked_path(Path.cwd()).is_relative_to(checked_path(context["workspace"])):
        reasons.append("cwd_outside_workspace")
    return {"status": "stale" if reasons else "bound", "workspace": context["workspace"],
            "project": str(root), "contract_sha256": context["contract_sha256"],
            "reasons": reasons, "boundary": BOUNDARY}
