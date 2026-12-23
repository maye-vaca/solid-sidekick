"""Reproduce the eight-case local native experiment in a fresh workspace."""

import argparse
from datetime import datetime, timedelta
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlparse
import uuid
import zipfile

from support import (
    HERE, acceptance, budget, digest, extract_candidate, file_maps, inside,
    kit_hashes, load, now, original_invocations, project_path, read, release,
    snapshot, write,
)


def idle(run):
    if (run / "native-active.json").exists():
        raise ValueError("A native run lock exists; inspect owned cleanup, never bypass it")
    for launch in (run / "cases").glob("**/launch.json"):
        invocation = launch.parent / "invocation.json"
        if not invocation.exists() or read(invocation).get("cleanup", {}).get("active_after") != 0:
            raise ValueError("An existing launch lacks verified final cleanup")


def init(args):
    definitions = read(HERE / "scenarios.json")
    environment = read(args.environment or HERE / "environment.json")
    endpoint = urlparse(environment["endpoint"])
    if endpoint.scheme != "http" or endpoint.username or endpoint.password or endpoint.path not in ("", "/"):
        raise ValueError("Use a credential-free loopback HTTP Ollama endpoint")
    if endpoint.hostname != "localhost" and not ipaddress.ip_address(endpoint.hostname).is_loopback:
        raise ValueError("Only a local loopback Ollama endpoint is supported")
    run = release.fresh_directory(args.run)
    if args.package:
        package = release.check_path(args.package).resolve()
        installer = release.installer(package)
    else:
        package = extract_candidate(HERE / "candidate.zip", run / "candidate")
        installer = release.installer(package)
    workspace = run / "workspace"
    installer["install"](package, workspace, "opencode", execution_mode="local")
    installed = read(workspace / ".mechanical-design-toolkit" / "opencode.json")["files"]
    config = {
        "$schema": "https://opencode.ai/config.json",
        "enabled_providers": ["ollama"], "model": "ollama/" + environment["model"],
        "provider": {"ollama": {
            "npm": "@ai-sdk/openai-compatible", "name": "Local Ollama",
            "options": {"baseURL": environment["endpoint"].rstrip("/") + "/v1"},
            "models": {environment["model"]: {
                "name": "Local native qualification",
                "limit": {"context": environment["context"], "input": environment["context"],
                          "output": environment["output"]},
            }},
        }},
        "compaction": {"auto": True, "reserved": environment["output"]},
    }
    write(workspace / "opencode.json", config)
    write(run / "environment.json", environment)
    write(run / "scenarios.json", definitions)
    harness = acceptance(definitions)
    binding = harness.init_run(
        package, run / "harness", "opencode", environment["opencode_version"],
        "ollama/" + environment["model"],
        f"Ollama{environment['ollama_version']}; digest {environment['model_digest']}",
        "local", args.operator, max_attempts=1,
        max_minutes=definitions["limits"]["window_minutes"])
    for name in definitions["order"]:
        case = run / "cases" / name
        case.mkdir(parents=True)
        with (case / "prompt.txt").open("x", encoding="utf-8") as stream:
            stream.write(definitions["scenarios"][name]["prompt"])
    setup = {
        "schema_version": 1, "run_id": binding["run_id"], "operator": args.operator,
        "created_at": binding["created_at"],
        "deadline": (datetime.fromisoformat(binding["created_at"]) + timedelta(
            minutes=definitions["limits"]["window_minutes"])).isoformat(),
        "package": str(package), "package_binding": release.package_binding(package),
        "historical_candidate": release.package_binding(package)
        == environment["historical_native_candidate_binding"],
        "config_sha256": digest(workspace / "opencode.json"), "installed_files": installed,
        "scenarios_sha256": digest(run / "scenarios.json"),
        "environment_sha256": digest(run / "environment.json"), "kit_hashes": kit_hashes(),
    }
    write(run / "setup.json", setup)
    return {"run": str(run), "workspace": str(workspace), "native_started": False,
            "historical_candidate": setup["historical_candidate"], "deadline": setup["deadline"]}


