# Complete project guide

Start with [the short entry page](README.md). This companion retains advanced
contracts and examples; read only the section needed for the current phase.

This is an **illustrative display-riser starter**, not your finished design.
It has two reusable part definitions and six placed instances. Adapt the
geometry and tests to your actual project; do not just rename the example.

## Dependency setup only after a finding

Requires Python 3.10+ and compatible dependency builds for your platform.
First use the approved existing interpreter and run `python -m cadkit doctor --json`
from this project folder. Install only after an actual missing-dependency finding
or an intentional dependency change, with normal permission. If a separate
environment is then needed, these are Windows / PowerShell examples:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe model.py --open
.\.venv\Scripts\python.exe validate.py
```

An existing Python environment with the requirements can be used instead.
Other operating systems use their own virtual-environment executable path.
Nothing is fetched by the model or the generated viewer.
The first export is labeled **preview/unvalidated**. `preview-ready.json`
is published only after the viewer and manifest are complete; failed rebuilds
clear old readiness before attempting geometry. It is not validation approval.

The helper that created this folder did not install dependencies or execute code.
All runtime source is local; no installed-skill/session folder is needed.

## Inspect before executing

From this project folder, these read-only commands install nothing, build no
geometry and open no browser:

```powershell
python -m cadkit doctor --json
python -m cadkit status --json
```

Doctor reports this interpreter, installed dependencies, browser availability
and runtime identity; availability is not a geometry or native-agent pass.
Status reports revision/qualification freshness, recorded blocking decisions
and supported next commands. It cannot discover unrecorded ambiguity or prove
user approval. Keep the existing accepted files while resolving a blocker.
Run `python model.py` and `python validate.py` explicitly for a geometry/export
smoke check; actual browser checks remain a separate approved operation.
The advertised Python minimum remains 3.10; combined cleanup/telemetry failures
must preserve the primary error even on interpreters without exception notes.

## Edit and rebuild

`design_brief.json` contains the starter's dimensions, units, evidence statuses,
sources and assumptions. `model.py` reads these values; there is no separate
editable numeric parameter block to keep in sync.

Use the checked revision command below for a dimension correction; do not
hand-edit the brief and then re-export under its old ID. The gap, standoffs and
top plate placement update together. Input units are `mm` or `in`; geometry is
normalized to mm once. The "gap" is between the facing plate surfaces.

The default brief and output paths are beside `model.py`, even when run from a
different working directory. Alternate paths are relative to the shell's cwd:

```powershell
.\.venv\Scripts\python.exe model.py --brief .\design_brief.json --output .\revision-02 --open
```

`checks.py` derives independent requirements from the authoritative brief.
Adapt it for actual new features; do not remove a failed requirement just to
get a passing run or duplicate scalar values already supplied by the brief.
Keep the shared export/viewer machinery in `cadkit` unchanged. The optional
`python -m unittest -v` command runs the thin project regression wrapper.
This starter does not automatically advance beyond the `concept` stage.

The starter records bounds alignment, explicit placed datum-axis concentricity
and solid gap-range checks under `validation.json`'s `relationships`. These
small `Context.expect_alignment`, `expect_concentric` and `expect_gap_range`
helpers return measured results or raise on a failed contract. Alignment uses
world X/Y/Z mesh bounds (`min`, `center`, `max`); concentricity uses supplied
part-local axis origins/directions transformed by placements, not detected
holes. Keep the starter's independent bore/material probes. Gap ranges use mm,
reject meaningful overlap, and require positive separation for positive
minimums. They do not prove arbitrary feature integrity, motion or physical fit.

## Unresolved shape choices

Before first publication, use the brief's optional `decisions` map for explicit
blocking choices. Each record has `status` (awaiting_choice/selected/delegated),
boolean `blocks_modeling`, `selected_option` (null while awaiting), and nonempty
`source`. Resolved/delegated records require a selected option. The starter
checks readiness before solids; preview, qualification and tracked export also
guard publication. Unknown nonblocking presentation/material does not freeze
a visual concept. Guards cannot detect unrecorded ambiguity or authenticate
claimed user approval.

Resolve a genuinely unspecified blind pocket versus through-hole before
deriving dependent styling, wall thickness or proportions. Reuse an already
supplied choice (for example "closed back") or explicit delegation; no repeat
question is needed. Keep the choice/source under a stable decision ID.

While a shape is unselected, show lightweight A/B sections, ask one question
and end the turn; do not build a provisional detailed model. After selection,
finish the unpublished initial brief/source and qualify once.
For an already published model, retain accepted files while exploring, then
submit selected decisions with `revise --tier topology --brief-updates .\choice.json`.
That checked object permits only `decisions` (merged by ID), `intent`,
`retire_decisions`, `deliverable`, `assumptions`, and `open_decisions`. Never hand-advance identity or approval.
Scalar corrections can update descriptive assumptions/open notes alongside
`--updates`, but decisions/deliverable/intent require a full tier. Derive changing
dimensions/radii/display descriptions from current facts rather than storing
duplicate fixed numbers. If an edit cannot be represented, report the blocker.

## Immediate deliverable and drawings

Replace the scaffold's illustrative `deliverable` with the actual sourced
target, outputs and sequence before modeling. Do not deliver only a reference
when the promised result is its accessory. An awaiting contract blocks modeling;
older briefs without one remain compatible. Use `cadkit.checkpoint` for
lightweight A/B JSON proposals under `exploration`; ask one question and wait
before detailed modeling. The tool neither changes accepted files nor selects.

For requested concept sheets, save units, fractional/decimal labeling, numeric
1:N scale, sheet layout/style, views and schedule in `drawing-settings.json`:

```powershell
python -m cadkit.drawing
python -m cadkit.drawing --output .\drawings-regenerated
python -m cadkit.drawing --verify .\drawings-regenerated
```

New output folders are required; existing files are never overwritten.
Copy this entire project and run from the copied folder to regenerate;
no original session or skill path is needed. Default sheets are physical-size
SVG/HTML with CSV part quantities/materials. `--browser` optionally adds PDF
using approved Chromium/Edge and Playwright; nothing is downloaded.
Fraction labels do not change geometry. A view that cannot fit at the saved
scale fails explicitly; print actual size, never fit-to-page.
Projection/section dimensions are overall extents. Axonometric outlines have
no hidden-line removal; drawings remain concept-only, not fabrication approval.

## Optional print orientation and 3MF

After actual sourced approval of the current revision/stage is recorded in the
brief and the source is qualified, `cadkit.manufacturing` can create a separate
3MF delivery. The starter has no user approval; do not invent one. Existing
STL/GLB geometry, assembly placements, review and qualification are not changed.
No browser, model rebuild, geometry editing, nesting or slicer execution occurs.

Save `print-plan.json` with exactly `schema_version` (integer 1), `revision`
(the whole current manifest `revision` object), `source_manifest_sha256`
(SHA256 of the current `output\manifest.json` bytes), `units` (`mm`) and
`instances`. Every physical instance must appear exactly once as an object with
`id`, `translation_mm` (three finite numbers), `rotation_deg` (three finite
X/Y/Z Euler degrees) and `source` (actual pose-decision provenance).
The pose rotates local part geometry then translates into print space; it does
not compose with assembly placement. Zero rotation must be explicit, not
omitted. All six starter instances need poses if this example is being tested;
finish regions are not physical instances.

```powershell
python -m cadkit.manufacturing --plan .\print-plan.json --output .\delivery-01
python -m cadkit.manufacturing --plan .\print-plan.json --verify .\delivery-01
```

Choose a new folder outside the source exports. It contains `print.3mf` and
`delivery-state.json`; the package embeds part/instance identities, original
assembly and explicit print transforms, current approval, plan and
source/evidence hashes. Verification checks actual ZIP/XML, mm units, geometry,
counts and transforms as well as hashes. Changed source/exports, missing poses,
disconnected physical parts or stale qualification fail. A geometry-only
qualification stays geometry-only; delivery checks are not fabrication approval
or slicer acceptance. No bed, support, collision, material/process or physical
fit checks are performed; finish colors remain provenance, not material setup.

## Revision identity and handoff

The brief's `revision` block records ID, parent/ancestors, requested delta,
preserved/dependent features, superseded facts, open decisions and explicit
approval evidence. Current dimensions remain in `dimensions`. Initial user
approval is null; building or validating does not approve a revision.

From the project root and existing environment, qualify once after adapting the
model. Then supply a sourced correction without first editing the brief/code:

```powershell
python -m cadkit.incremental qualify
Set-Content -Path .\correction.json -Encoding ascii -Value '{"gap":{"value":40,"unit":"mm","status":"estimated","source":"Illustrative estimate, not a user measurement"}}'
python -m cadkit.incremental revise --revision gap-02 --delta "Change gap only" --updates .\correction.json --preserve dimensions.width --preserve dimensions.depth
python -m cadkit.incremental verify --include-packet
```

`revise` advances lineage, supersedes facts, builds, exports and validates.
Do not run separate `model.py`/`validate.py` calls around each correction or
requalify the unchanged baseline. Scalar admission requires unchanged source
and declared dependencies; it checks unlisted geometry/finishes/placements.
All geometry is conservatively rebuilt/checked, not partially cached.

Successful incremental handoffs include `change_summary` and the bound
`validation_report` path/SHA256. `declared` records requested changes,
preservation intent and sourced before/after dimensions. `verified` records
successful relationship measurements plus scalar-only named unchanged
part-STL/metadata and transforms. Neither declared intent nor changed-part
ownership establishes that internal details survived. Full tiers have null
scalar evidence; older qualified reports may have no summary. The comparison
baseline and pre-advance brief identities are explicit. This adds no viewer
highlighting or automatic staging/Apply.

For code/topology changes, edit `model.py` and directly related independent
checks first; retain the old brief/exports. Then use:

```powershell
python -m cadkit.incremental revise --tier topology --revision shape-03 --delta "Describe the authorized shape change" --browser "C:\path\to\msedge.exe"
python -m cadkit.incremental verify --include-packet
```

Use the actual existing browser executable or `CADKIT_BROWSER`. Sourced fact
changes use `--updates`; topology/final tiers also accept `--dependencies` with
a complete replacement dimension-to-feature map. Adapt the builder/checks for
new dimensions, but let the command advance the brief. Source edits correctly
make `verify` fail until the full-tier revision succeeds. Do not requalify
changed geometry under its old ID. `--preserve` records feature intent and
protects fact updates; geometry inside a changed owner needs project checks.

If checks fail, no qualified handoff remains; an advanced brief stays advanced.
Fix the cause, not the requirement. `qualify` can renew the current revision
when publication guards permit. If repairing already-exported geometry needs
a new ID, use the same command with `--recover --tier topology`, a fresh
`--revision`, `--delta` and real `--browser`. Recovery requires failure evidence
matching the current brief and intact current/ancestor exports; it preserves
failed lineage and diagnostics. Supply `--previous-output` for an intact
ancestor if needed; unreadable manifests/no intact baseline require restoring
an intact project snapshot, not bypassing guards.

For lower-level schema/restore inspection, rather than the routine edit loop:

```powershell
python -m cadkit.revision check .\design_brief.json
python -m cadkit.revision restore .\output\revision-state.json .\handoff-brief.json
python -m cadkit.revision verify .\design_brief.json .\output --validated
```

The generated snapshot is evidence, not another editable source. Restore
refuses an existing file. Pass a restored brief with `model.py --brief`, or
use it as the current brief in a fresh context with the same project source.
Verification rejects changed files and a stale/failed validation report.
Hashes prove consistency, not the authenticity of approval claims.

## Local physical-fit trial log

Record empirical results for this individual design, not in the toolkit's
repository or disposable generated output. `python -m cadkit fit record`
creates a new record under `.cadkit-local\fit-trials`; this directory is
gitignored by the starter. Keep it with the design and include it in your
own local backups. Gitignore is not encryption, access control or a backup.
The tool never edits the model, brief, revision, accepted exports or approval,
and does not run geometry, a browser or a model provider.

Save an observation JSON outside generated output, for example `trial.json`:

```json
{
  "id": "nut-01",
  "printer": "Your printer and nozzle",
  "process": "Your actual process/settings; label anything not recorded",
  "material": "Your material and relevant batch/condition",
  "orientation": "Thread axis +Z; opening on build plate",
  "interface": "Nut thread against the identified trial bolt",
  "source": "Operator bench note identifying the physical trial",
  "observed_fit": "Starts by hand; binds after two turns",
  "measurements": [
    {"name": "engagement", "value": 2, "unit": "turn", "source": "Operator counted turns"}
  ]
}
```

These are illustrative observations, not measured results or recommended
settings. All fields except `measurements` are required; explicitly state
unknown context rather than inventing it. Each measurement requires a finite
numeric value, unit, name and source. Trial IDs are unique, case-insensitively;
record corrections as a new ID with the previous trial identified in `source`.
Existing records cannot be replaced by this command.

```powershell
python -m cadkit fit record .\trial.json --output .\output
python -m cadkit fit list
```

Choose the **exact export used for the physical trial**: `--output` is relative
to the project (default `output`), or an absolute path. `--project` defaults
to the working directory. Intact historical tracked exports are supported
even after the current brief advances. The command checks snapshot/manifest
consistency and every tracked file hash, then retains the tested revision ID,
brief hash, manifest hash and file hashes. Untracked, missing or tampered
evidence fails without creating a record. Retain the tested artifacts
separately for future re-verification; log listing does not reverify them.
It can still read past observations after output is regenerated or removed.

This is an operator-sourced observation, **not a confirmed design fact**.
Hash checks neither validate the physical report nor qualify geometry, prove
approval or certify fit. The command does not require or imply passed software
validation. No nominal dimension is duplicated as an editable source, no
clearance is recommended, and nothing adjusts automatically. Only an explicit
dimension/shape change uses the sourced `cadkit.incremental revise` workflow
above; cite the relevant trial in that update's source/delta and preserve
unrelated facts/features. A fit outcome is specific to its recorded context.
Existing projects/installations are not modified; adopt the updated runtime
and add `.cadkit-local/` to their ignore rules explicitly when migrating.

## Validation

`validate.py` runs the project-specific assertions plus shared STL/GLB/manifest
reload checks and all-pair static interference checks. It writes full diagnostics
to `output\validation.json` and prints only a concise summary.
No browser supplied means `geometry_passed_browser_not_run`, not a viewer pass.
When a supervising host requests the preview-open gate, deep validation starts
only after that host opens the fresh viewer; ordinary local use does not wait.
For actual raster/control/offline checks, install Playwright in the validation
environment if missing and supply a Chromium/Edge executable:

```powershell
python validate.py --browser "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
```

`CADKIT_BROWSER` also supplies that path. Browser automation is optional, not
a geometry dependency. Browser validation is preflighted before qualification
retirement or revision advancement: a missing executable or Playwright
installation fails without invalidating the current handoff. Browser evidence
is published only after every browser check passes. Neither a static
interference pass nor visual plausibility establishes functional motion,
physical fits or load capacity.

For an edit near existing details, keep named protected feature solids in
`checks.py`, including details fused into one part. Check cutter intersection,
required positive gap and exposed-cap survival (`cap = detail - bare_body`,
then measure `cap - final_solid`) where relevant. Require expected IDs/count
and a meaningful cap volume so deletion cannot pass. Repeat focused material
checks on reloaded exports when preservation is at issue. Mesh validity,
zero instance pairs or edit-band locality do not establish feature integrity.
Inspect comparable before/after plus an oblique close-up of the changed feature
AND affected neighbors; do not crop out the possible collision. State named
measured scope and uninspected areas rather than "all features preserved."

## Review page access

If `output\review.html` is unreadable, report the actual access error without
guessing its cause. A permission/DLP denial stops that operation; do not strip
tags, weaken security or switch transport to evade it. Keep an existing panel
and its state; an unreadable page is not evidence that a revision was staged.

For an initial display only, when loopback serving is already approved and no
denial is being bypassed, the optional helper is:

```powershell
python serve_review.py
```

The server binds only to `127.0.0.1`, opens `review.html` (or `viewer.html`)
in the default browser, and runs until Ctrl+C. Use the printed URL. The same
server is available as `python -m cadkit.review_server`. Generated files now
inherit the project folder's ACL, so direct access should also work after a
fresh export. This is account-independent: no username is hardcoded. Do not
strip DLP tags. Missing access requires host/IT resolution, not an automatic
transport retry. The server is not a revision-staging fallback.

## Outputs

- `output\parts`: local-coordinate STLs, useful for individual parts.
- `output\assembled`: placed-instance STLs, aligned for assembly import.
- `output\assembly.glb`: colored, named assembly; coordinates in metres.
- `output\viewer.html`: self-contained offline interactive viewer.
- `output\manifest.json`: current file list, parameters, units and placements.
- `output\revision-state.json`: generated brief snapshot and revision identity, not editable input.
- `output\review.html`: offline current/prior review, labeled unchecked at export.
- `output\review-state.json`: hash-bound review packet for explicitly loading a newer revision in the same panel.
- `output\preview-ready.json`: fresh unvalidated build identity and export hashes.
- `output\validation.json`: actual completed checks, status, times and limitations.
- `output\incremental-state.json`: current source-bound qualification; absent when invalidated.
- `output\incremental-last.json`: explicit checked, invalidated or failed handoff status.
- `output\qualification-history`: exact retired qualification, handoff, manifest and report evidence, not a full rollback snapshot.

STL coordinates are **mm**, but STL has no unit metadata. Choose millimetres
when importing. Local-coordinate parts are not automatically oriented for
printing. GLB preserves the stated Z-up frame. These are meshes, not exact
STEP/B-rep CAD.

Unresolved dimension assumptions appear in the viewer and manifest. Mesh
validity does not establish strength, printability, fits or fabrication approval.
Hardware and materials in this demonstration are illustrative.

Re-export removes obsolete local/placed STLs owned by the previous manifest,
not unrelated files. Keep unrelated STLs outside `parts`/`assembled`; unexpected
STLs fail validation. Use new output folders to preserve prior revisions.
Export publication is not transactional if a write fails.

To view existing STLs separately, with the same environment:

```powershell
.\.venv\Scripts\python.exe -m cadkit.viewer ".\my-stls" --units mm
```

The viewer reads direct STL children, labels rather than converts units, and
preserves each mesh's existing positions.

For comparison in a new output folder, pass
`python model.py --output .\revision-02 --previous-output .\revision-01 --open`.
Prior source must be a verified ancestor with compatible coordinates.
The review panel synchronizes physical-mm framing, camera and component-ID
visibility. Load a newer `review-state.json` and apply it explicitly; active
pointer interactions defer application. Reloading a known older snapshot is
blocked. These are offline snapshots, not a live file watcher or validation UI.
The existing `viewer.html` remains available for single-revision review.

Compact `verify` emits the checked review URL and packet file hash.
`verify --include-packet` emits exact `review_packet_json` bytes for direct
checked transport to `cadReview.loadHandoff(result)` in the existing page;
packets contain geometry and can be large, so do not dump them into chat.
Open `review_page` once and retain the actual host panel handle.
Confirm `cadReview.getState().pending` matches `result.revision`; do not
reload/navigate, inject custom buttons, or call `apply()` for the user.
Keep active identity, camera, selection and visibility unchanged while staging.
Do not fetch local files or weaken browser security to transport the packet.
Without host JavaScript access, verify and use **Load newer review** with the
emitted `review_packet` path. Missing panel access/transport is a host blocker,
not permission to replace/reopen a page or claim an unobserved pending state.
Report pending separately from applied; neither
means user approval. Python writes/verifies packets but cannot control app
canvases. These commands do not package or claim a speedup.

Direct exports also retire qualification before publishing changed artifacts;
byte-identical publication retains it. Rerunning `validate.py` retires the
qualification bound to its old report. Exact records survive in
`qualification-history`; use `qualify` to renew current consistency, never edit
generated qualification records. Idle disk edits are not watched: verify
before handoff.

Optional `Part.visual_regions` uses `VisualRegion` triangle assignments on the
final mm mesh. This preserves finishes without extra physical parts/STLs or
coincident overlay solids. Viewer surface rows are not manufactured-part counts.

The runner automatically collects optional stage evidence through
`CADKIT_STAGE_FILE` and a run nonce. Geometry/export, validation components and
host acknowledgement are measured separately; skipped/unobserved work is not
zero time. Timing records are not design approval or hashed geometry input.

## Optional embedded component

The default above remains the lightweight WebGL1 HTML viewer. With a trusted
prebuilt `cad-viewer` runtime copied beside this project as `viewer-runtime`:

```powershell
python model.py --viewer-backend embedded --viewer-assets .\viewer-runtime --output .\embedded-output
python validate.py --output .\embedded-output --browser "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
```

This writes matching single-file offline `viewer.html`, `viewer-scene.json` and
hosted `viewer-assets`, in addition to the unchanged CAD exports. Browser
validation selects the backend from the current manifest. Readiness also hashes
the embedded companion files. Missing or mismatched runtime assets fail
explicitly; model execution never invokes npm or downloads a renderer.

The component requires WebGL2 and adds runtime size. It does not add B-rep or
fabrication certification. Serve the exported module/engine for web embedding;
use the single HTML file, not module imports, for offline `file://` review.
