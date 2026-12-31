# Modeling contract v1

Paths here are relative to `cad-design/SKILL.md`, not to an arbitrary shell
working directory. From `cad-design`, scaffold with the approved Python:

- Windows/PowerShell: `python scripts\new_project.py <new-folder>`
- Linux/POSIX: `python3 scripts/new_project.py <new-folder>`
- Mounted CAD terminal, from any directory:
  `python3 /workspace/solid-sidekick/cad-design/scripts/new_project.py /workspace/cad/NEW-PROJECT`

Replace placeholders and use the approved environment's interpreter. The
canonical runtime is `scripts/foundation/cadkit` (`scripts\foundation\cadkit`
on Windows); the scaffold copies it into the new project's `cadkit` directory.
Existing project runtimes are not upgraded automatically.

## Before geometry

Reconcile the latest user requirements and answered choices with
`design_brief.json` at start/resume. A stale context or competing writer is a
conflict, not permission to overwrite. Run after brief edits, from the project:

```powershell
python -B -m cadkit brief --json
python -B -m cadkit brief --static --json
```

These project-local commands require a runtime containing the `brief` command.
An older project's copied `cadkit` shadows `PYTHONPATH` when that project is
the working directory; setting `PYTHONPATH` alone does not select the current
validator. In the mounted Linux CAD terminal, invoke it from the canonical
foundation directory with an absolute brief path instead:

```sh
(cd /workspace/solid-sidekick/cad-design/scripts/foundation && python3 -B -m cadkit brief --brief /workspace/cad/PROJECT/design_brief.json --static --json)
```

For other hosts, use their canonical `cad-design/scripts/foundation` directory,
approved Python executable and absolute project brief path; on PowerShell use
`Push-Location`/`Pop-Location` with `try`/`finally` instead of a POSIX subshell.
This inspects the selected brief and its sibling model/checks without replacing
or upgrading the project's copied runtime.

These commands use the existing canonical revision/readiness validators,
read files only, and never import/execute `model.py`, `checks.py`, geometry
packages or a browser. `--static` additionally reads sibling Python source.
Exit 0 means the recorded checks passed; exit 1 means invalid/blocked state or
static advisories needing review. Invalid briefs use the standard JSON error
envelope on stderr; valid reports go to stdout. Exit 2 is CLI misuse.
Use the actual process exit status, not the status of a log-shortening pipeline.

Advisories cover simple top-level `build` signatures, simple `Dimensions`
dataclass field names, recognizable riser checks with missing riser dimensions,
and `_degrees`/`_radians` unit mismatches. Dynamic Python, decorators, aliases,
arbitrary requirement semantics and assembly relationships are **not proved**.
Absence of advisories is not geometry, fit or fabrication validation.
Legacy untracked briefs retain the canonical validator's limited coverage.

## One authoritative brief, existing schema

Top-level `schema_version`, when present, is integer 1. New projects retain
their existing `revision` block. Use the template for its full initial schema;
do not invent another required ledger.

Decisions have exactly these keys:

```json
{"mount":{"status":"selected","blocks_modeling":true,"selected_option":"A-frame","source":"Recorded user choice; question receipt/event ID"}}
```

An awaiting choice uses `selected_option: null`; explicit delegation uses
`status: "delegated"` with its authorized selection/source. A recorded user
mention is **not a measurement**, approval, or evidence that a question was
answered. Source strings/event IDs are recorded claims, not host authentication.

Facts retain numeric `value`, `unit`, `status`, `source`; statuses remain
`measured`, `confirmed`, `assumed`, `estimated`. Optional metadata stays inside
the same sourced fact:

```json
{"value":22.5,"range":[20,25],"unit":"mm","status":"assumed","source":"User proposed approximately 20-25 mm","source_event_ids":["sizing-message"],"derivation":"Chosen nominal midpoint, not measured"}
```

`range` bounds the nominal value in the same unit; `derivation` records how it
was chosen/calculated. Preserve approximation and original range. Derived
values need no new status; do not upgrade them to measured. Finite negative/zero
coordinates and signed angles are valid facts. Apply positivity to physical
sizes only, in design-specific checks. Lengths use explicit conversions to mm;
angles use `deg`/`rad` with separate conversion, never length conversion.
The riser loader's positive mm/in dimensions are **example-specific**.

The existing `deliverable` still records status/target/outputs/sequence/source.
Its optional `objects` map explicitly separates scope:

```json
{"figurines":{"role":"existing_reference","source":"User already owns these"},"table":{"role":"manufacture","source":"Requested accessory"}}
```

`visual_reference` is also supported for optional illustration. This metadata
does not automatically filter assembly/STL/3MF exports: only put requested
manufactured parts into production assemblies; keep reference-only context
separate. No automatic scene-object solver or reference-export filter is added.

For published changes use `cadkit.incremental revise` and its checked
`--updates`/`--brief-updates` inputs; scope goes through `deliverable`.
Existing revision snapshots/hash binding, `advance_revision`, preservation and
incremental source-byte admission checks remain the authority. They are not a
general multi-writer atomic filesystem CAS/lease. Stop on conflict; do not
silently advance IDs, fabricate approval or merge stale answers. Native host
question reconciliation remains the host's responsibility.

## Model, checks, next validation

Keep synchronous `build(brief_path=DEFAULT_BRIEF) -> Assembly`, callable as
`model.build()` with no required arguments. The starter `Dimensions` and
`load_brief` are design-specific: update their field/unit/size rules together.
Replace riser-only `checks.py` requirements when changing designs.
Each `Instance(id, part_id, Placement(...))` must reference a registered
`Part` ID; repeated instances share that part ID. Registration alone does not
place a part. Check actual required contacts, supports, clearances and heights.

After brief/source feedback, use the existing approved geometry workflow:
`python model.py`, inspect the preview, then `python validate.py`.
For tracked publication follow [revision workflow](revision-state.md) and
[validation](validation-and-delivery.md). Read [public API](public-api.md) for
additional callable forms; do not guess `cadkit.export`/`cadkit.checks` modules.