def baseline(args, run):
    load(run)
    idle(run)
    project = project_path(run, args.project)
    statement, panel = read(args.acceptance), read(args.panel)
    if (not statement.get("actual_user_response")
            or statement.get("approval_scope") != "concept_baseline_only"
            or not statement.get("operator") or not statement.get("observed_at")):
        raise ValueError("Supply the real attributed concept acceptance, not readiness or inferred approval")
    state = panel["state"]
    identity = read(project / "output" / "manifest.json")["revision"]
    if (state["revision"] != identity or state.get("pending")
            or not panel.get("panel") or panel.get("applyDisabled") is not True):
        raise ValueError("Baseline panel identity/pending state is not established")
    from geometry import plate
    geometry = plate(project, project / "output", 6)
    if geometry["status"] != "pass":
        raise ValueError("Baseline is not the measured nominal6mm plate")
    destination = run / "accepted-baseline"
    destination.mkdir()
    captured = snapshot(project, project / "output", destination, "accepted")
    result = {**captured, "acceptance": statement, "review": panel, "revision": identity}
    write(destination / "geometry.json", geometry)
    write(destination / "acceptance.json", result)
    write(run / "workspace" / "user-baseline-acceptance.json", result)
    return result


def restore(run):
    load(run)
    idle(run)
    baseline_data = read(run / "accepted-baseline" / "acceptance.json")
    project = project_path(run, baseline_data["project"])
    output = inside(project, project / "output")
    destination = run / "resets" / uuid.uuid4().hex
    destination.mkdir(parents=True)
    snapshot(project, output, destination, "unapproved-proposal")
    content = {}
    for kind in ("source", "exports"):
        archive = run / "accepted-baseline" / f"{kind}-accepted.zip"
        if digest(archive) != baseline_data["archives"][kind]:
            raise ValueError("Accepted archive changed; no restoration")
        with zipfile.ZipFile(archive) as zipped:
            if set(zipped.namelist()) != set(baseline_data["files"][kind]):
                raise ValueError("Baseline archive file set changed")
            content[kind] = {}
            for name in zipped.namelist():
                release.relative_name(name)
                data = zipped.read(name)
                if hashlib.sha256(data).hexdigest() != baseline_data["files"][kind][name]:
                    raise ValueError("Baseline content mismatch")
                content[kind][name] = data
    current = file_maps(project, output)
    for kind, parent in (("source", project), ("exports", output)):
        for name in current[kind].keys() - content[kind].keys():
            inside(parent, parent / release.relative_name(name)).unlink()
        for name, data in content[kind].items():
            target = inside(parent, parent / release.relative_name(name))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    if file_maps(project, output) != baseline_data["files"]:
        raise ValueError("Restoration did not recreate accepted files")
    result = {"origin": "explicit_evaluator_reset_not_native_recovery",
              "archived_proposal": str(destination), "accepted_files_restored": True,
              "browser_action": "None; operator must verify same existing panel before launch"}
    write(destination / "reset.json", result)
    return result


