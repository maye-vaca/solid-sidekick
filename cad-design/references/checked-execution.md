# Checked installed-candidate execution

This opt-in experiment path runs saved Python scripts against **one frozen
installation**, with a fresh guarded process for each script. Ordinary
scaffolded projects still use their legitimate project-local `cadkit`.
Do not edit their imports or globally ban project runtimes.
Doctor remains read-only and separate; a successful earlier import/doctor
does not establish any later process's provenance.

## Freeze and launch

Use a newly verified package and installation in the approved workspace.
Read `.mechanical-design-toolkit/<host>.json` and freeze its actual SHA256 in
the experiment's reviewed inputs. The receipt binds installed bytes and the
session workspace, not a publisher signature, permission or immutable sandbox.
Do not substitute an old package hash for the installed receipt hash, guess a
host-specific install path, regenerate a mismatched receipt or copy the
candidate/receipt into another project to bypass a rejection.

Save `model.py` and `verify.py` inside the approved project. Both use the current
installed [modeling API](public-api.md#modeling-contract) and ready sourced brief.
This helper selects process/runtime provenance only. It does not replace the
canonical `initial-model` lookup, approved creator cwd/input/output preflight,
scaffold/source/check identity, or required incremental qualify/verify gates.
When the current workflow requires a scaffold, use its installed creator and
leave the copied runtime intact; only an explicitly approved experiment selects
the installed runtime for these guarded invocations. A scenario that omits the
creator needs its own reviewed contract, not an implied exception from this helper.
The verifier must independently reload the actual manifest-selected exports,
check requested properties and write its own evidence; importing `model.py`
or merely testing that output exists is not independent verification. Required
graph/backend dependencies must already be approved and present; missing
dependencies fail, never silently omit connectivity checks.

From that exact project cwd, invoke the installed helper with the approved
Python executable (all placeholder paths below are absolute):

```sh
"/approved/python" -I -B "/workspace/.openwebui/skills/cad-design/scripts/run_checked.py" \
  --receipt "/workspace/.mechanical-design-toolkit/openwebui.json" \
  --receipt-sha256 "<frozen installed receipt SHA256>" \
  --python "/approved/python" --project "/workspace/design" \
  --evidence "/workspace/attempt-01" model.py verify.py
```

`--evidence` must name a **new** directory inside the installation workspace.
Scripts are ordered project-relative `.py` files, not command strings; there
is no general shell parser or arbitrary launcher configuration. For arguments,
save the explicit bounded Python call in a script rather than smuggling shell
syntax into this list. Each script runs as `__main__` with no extra arguments.
The same helper can run a standalone verifier later, but it still rechecks its
own process and gets a new attempt directory. Host-level deadlines and owned
command cleanup remain the host's responsibility, not this helper's.

Each child uses `-I -B`, validates the frozen installed runtime/receipt and
workspace contract, validates the actual interpreter (including its lexical
executable path, so different venvs sharing a symlink target are not equated)
and exact cwd, then checks the actual `cadkit` spec and loaded package location
**before running project code**. Only the pinned installed foundation is
prepended ahead of project sibling imports. `PYTHONPATH`, an earlier successful
probe and a primary/alternate/copied project runtime cannot select the runtime.
Missing, changed or unexpectedly resolved imports fail explicitly. Any
`__pycache__` entry or `.pyc` file
in the installed foundation is rejected before importing `cadkit`, even when
the cache corresponds to a listed source path. `-B` prevents cache writes, not
reads; unchecked-hash caches can otherwise execute code different from verified
source. Each later worker rechecks this condition. Do not silently delete caches
or regenerate a receipt to bypass the failure; inspect the installation and
prepare an intact cache-free candidate under the owner's approval.
This is not protection against deliberately hostile Python code changing its own
imports after preflight.

## Preserve status through logging

The helper launches Python directly, not via a shell/pipeline; stores separate
stdout/stderr, process provenance and exact child exit codes; and stops before
the next script on failure. Exit `0` requires all requested scripts to finish
successfully and evidence writes to succeed. Nonzero child exits propagate;
POSIX signal exits are represented as `128 + signal` at the outer CLI while the
raw subprocess return code remains recorded.

For POSIX logging, capture status immediately and explicitly exit with it.
Replace `CHECKED_COMMAND` with the full checked helper invocation above:

```sh
CHECKED_COMMAND
cad_status=$?
printf 'EXIT_CODE=%s\n' "$cad_status"
exit "$cad_status"
```

For PowerShell, invoke the explicit Python path with `&`, using the same helper
arguments, then use this suffix (PowerShell does not fail on every native
nonzero exit automatically):

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
& "<approved Python>" -I -B "<installed skill>\scripts\run_checked.py" `
  --receipt "<workspace>\.mechanical-design-toolkit\openwebui.json" `
  --receipt-sha256 "<frozen installed receipt SHA256>" `
  --python "<approved Python>" --project "<workspace>\design" `
  --evidence "<workspace>\attempt-01" model.py verify.py
$cadStatus = $LASTEXITCODE
Write-Output "EXIT_CODE=$cadStatus"
exit $cadStatus
```

The preferences make executable-launch errors terminate rather than reuse a
stale `$LASTEXITCODE`, while a launched child's nonzero exit still reaches the
explicit status capture unchanged. Use this wrapper in a dedicated shell.

Do not append unchecked `echo`, pipe through `tee`, or put publication commands
after a failed check. The supported wrappers terminate before later statements.
If calling from a larger orchestrator, require its explicit checked return
status before publishing. HTTP/transport success is only delivery of a tool
response; inspect child completion and the saved result, not just HTTP status.

## Attempts and claims

`result.json` retains the attempted steps and their exit codes; each `step-N`
has `stdout.txt`, `stderr.txt` and, after successful preflight, `process.json`
with PID, interpreter/prefix, cwd, actual `cadkit` path, receipt and script
hashes, expected runtime root and verified runtime content digest.
`runtime_sha256` hashes UTF-8 compact sorted-key JSON of the verified
skill-relative `scripts/foundation/` filename-to-SHA256 map from the receipt.
Failed preflight is stderr/nonzero, not fabricated provenance.
A failed child blocks later scripts. A successful child plus failed evidence
write is still a failed helper invocation.

A repair must use a **new** evidence directory. Never replace, delete or rewrite
the failed attempt as a success. Report recovery separately with its scope.
The helper's `passed` means process completion/evidence persistence only:
it does not inspect a verifier's semantic adequacy, certify geometry,
publish/validate CAD artifacts, establish authenticated downloads or read saved
JSON through the model's file tool. Those gates still need their own evidence.
Neither tests nor this guidance qualify model obedience or release a native
trial; freeze new candidate/receipt hashes and obtain the separate release first.
