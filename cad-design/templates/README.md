# Your code-first CAD project

This is an **illustrative display-riser starter**, not your finished design.
Adapt its brief, geometry and independent checks; renaming it is not completion.
The whole folder is portable. No installed skill or session path is required.

## Start with the approved interpreter

Run from this project directory using the already approved Python environment
(the `python` spelling below means that interpreter). These commands install
nothing, build no geometry and open no browser:

```powershell
python -B -m cadkit doctor --json
python -B -m cadkit status --json
python -B -m cadkit brief --json
python -B -m cadkit brief --static --json
```

Run Brief's canonical schema/readiness checks after edits, before geometry.
`--static` reads model/checks without imports, not proving correctness.
Exit 1 means invalid/blocked state or advisories.
Adapt riser loader/checks together; retain no-argument
`build(brief_path=DEFAULT_BRIEF)`. Reconcile latest requirements/answers at
start/resume; stop on stale context or competing writers.

Doctor reports dependencies/runtime identity, not a geometry or browser pass.
Installed creations retain a pointer to their host-selected session workspace;
compact diagnostics report it read-only. A moved/out-of-workspace bound project
has stale continuation, not permission to repair/rebind metadata automatically.
Use a compatible existing environment first. Install only after an actual
missing-dependency finding or intentional dependency change, with normal
permission: [conditional setup](PROJECT_GUIDE.md#dependency-setup-only-after-a-finding).
Never switch interpreter, backend or transport to evade a denial.

## Initial model

Resolve the actual deliverable and consequential choices before detailed CAD.
Reuse supplied choices/delegation; record sourced dimensions/units/status in
`design_brief.json`. An unspecified blind pocket versus through-hole needs a
choice, not a guessed topology. For unresolved choices, show cheap labeled
alternatives and wait; preserve existing accepted files.

Before first publication, adapt `model.py`, the brief and `checks.py` together,
retaining revision/export/readiness machinery. Qualify once after adapting:

```powershell
python -m cadkit.incremental qualify
python -m cadkit.incremental verify
```

Without a browser this is geometry-only, not viewer approval. For actual browser
checks supply the approved executable with `--browser` to `qualify`, or use the
existing `CADKIT_BROWSER`. A build/preview is never validation or user approval.
See [choices](PROJECT_GUIDE.md#unresolved-shape-choices) and
[deliverables](PROJECT_GUIDE.md#immediate-deliverable-and-drawings).

`deliverable.objects` maps IDs to exactly `role` and nonempty `source`;
roles are `existing_reference`, `manufacture`, or `visual_reference`.
Scope is not export filtering; separate reference geometry from
production assemblies. Facts retain optional `range: [min,max]` containing
`value`, `derivation`, and `source_event_ids`. Estimates/derived nominals are
not measurements. Signed placements are valid; convert `deg`/`rad` separately
from mm/in lengths.

## Assembly and independent checks

Keep the existing `Assembly` / `Part` / `Instance` / `Placement` infrastructure.
Local geometry is mm, +Z up; rotations are local X/Y/Z Euler degrees followed
by translation. Explicit mm/in inputs normalize once. Parts are reusable
definitions; instances are physical placements, not extra fused details.
See [editing and relationship datums](PROJECT_GUIDE.md#edit-and-rebuild).

Adapt only design-specific requirements in `checks.check(context)`, returning
small JSON-compatible measurements. Retain bore/floor/material and affected
neighbor checks, including fused details. Bounds, aggregate volume or zero
overlap alone do not prove feature preservation, fit, strength or motion.
The shared validator checks actual exports; do not duplicate or weaken it.
See [validation and preservation](PROJECT_GUIDE.md#validation).

## Revision and recovery

For a sourced scalar correction, keep accepted source/brief/exports intact and
provide an update JSON; the command advances lineage and checks dependencies:

```powershell
python -m cadkit.incremental revise --revision correction-02 --delta "Describe authorized correction" --updates .\correction.json
python -m cadkit.incremental verify
```

For code/topology changes, edit only model/related checks first, retain the
accepted brief/exports, then use full-tier `revise --tier topology` with a fresh
ID, sourced delta and actual browser. Do not hand-advance identity or requalify
changed geometry under an old ID. On failure retain diagnostics and failed
lineage; use the documented `--recover` full-tier path only with matching failure
evidence and an intact baseline. Unreadable/no intact exports require restoring
an intact snapshot, not bypassing guards.
See [complete revision/recovery commands](PROJECT_GUIDE.md#revision-identity-and-handoff).

## Checked review, not automatic Apply

Verify before handoff. Use `verify --include-packet` only for approved direct
transport; packets can be large, so do not dump them into chat. Retain the
existing review panel, stage the verified packet, and confirm pending identity
without changing active revision/camera/selection/visibility. **Only the user
chooses Apply.** Report exported, checked, displayed, pending and applied
separately. Missing panel access is a blocker; denial is not a fallback trigger.
See [review access](PROJECT_GUIDE.md#review-page-access) and
[outputs and exact handoff](PROJECT_GUIDE.md#outputs).

## On demand

[Drawings](PROJECT_GUIDE.md#immediate-deliverable-and-drawings),
[print orientation / 3MF](PROJECT_GUIDE.md#optional-print-orientation-and-3mf),
[physical trials](PROJECT_GUIDE.md#local-physical-fit-trial-log),
[embedded viewer](PROJECT_GUIDE.md#optional-embedded-component).
These mesh/concept checks do not certify fabrication, physical fit or function.