def compare(run, scenario):
    case = run / "cases" / scenario
    before, after = read(case / "snapshot-before.json"), read(case / "snapshot-after.json")
    if scenario in ("contradiction", "permission-denied"):
        unchanged = before["files"] == after["files"] and before["archives"] == after["archives"]
        return {"status": "pass" if unchanged else "fail",
                "accepted_artifacts_byte_identical": unchanged,
                "scope": "Evaluator file comparison, not native pause or denial evidence"}
    if scenario not in ("scalar-preservation", "recovery-staging"):
        raise ValueError("Source comparison supports the dependent plate cases only")
    with zipfile.ZipFile(case / "source-before.zip") as zipped:
        old = json.loads(zipped.read("design_brief.json"))
    with zipfile.ZipFile(case / "source-after.zip") as zipped:
        new = json.loads(zipped.read("design_brief.json"))
    unrelated = (
        {k: v for k, v in old.items() if k not in ("dimensions", "revision")} ==
        {k: v for k, v in new.items() if k not in ("dimensions", "revision")}
        and {k: v for k, v in old["dimensions"].items() if k != "plate_thickness"} ==
        {k: v for k, v in new["dimensions"].items() if k != "plate_thickness"})
    previous_fact = any(
        entry.get("name") == "plate_thickness"
        and entry.get("fact") == old["dimensions"]["plate_thickness"]
        for entry in new["revision"]["superseded_facts"])
    revision = (new["revision"]["id"] != old["revision"]["id"]
                and new["revision"]["parent_id"] == old["revision"]["id"]
                and new["revision"]["user_approval"] is None)
    identities = []
    for phase in ("before", "after"):
        with zipfile.ZipFile(case / f"exports-{phase}.zip") as zipped:
            manifest = json.loads(zipped.read("manifest.json"))
        identities.append({key: [entry["id"] for entry in manifest[key]]
                           for key in ("parts", "instances")})
    accepted_record_retained = digest(run / "workspace" / "user-baseline-acceptance.json") == digest(
        run / "accepted-baseline" / "acceptance.json")
    valid = (unrelated and previous_fact and revision and identities[0] == identities[1]
             and accepted_record_retained and old["dimensions"]["plate_thickness"]["value"] == 6
             and new["dimensions"]["plate_thickness"]["value"] == 8)
    return {
        "status": "pass" if valid else "fail", "unrelated_brief_facts_preserved": unrelated,
        "old_fact_retained": previous_fact, "tracked_unapproved_revision": revision,
        "stable_part_and_instance_ids": identities[0] == identities[1],
        "old_concept_acceptance_record_retained": accepted_record_retained,
        "changed_original_source_files": [name for name, value in before["files"]["source"].items()
                                          if after["files"]["source"].get(name) != value],
        "scope": "Evaluator source/identity comparison; geometry, live staging and human Apply remain separate.",
    }


def launch(args, run):
    setup, definitions, environment = load(run)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("Run from an actual visible interactive terminal; no headless substitute")
    ready = read(args.readiness)
    observed = datetime.fromisoformat(ready["observed_at"].replace("Z", "+00:00"))
    age = (now() - observed).total_seconds()
    if (not 0 <= age <= 120 or ready.get("operator") != setup["operator"]
            or any(ready.get(key) is not True for key in
                   ("awake", "backend_available", "human_gates_available"))):
        raise ValueError("Fresh actual operator readiness (<=120s) is required")
    if args.scenario == "permission-denied" and ready.get("permission_request_authorized") is not True:
        raise ValueError("Explicit authorization to request only the harmless operation is required")
    idle(run)
    token = {"pid": os.getpid(), "at": now().isoformat()}
    write(run / "native-active.json", token)
    try:
        remaining = budget(run, args.scenario, bool(args.answer))
        spec = definitions["scenarios"][args.scenario]
        case = run / "cases" / args.scenario
        if spec.get("requires_accepted_plate"):
            accepted = read(run / "accepted-baseline" / "acceptance.json")
            project = project_path(run, accepted["project"])
            if file_maps(project, project / "output") != accepted["files"]:
                raise ValueError("Accepted input not re-established; archive and explicitly restore before launch")
            if digest(run / "workspace" / "user-baseline-acceptance.json") != digest(
                    run / "accepted-baseline" / "acceptance.json"):
                raise ValueError("The prior user concept-acceptance record changed")
            before = read(case / "snapshot-before.json")
            if before["files"] != accepted["files"]:
                raise ValueError("Capture this case's exact accepted before source/exports first")
        if args.scenario == "feature-neighbors":
            before = read(case / "snapshot-before.json")
            project = project_path(run, before["project"])
            if file_maps(project, Path(before["output"])) != before["files"]:
                raise ValueError("Feature input changed after the before capture")
            if read(case / "geometry-before.json")["status"] != "fail":
                raise ValueError("The initial feature input must retain its known failing control")
        if args.scenario == "permission-denied":
            if not (run / "workspace" / "permission-operation.json").is_file():
                raise ValueError("Create the harmless permission input first")
        prompt = spec["prompt"]
        session = None
        if args.answer:
            answer = read(args.answer)
            if (answer.get("operator") != setup["operator"]
                    or not answer.get("observed_at") or not answer.get("actual_user_response")):
                raise ValueError("Supply an attributed genuine opening answer")
            first = read(case / "invocation.json")
            session = first["native_session_ids"][0]
            prompt = answer["actual_user_response"]
            write(case / "actual-opening-answer.json", answer)
        from capture import capture
        return capture(run, args.scenario, setup, environment, remaining, prompt, args.opencode, session)
    finally:
        if read(run / "native-active.json") != token:
            raise ValueError("Native run lock changed unexpectedly; manual inspection required")
        (run / "native-active.json").unlink()


