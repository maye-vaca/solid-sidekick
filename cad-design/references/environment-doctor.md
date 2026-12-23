# Read-only environment doctor

From a generated project or the canonical `cad-design\scripts\foundation`
runtime:

```powershell
python -B -m cadkit doctor --json
python -B -m cadkit doctor --browser "C:\path\to\msedge.exe"
```

The module also runs directly, without importing the `cadkit` package:

```powershell
python -B .\cadkit\doctor.py --json
# Or: python -B -m cadkit.doctor --json
```

`-B` prevents Python's own bytecode-cache writes. Doctor itself never writes
files, invokes package managers or subprocesses, downloads dependencies,
imports geometry/Playwright, opens sockets, or launches a browser. It reads
installed distribution metadata, top-level module specifications, runtime
source files, and optional baseline evidence. It does not import a project
model or run project validation. The package's CLI/init must retain lazy
imports so the module-dispatch form also works without geometry dependencies.

## Interface and interpretation

Python callers may use `diagnose(*, browser=None)` for a JSON-serializable
dictionary or `main(argv=None)` for CLI output and an integer return code.
`--json` writes one report to stdout. Exit `0` means required metadata
checks passed (`status: ready`), `1` means required checks need attention
(`needs_attention`), and invalid arguments return `2`. With `--json`, invalid
arguments produce the diagnostic `failed`/`invalid_arguments` error envelope
on stderr rather than mixing usage text into stdout.
Neither `ready` nor exit `0` means geometry or browser validation passed.

The report includes:

- **Interpreter:** executing Python's resolved executable, implementation,
  version, OS, machine architecture, pointer width and virtual-environment
  identity. `CAD_VALIDATION_PYTHON`, if set, is compared with this interpreter;
  doctor does not execute the configured alternative.
- **Dependencies:** actual installed versions of Manifold3D, NumPy and
  trimesh, discoverable module origins, and bounds from this runtime's
  `requirements.txt`. Missing metadata/modules and probe failures remain
  explicit. Only the simple release `>=`/`<` ranges currently used by the
  foundation are compared; unfamiliar/pre-release/local versions or range
  syntax remain `unverified`, not guessed compatible.
- **Runtime:** the loaded module's package/foundation location, working
  directory, and SHA-256 source binding. Binding keys mirror
  `incremental.source_binding` (root Python files, recursive `cadkit` Python
  files, requirements, interpreter and required package versions), without
  importing that geometry-dependent module. Read errors are reported.
- **Browser and Playwright:** the explicit `--browser` or `CADKIT_BROWSER`
  file/PATH command and installed Playwright metadata/module availability.
  `automation_available` means both are discoverable **only**; version,
  launch and interaction remain unverified. Doctor does not search managed
  Playwright caches or silently choose/download a browser. Missing optional
  browser/Playwright does not fail core metadata readiness.
- **Baseline:** exact interpreter/platform/package matches to shipped
  historical smoke evidence. `matched` additionally requires tested runtime
  file hashes to match; `source_changed` preserves evidence while warning
  that the tested source differs. Missing/malformed evidence, untested
  combinations, native ABI/import compatibility and current geometry
  execution remain explicitly unverified.

Reports contain local executable/source paths; review before sharing.

## Geometry smoke is a separate, explicit action

For exact installed-candidate experiments, use
[checked execution](checked-execution.md) for each modeling/verifier process.
It validates that process's runtime/interpreter/cwd; doctor remains unchanged
and a prior doctor report is not evidence that a later process used its runtime.

Doctor never turns into a geometry test, including when a baseline matches.
An example/export smoke may be requested separately from the foundation:

```powershell
python -B .\example.py --output .\smoke-output
```

This writes outputs and executes native geometry, unlike doctor. Do not add
`--open` unless browser opening is actually wanted. The stronger recorded
baseline smoke below additionally checks reloaded exports and geometry.

## Defensible dependency baseline

`dependency-baselines.json` records **one actually exercised combination**:
CPython 3.12.10, Windows ARM64, 64-bit, Manifold3D 3.5.4, NumPy 2.5.2,
trimesh 5.2.0. Four canonical foundation tests passed on 2026-12-11 UTC:
STL/GLB/manifest export and reload; unit/Euler placement; nested/depth-staggered
tangent cuts; and internal-thread clearance variants with export/reload.
The evidence includes the exact command, interpreter build, source/test
hashes and tested scope. Source hashes and package versions were checked
unchanged across the recorded run. No browser was launched or qualified;
Playwright's installed version is consequently not a tested browser baseline.

`constraints-cpython-3.12.10-windows-arm64.txt` supplies those exact three pins
for an explicitly approved install into that exact environment. It is not a
universal lock: do not apply it to other environments as evidence of support.
Broad `requirements.txt` bounds are not proof that every permitted combination
works, and one ARM64 run cannot establish x64, other OS or Python-version
support. Neither the record nor constraints change installation defaults or
cause doctor to install anything. Different environments need their own
successful, explicit canonical geometry smoke before adding another baseline.

Reproduce the recorded checks from the repository root in PowerShell:

```powershell
$root = (Get-Location).Path
$env:PYTHONPATH = "$root\cad-design\scripts\foundation;$root\cad-design\scripts\foundation\tests"
# Direct unittest's export scratch space into this checkout, then clean it up.
$scratch = New-Item -ItemType Directory .\.doctor-smoke -ErrorAction Stop
$savedTemp, $savedTmp = $env:TEMP, $env:TMP
try {
    $env:TEMP = $env:TMP = $scratch.FullName
    python -B -m unittest -v `
        test_foundation.FoundationTests.test_export_roundtrip_all_formats_and_metadata `
        test_foundation.FoundationTests.test_units_and_euler_placement `
        test_foundation.FoundationTests.test_nested_and_depth_staggered_tangent_cuts_remain_valid `
        test_foundation.FoundationTests.test_internal_thread_clearance_variants_survive_default_export_reload
    if ($LASTEXITCODE -ne 0) { throw "Geometry smoke failed" }
} finally {
    $env:TEMP, $env:TMP = $savedTemp, $savedTmp
    Remove-Item -LiteralPath $scratch.FullName -Recurse
}
```

This is not a full-suite or browser qualification. A generated project may
omit `example.py` and the foundation tests: use the **canonical runtime**
above to reproduce this historical baseline. Source differences in a
generated project must not be relabelled as tested.

## Scaffold integration

New scaffolds include `cadkit\doctor.py`, `dependency-baselines.json` and the
scoped constraints beside `requirements.txt`. For manually copied runtimes,
omitting the JSON is safe:
doctor reports baseline `unverified`. The record's tested `example.py` is
normally absent from generated projects, so those projects appropriately
report `source_changed`, not a false source match. Copying evidence is not
requalification. Root inventories and packaging/scaffold file allowlists must
be updated by their owners when these files are integrated.
