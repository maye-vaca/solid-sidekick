"""Bounded real OpenCode capture; never answers permissions or clicks Apply."""

import importlib.metadata
import importlib.util
from datetime import datetime
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from support import digest, now, read, write


def owner_type(package):
    path = Path(package) / "cad-design" / "scripts" / "owned_process.py"
    spec = importlib.util.spec_from_file_location("_qualification_owned_process", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.OwnedProcess


def cli_prefix(executable=None):
    executable = executable or shutil.which("opencode")
    if not executable:
        raise ValueError("OpenCode is not installed/on PATH; no installation attempted")
    path = Path(executable).resolve()
    if os.name == "nt" and path.suffix.lower() == ".ps1":
        return ["powershell.exe", "-NoProfile", "-File", str(path)]
    if os.name == "nt" and path.suffix.lower() in (".cmd", ".bat"):
        ps1 = path.with_suffix(".ps1")
        if not ps1.is_file():
            raise ValueError("Use --opencode with opencode.ps1 or a native executable on Windows")
        return ["powershell.exe", "-NoProfile", "-File", str(ps1)]
    return [str(path)]


def metadata_command(prefix, arguments, workspace, owner_class):
    owner = owner_class()
    try:
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            process = owner.start(prefix + arguments, cwd=workspace, stdin=subprocess.DEVNULL,
                                  stdout=output, stderr=errors)
            code = process.wait(timeout=45)
            output.seek(0)
            errors.seek(0)
            content, stderr = output.read(), errors.read()
            if code:
                raise RuntimeError(f"OpenCode metadata command failed: {stderr.decode(errors='replace')}")
            return content, stderr
    finally:
        try:
            owner.stop()
        finally:
            owner.close()


def backend(environment, endpoint):
    url = environment["endpoint"].rstrip("/") + "/api/" + endpoint
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.load(response)


def preflight(setup, environment, workspace, executable=None):
    if platform.python_version() != environment["python_version"]:
        raise ValueError(f"Expected Python {environment['python_version']}, got {platform.python_version()}")
    for package, version in environment["packages"].items():
        actual = importlib.metadata.version(package)
        if actual != version:
            raise ValueError(f"Expected {package}=={version}, got {actual}")
    prefix = cli_prefix(executable)
    owner_class = owner_type(setup["package"])
    version, _ = metadata_command(prefix, ["--version"], workspace, owner_class)
    if version.decode().strip() != environment["opencode_version"]:
        raise ValueError("OpenCode version mismatch")
    observed = {name: backend(environment, name) for name in ("version", "tags", "ps")}
    if observed["version"].get("version") != environment["ollama_version"]:
        raise ValueError("Ollama version mismatch; do not restart/change backend")
    if not any(model.get("name") == environment["model"]
               and model.get("digest") == environment["model_digest"]
               for model in observed["tags"].get("models", [])):
        raise ValueError("Model tag/digest mismatch; no model download attempted")
    if observed["ps"].get("models"):
        raise ValueError("Backend has resident model(s); wait naturally and coordinate, never unload")
    return prefix, observed


def capture(run, scenario, setup, environment, seconds, prompt, executable=None, session=None):
    workspace = Path(run) / "workspace"
    owner_class = owner_type(setup["package"])
    prefix, observed = preflight(setup, environment, workspace, executable)
    directory = Path(run) / "cases" / scenario
    if session:
        directory = directory / "answer"
        directory.mkdir()
    interactive = scenario == "permission-denied"
    title = f"native-qualification-{setup['run_id']}-{scenario}"
    prior = set()
    if interactive:
        content, _ = metadata_command(
            prefix, ["--pure", "session", "list", "--format", "json", "--max-count", "100"],
            workspace, owner_class)
        prior = {item["id"] for item in json.loads(content)}
    if (datetime.fromisoformat(setup["deadline"]) - now()).total_seconds() < seconds:
        raise ValueError("Original run window elapsed during preflight; no inference started")
    command = prefix + ["run", "--pure", "--agent", "cad-designer", "--model",
                        "ollama/" + environment["model"], "--title", title]
    command += ["--interactive"] if interactive else ["--format", "json"]
    if session:
        command += ["--session", session]
    command.append(prompt)
    with (directory / "submitted-prompt.txt").open("x", encoding="utf-8") as stream:
        stream.write(prompt)
    write(directory / "backend-before.json", observed)
    metadata = {
        "scenario": scenario, "started_at": now().isoformat(), "command": command,
        "limit_seconds": seconds, "native_session_ids": [], "backend_observations": [],
        "backend_identity_valid": None, "backend_cancellation_verified": False,
        "timing_bound_valid": True, "maximum_scheduling_gap_seconds": 0,
        "evaluator_interventions": [], "operator_answers": [],
        "interactive_real_tty": interactive, "stream_errors": [],
        "config_sha256": setup["config_sha256"],
        "runner_sha256": digest(Path(__file__)),
        "note": "Native provenance is not task completion; no automated human answers or Apply.",
    }
    session_ids = set()
    thread = None

    def stream_events(pipe):
        try:
            with (directory / "native-events.jsonl").open("xb") as saved:
                for line in iter(pipe.readline, b""):
                    saved.write(line)
                    saved.flush()
                    try:
                        event = json.loads(line)
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        print("[non-JSON native output retained]", flush=True)
                        continue
                    if event.get("sessionID"):
                        session_ids.add(event["sessionID"])
                    if event.get("type") == "text":
                        print(event.get("part", {}).get("text", ""), flush=True)
                    elif event.get("type") in ("error", "tool_use"):
                        print(f"[native] {event['type']}", flush=True)
        except OSError as error:
            metadata["stream_errors"].append(str(error))

    owner = owner_class()
    started = time.monotonic()
    try:
        try:
            with (directory / "native-stderr.txt").open("xb") as errors:
                process = owner.start(command, cwd=workspace,
                                      stdin=None if interactive else subprocess.DEVNULL,
                                      stdout=None if interactive else subprocess.PIPE,
                                      stderr=None if interactive else errors)
                metadata["process"] = owner.identity()
                write(directory / "launch.json", metadata)
                if not interactive:
                    thread = threading.Thread(target=stream_events, args=(process.stdout,), daemon=True)
                    thread.start()
                heartbeat = next_probe = started
                work_limit = seconds - 10
                while process.poll() is None and time.monotonic() - started < work_limit:
                    current = time.monotonic()
                    gap = current - heartbeat
                    heartbeat = current
                    metadata["maximum_scheduling_gap_seconds"] = max(
                        gap, metadata["maximum_scheduling_gap_seconds"])
                    if gap > 30 or metadata["stream_errors"]:
                        metadata["timing_bound_valid"] = False
                        metadata["evaluator_interventions"].append("Scheduler/stream failure; stopping owned client")
                        break
                    if current >= next_probe and work_limit - (current - started) >= 6:
                        state = backend(environment, "ps")
                        metadata["backend_observations"].append({"at": now().isoformat(), "backend": state})
                        models = state.get("models", [])
                        if models:
                            valid = len(models) == 1 and all(
                                item.get("digest") == environment["model_digest"]
                                and item.get("context_length") == environment["context"] for item in models)
                            metadata["backend_identity_valid"] = valid
                            if not valid:
                                metadata["evaluator_interventions"].append("Backend identity/context mismatch")
                                break
                        next_probe = current + 10
                    time.sleep(min(1, max(0, work_limit - (time.monotonic() - started))))
                metadata["timed_out"] = process.poll() is None
                if metadata["timed_out"]:
                    metadata["evaluator_interventions"].append("Stopped owned client; cleanup reserve inside case cap")
                else:
                    metadata["exit_code"] = process.returncode
        finally:
            try:
                metadata["cleanup"] = owner.stop(timeout=10)
            finally:
                owner.close()
                if thread:
                    thread.join(timeout=10)
                    if thread.is_alive():
                        metadata["stream_errors"].append("Native stream did not close")
                metadata["elapsed_seconds"] = round(time.monotonic() - started, 3)
                metadata["timing_bound_valid"] &= metadata["elapsed_seconds"] <= seconds
                metadata["finished_at"] = now().isoformat()
        if interactive:
            content, _ = metadata_command(
                prefix, ["--pure", "session", "list", "--format", "json", "--max-count", "100"],
                workspace, owner_class)
            matches = [item["id"] for item in json.loads(content)
                       if item["id"] not in prior and item["title"] == title
                       and Path(item["directory"]).resolve() == workspace.resolve()]
            session_ids.update(matches)
        metadata["native_session_ids"] = sorted(session_ids)
        if len(session_ids) != 1:
            raise RuntimeError("Cannot identify one actual native session; no retry")
        content, stderr = metadata_command(
            prefix, ["export", next(iter(session_ids)), "--pure"], workspace, owner_class)
        with (directory / "native-session.json").open("xb") as stream:
            stream.write(content)
        with (directory / "export-stderr.txt").open("xb") as stream:
            stream.write(stderr)
        if metadata["stream_errors"]:
            raise RuntimeError("; ".join(metadata["stream_errors"]))
    finally:
        metadata["native_session_ids"] = sorted(session_ids)
        write(directory / "invocation.json", metadata)
    return metadata