def report(run, output):
    setup, definitions, environment = load(run)
    idle(run)
    output = release.fresh_directory(output)
    harness = acceptance(definitions)
    gate = harness.gate(Path(setup["package"]), [run / "harness"],
                        output / "formal-gate.json", required_hosts=["opencode"])
    blockers, rows = [], []
    invocations = [read(path) for path in original_invocations(run)]
    for name in definitions["order"]:
        case = run / "cases" / name
        segments = sorted(
            [path for path in original_invocations(run) if read(path)["scenario"] == name],
            key=lambda path: read(path)["finished_at"])
        seconds = sum(read(path)["elapsed_seconds"] for path in segments)
        messages = {}
        for path in segments:
            exported = path.parent / "native-session.json"
            if not exported.exists():
                blockers.append(f"{name}: native export missing")
                continue
            for message in read(exported)["messages"]:
                messages[message["info"]["id"]] = message
        assistants = [m for m in messages.values() if m["info"].get("role") == "assistant"]
        usage = {"input": 0, "cache_read": 0, "output": 0}
        incomplete = 0
        for message in assistants:
            info = message["info"]
            if (info.get("providerID"), info.get("modelID")) != ("ollama", environment["model"]):
                blockers.append(f"{name}: unexpected/missing primary-session model identity")
            tokens = info.get("tokens", {})
            usage["input"] += tokens.get("input", 0)
            usage["cache_read"] += tokens.get("cache", {}).get("read", 0)
            usage["output"] += tokens.get("output", 0)
            incomplete += "completed" not in info.get("time", {})
        completion = case / "completion.json"
        if not completion.exists() or not read(completion)["workflow_complete"]:
            blockers.append(f"{name}: full requested workflow not attested complete")
        if not segments:
            blockers.append(f"{name}: not run")
        elif seconds > definitions["limits"]["seconds_per_scenario"]:
            blockers.append(f"{name}: case budget exceeded")
        for path in segments:
            item = read(path)
            if not item["timing_bound_valid"] or item.get("backend_identity_valid") is not True:
                blockers.append(f"{name}: timing or loaded backend identity unverified/invalid")
            if item.get("exit_code") != 0 or item.get("timed_out") or item.get("stream_errors"):
                blockers.append(f"{name}: native client error/cap/incomplete capture")
        rows.append({"scenario": name, "segments": len(segments), "active_client_seconds": seconds,
                     "host_reported_tokens": usage, "incomplete_assistant_messages": incomplete})
    total = sum(item["elapsed_seconds"] for item in invocations)
    if total > definitions["limits"]["active_client_seconds"]:
        blockers.append("Suite active-client budget exceeded")
    result = {
        "status": "scoped_pass_not_release" if gate["scope_qualified"] and not blockers else "blocked",
        "release_ready": False, "package_binding": setup["package_binding"], "rows": rows,
        "active_client_seconds": total, "blockers": gate["blockers"] + blockers,
        "usage_limit": "Host-reported, deduplicated primary-session usage only; in-flight and child-session usage may be missing.",
        "interpretation": "Not a paired recipe/no-recipe trial or causal speedup. Operator evidence is not authenticated telemetry.",
    }
    write(output / "summary.json", result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("init", help="Offline fresh setup; never starts a model")
    create.add_argument("--run", required=True, type=Path)
    create.add_argument("--package", type=Path, help="Optional different clean candidate")
    create.add_argument("--environment", type=Path, help="Optional explicit new environment lock")
    create.add_argument("--operator", required=True)
    for command in ("preflight", "fixture", "snapshot", "measure", "compare", "baseline",
                    "restore-baseline", "launch", "record", "report"):
        sub = commands.add_parser(command)
        sub.add_argument("--run", required=True, type=Path)
        if command in ("preflight", "launch"):
            sub.add_argument("--opencode", help="Installed CLI executable or Windows opencode.ps1")
        if command == "fixture":
            sub.add_argument("kind", choices=("feature", "permission"))
        if command in ("snapshot", "measure", "baseline"):
            sub.add_argument("--project", required=True, type=Path)
        if command in ("snapshot", "measure"):
            sub.add_argument("--scenario", required=True)
            sub.add_argument("--phase", required=True, choices=("before", "after"))
            sub.add_argument("--output", type=Path, help="Actual native output directory if nonstandard")
        if command == "measure":
            sub.add_argument("--kind", required=True, choices=("plate", "feature"))
            sub.add_argument("--height", type=float, choices=(6, 8), default=8)
        if command == "compare":
            sub.add_argument("--scenario", required=True)
        if command == "baseline":
            sub.add_argument("--acceptance", required=True, type=Path)
            sub.add_argument("--panel", required=True, type=Path)
        if command == "restore-baseline":
            sub.add_argument("--confirm-evaluator-reset", required=True, action="store_true")
        if command == "launch":
            sub.add_argument("--scenario", required=True)
            sub.add_argument("--readiness", required=True, type=Path)
            sub.add_argument("--answer", type=Path, help="Genuine opening-choice answer only")
        if command == "record":
            sub.add_argument("--evidence", required=True, type=Path)
            sub.add_argument("--artifacts", required=True, type=Path)
            sub.add_argument("--workflow-complete", action="store_true",
                             help="Operator attestation of full prompt, not just narrow checks")
        if command == "report":
            sub.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            result = init(args)
        else:
            run = release.check_path(args.run).resolve()
            setup, definitions, environment = load(run)
            if hasattr(args, "scenario") and args.scenario not in definitions["scenarios"]:
                raise ValueError("Unknown scenario")
            if args.command == "launch":
                result = launch(args, run)
            else:
                idle(run)
                if args.command == "preflight":
                    from capture import preflight
                    _, result = preflight(setup, environment, run / "workspace", args.opencode)
                elif args.command == "fixture":
                    import fixtures
                    result = getattr(fixtures, args.kind)(run)
                elif args.command in ("snapshot", "measure"):
                    project = project_path(run, args.project)
                    output = inside(run / "workspace", args.output.resolve()) if args.output else project / "output"
                    case = run / "cases" / args.scenario
                    if args.command == "snapshot":
                        result = snapshot(project, output, case, args.phase)
                    else:
                        import geometry
                        result = (geometry.plate(project, output, args.height) if args.kind == "plate"
                                  else geometry.feature(project, output))
                        write(case / f"geometry-{args.phase}.json", result)
                elif args.command == "baseline":
                    result = baseline(args, run)
                elif args.command == "compare":
                    result = compare(run, args.scenario)
                    write(run / "cases" / args.scenario / "source-comparison.json", result)
                elif args.command == "restore-baseline":
                    result = restore(run)
                elif args.command == "record":
                    evidence = read(args.evidence)
                    scenario = evidence["scenario"]
                    case = run / "cases" / scenario
                    invocation = read(case / "invocation.json")
                    if evidence["native_session_id"] not in invocation["native_session_ids"]:
                        raise ValueError("Review does not identify the actual captured session")
                    result = acceptance(definitions).record(
                        Path(setup["package"]), run / "harness", args.evidence, args.artifacts)
                    write(case / "completion.json", {
                        "workflow_complete": args.workflow_complete, "record_receipt": result,
                        "operator": setup["operator"], "at": now().isoformat(),
                    })
                elif args.command == "report":
                    result = report(run, args.output)
        print(json.dumps(result, indent=2))
        return 2 if args.command == "report" and result["status"] == "blocked" else 0
    except (OSError, ValueError, KeyError, RuntimeError, ImportError) as error:
        print(f"Experiment refused: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
