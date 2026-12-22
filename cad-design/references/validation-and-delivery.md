# Validation and delivery

## Checks are evidence, not labels

Require only the checks relevant to the task, but actually execute them.
Distinguish "source builds", "geometry validated", "export reloaded", "viewer
inspected", and "user-approved arrangement". None implies the others.

Apply the [prototype and assembly evidence policy](operating-model.md#prototype-and-assembly-evidence-policy)
when deciding whether to fix, stop or deliver a fit prototype. Relevant checks
must pass before claiming their outputs are checked; ordinary untested physical
fit is disclosed uncertainty, not by itself a reason to block a useful trial.

| Surface | Relevant check |
|---|---|
| Solid | Manifold status, finite coordinates, positive volume; noncrossing, correctly oriented nested boundary shells |
| Mesh | Watertightness, winding/positive volume, finite vertices |
| Requested dimension | Bounds or direct geometric measurement against the requirement |
| Mating interface | Hole/shaft dimensions, axes, insertion direction and measured clearance |
| Relative placement | Contact faces, edge alignment, support height, orientation |
| Repeated parts | One definition, correct instance count and transforms |
| Interference | Relevant pairs checked; acceptable/intentional intersections documented |
| Nearby feature preservation | Named affected details, including within a fused part: cutter intersection, positive gap and final exposed material |
| Motion | Geometry at relevant positions or a justified swept check, not just the final pose |
| STL | Reload, bounds/scale in mm, solid difference and oriented triangle correspondence, including small details |
| GLB | Preflight float32 precision; reload physical solids, triangle geometry, finishes and named placements in metres |
| Optional 3MF companion | Check actual ZIP/XML, mm units, physical part/instance identity, explicit print transforms, geometry and source/evidence binding |
| Viewer | Visible geometry, useful camera, selection/visibility controls and no rendering error |
| Portability | Build/export from a fresh project location without original-session paths |

Do not "fix" a failed test by removing the requirement. Do not repair a mesh in
a way that changes a fit without explaining and checking the resulting geometry.

For a user-requested physical part count, check connected positive-volume
solids, not only file count, mesh grouping or names. Distinguish visual colour
regions from manufactured pieces. Verify actual mating cavities, bottom-out
clearance and a feasible insertion/removal path where applicable.

Keep independent requirement oracles; derive dependent relationships without
copying implementation errors into tests. A finite probe crossing a cut plane
may contain partial material: do not classify the entire probe by its centre.
Distinguish a real geometry failure, an incorrect test expectation and a bounded
numerical residual. For Boolean slivers, quantify any excluded residual and
verify that no meaningful material was discarded; do not broadly relax checks.

A small total solid difference does not establish that every functional
feature survived. Check requested holes, reliefs and mating details directly,
including on the reloaded deliverable where preservation is at issue. Never
use a part-relative volume tolerance to call a requested feature unnecessary.
Follow [feature value and viability](mechanical-idioms.md#feature-value-and-viability):
explain apparent redundancy to the user before proposing omission; if function
cannot be met, disclose the specific limit and ask whether to seek viable
alternatives. Do not silently remove, simplify or substitute the feature.

## Feature preservation after an edit

Keep the guard proportional: named protected feature solids and focused
assertions in the existing `checks.py`, not a generic feature-tracking framework.
Identify the changed feature, cutter and affected neighbors before editing,
including decorative bumps fused into a single printable part. Retain the
intended feature solid independently of the final Boolean result.

For each protected raised detail, check all three where relevant:

1. `(detail ^ cutter).volume()` is below a stated numerical residual in mm^3.
2. `detail.min_gap(cutter, search_cap)` exceeds the required positive gap in mm.
   Use a search cap above the threshold; zero overlap does not prove separation.
3. `cap = detail - bare_body` has meaningful positive volume, and
   `(cap - final_solid).volume()` is below a small feature-scale residual.
   Use the intended pre-cut body, not the already-damaged final solid, as oracle.
   Also assert the expected named IDs/count so deletion cannot pass vacuously.

Use the shared `boolean_volume(solid, label)` for Boolean measurements: it
rejects invalid/nonfinite results and retains bounded signed roundoff by
magnitude. Do not let a negative or NaN volume pass a simple upper-bound test.
Check size/position separately when moving a detail. Where export preservation
is at issue, repeat the cap/material assertion on the independently reloaded
deliverable; generic whole-part export tolerances can hide small feature loss.
Keep a negative regression for the known colliding placement, not just the fix.
The canonical `tests/test_feature_preservation.py` is a small synthetic
union-before-cut fixture, not a new public runtime API or a fish-model import.

**Historical motivation, not qualification of this runtime:** in the earlier
fish workflow, raised bumps were unioned before a seam cutter was subtracted.
`round-belly-04` lost 21.171657% of one 0.75 mm-radius bump's exposed cap despite
valid meshes, zero interference pairs in one physical instance and edit-band
locality. `bump-clearance-05` moved only `bump_85_9` five degrees upward along
the body; that run reported 0.32850 mm gap, all 23 caps intact and 0.12937 mm
minimum seam gap. Those measurements belong to that older fish run, not this
synthetic regression or acceptance of the inherited setup/new router.

Require a useful **oblique close-up** and comparable before/after at matching
camera, scale and visibility covering the changed feature **and affected
neighbors**. Include the possible contact/collision in-frame; an isolated
detail crop or far-away whole-model view is insufficient. Pair orthographic or
section views when depth remains hidden. Inspect actual rendered evidence,
identify revision IDs and named features, and state occlusions/untested areas.
Do not reset an actively used panel or Apply pending geometry to obtain a view;
use its existing synchronized comparison after the user applies, or inspect
separate clearly labeled offline evidence without replacing that panel.

Report measured scope, for example "23 named exposed caps survived within
1e-7 mm^3; minimum cutter gap 0.13 mm; STL cap checks passed." Do not turn
mesh validity, "zero pairs", "inside the edit band" or an irrelevant screenshot
into "all features preserved." Separate geometry measurements, visual
inspection, displayed/pending/applied state and actual user approval.

## Bounded mesh failure diagnosis

Start with the actual current `validation.json`, brief/revision, failing command
and file path. A transcript summary is a lead, not proof of current disk state.
Separate **observed**, **hypothesized**, **ruled out** and **next experiment**.
Do not promote "in-memory valid" into "the exporter/checker is wrong".

1. Reproduce the smallest failing part once. Compare in-memory, serialized and
   default-reloaded mesh counts, finite coordinates, bounds, watertightness and
   positive volume. The shared invalid-STL error reports reload facts.
2. For custom meshes, check precision at construction before changing export
   or validation. Use `m.Mesh64` with float64 vertices and uint64 indices before
   Booleans. A threaded ribbon built with float32 can produce tiny intersections
   that collapse under default STL vertex welding. A valid in-memory topology
   alone does not establish a robust printable export.
3. Change one cause and rerun the same default export/reload check. Keep its
   negative control and a regression covering the failing fit variants.
   Do not remove watertight/volume checks, globally tighten merge tolerance,
   or declare the failure a false positive without discriminating evidence.
   `process=False` on STL gives unstitched triangle soup, not proof of a solid.
4. Inspect the installed API before using unfamiliar methods. Prefer
   `importlib.metadata.version("manifold3d")` to assuming `__version__`; inspect
   the particular method's help rather than enumerating the entire kernel.
   Do not add SciPy solely to investigate a problem already exposed by basic
   mesh counts and the existing Manifold operations. On Windows, use ASCII
   diagnostic text or `python -X utf8`; an encoding error is not geometry evidence.
5. Each additional diagnostic must resolve a different open hypothesis. After
   two experiments that add no evidence, reassess and report the precise blocker
   instead of repeating analysis, rereading the same files or rewriting another
   nearly identical `_diag` script. Keep scratch scripts outside the project:
   root-level Python files participate in qualified source binding.
6. Across compaction or handoff, retain paths, revision, observed results, ruled-out
   experiments, unresolved hypotheses and the next executable check. Resume
   that check after verifying current files; do not restart the entire trace.
   State success only after the actual command, not while writing its script.

Track units through numerical diagnosis. For example, `6e-9 mm` is `0.006 nm`,
not `6 nm`; neither magnitude by itself excuses a failed export.
After a geometry repair, retain the prior exports/brief and use the supported
topology revision or recorded-failure recovery path. Do not requalify changed
geometry under the old identity or hand-edit failure evidence.

## Use the shared checker

Generated projects include `validate.py`, `checks.py` and `cadkit.validation`.
After exporting, run:

```powershell
python validate.py --browser "<Edge or Chromium executable>"
```

`CADKIT_BROWSER` is the default browser path when set. Browser checks additionally
need Playwright in the validation environment; geometry/export runtime does not.
Preflight the executable and Playwright before retiring qualification or
advancing a revision; a missing dependency must not consume an accepted handoff.
Publish browser evidence only after every browser check passes.
The checker reloads every current local and placed STL, compares bounds,
symmetric solid differences and the oriented triangle set, verifies manifest provenance/transforms and GLB
sharing/scale/colors, checks all static instance pairs with AABB pruning, and
exercises the real offline viewer. It uses native Manifold distance queries,
not optional SciPy proximity tracing.

For ordinary STLs, face order and cyclic triangle vertex starts may change;
the generated triangle set must still agree within 0.0002 mm. Region-bearing
local STLs additionally retain face order for finish bindings. Arbitrary
retessellation is not qualified by this exporter check. The aggregate Boolean
tolerance alone cannot excuse a missing small bore. Lightweight viewers must
match packed source geometry and metadata, not just component names.

Boundary-shell checks reject intersecting closed shells and invalid nesting
while allowing disjoint positive bodies, negative cavity shells and positive
islands within cavities. This is not a general self-intersection proof for a
single connected boundary shell. Invalid/nonfinite Boolean volumes fail;
signed roundoff no larger than 1e-9 mm^3 is counted by magnitude, never allowed
to cancel missing or added material.

GLB checks also compare the independently reloaded physical meshes to the
source, not just their outer bounds. Missing holes can preserve both bounds
and plausible rendering. Finish-color seams are welded only at exactly equal
positions for physical checks; no looser merge tolerance is used to hide lost
detail. The report's `exports.glb` records checked part count and maximum
solid difference in mm^3.

Write only project-specific assertions in `checks.check(context)`: actual
dimensions, holes, bores, placements and required gaps. Return concise measured
results as a JSON-compatible dictionary. `context` supplies `assembly`, `local`
and `placed` Trimesh dictionaries, placed Manifold `solids`, `require`,
`expect_bounds` and `expect_gap`. A deliberately intersecting design may declare
`ALLOWED_OVERLAPS = (("first_id", "second_id"), ...)` in `checks.py`; explain each
allowance. Unexpected overlaps greater than 1e-6 mm^3 fail; smaller positive
residuals and the numerical threshold are recorded, not silently discarded.
`expect_gap` independently checks overlap before measuring distance: zero
distance cannot distinguish contact from penetration. A zero expected gap
does not assert positive clearance. These numerical bounds are not hardware-fit
tolerances; use direct full-interface dimension/probe checks for critical fits.
The starter's passage probe covers the required bore, not just its central core,
so volume-compensating widening cannot hide a restricted section. The thin unit-test
wrapper must use the same allowances when the design requires them.

For small reusable assertions, use `context.expect_alignment` for placed
mesh-bound datums, `expect_concentric` for explicit local axes transformed by
placements, and `expect_gap_range` for actual solid separation. See the
[exact public contract](public-api.md). Successful measurements are recorded
under `relationships`, including IDs, datums, thresholds and units; these are
not blanket feature-integrity results. Explicit concentric axes do not prove
the corresponding hole was cut. Keep independent cavity/material probes and
affected-feature regressions.

Checked incremental handoffs expose an evidence-scoped `change_summary`, bound
to the current validation report hash. Quote its declared intent as declared,
not measured. Name its verified unchanged parts/transforms and measured
relationships precisely; null scalar evidence or an empty relationship list
does not establish preservation. Project-specific cap and other assertions
remain in the report's `project` section, not inferred semantic claims.

Full results go to `output\validation.json`; successful stdout is a compact
status/count/time summary. Read full diagnostics only when needed. Missing,
malformed or stale exports fail explicitly. Without a browser executable the
status is **geometry_passed_browser_not_run**, never an implied browser pass.
Model assertions and generic export agreement are complementary: an export
matching the wrong model does not establish that the user's design was met.
Keep an independent numeric/source oracle for reconstruction evaluations.

## Export contract

`Assembly.export` produces:

- `parts`: one ASCII STL per part definition in local coordinates.
- `assembled`: one ASCII STL per placed instance.
- `assembly.glb`: shared part meshes with named placement transforms.
- `viewer.html`: geometry and metadata embedded; no remote scripts/server.
- `manifest.json`: current file list, parameters, transforms, units and limits.

The lightweight viewer is the default. The explicitly selected
[embedded backend](viewer-backends.md) adds `viewer-scene.json`, `viewer-assets`
and a manifest `viewer` entry. The shared checker uses that entry to select
scene/runtime integrity and actual embedded-browser checks. Preview readiness
hashes the companion files too. Do not infer the active backend from leftover
files in a reused output directory.

STLs use mm coordinates but carry no unit field; instruct importers to use mm.
GLB uses metres for vertices and translation, preserving the documented Z-up
modeling convention rather than silently rotating the model.
ASCII STL avoids the float32 small-detail loss encountered in binary STL.
Test actual output: text encoding alone is not proof of correct geometry.

### GLB precision gates

Before creating export files, `Assembly.export` simulates the actual
mm-to-metres-to-float32 position conversion for each local part. It rejects
nonfinite/collapsed vertices, degenerate or non-volumetric physical geometry,
reversed triangles, triangle displacement beyond 0.0002 mm, and solid changes
beyond the shared Boolean-difference tolerance. This predicts serialization
loss; it is not merely a check of the original float64 mesh.

After serialization, the exporter reloads the staged GLB and applies the same
physical/geometry checks, plus exact finish assignment, shared-part references
and placed transforms/bounds. This catches serializer or format-path problems
the prediction cannot establish. Either GLB failure leaves the existing output
files and qualification untouched. `validate.py` repeats the actual GLB reload
checks later, so changed untracked GLBs do not evade geometry validation.

Keep detailed geometry near the part's local origin and express assembly
offsets with `Placement`. A large offset baked into vertex coordinates consumes
float32 precision; an ordinary-looking STL can therefore accompany a collapsed
GLB. The error identifies the part and suggests local-coordinate correction.
The exporter does not silently rebase coordinates, enlarge features, omit GLB
or substitute a different delivery format. If the geometry cannot be represented
within this contract, resolve the requested output explicitly.

These are GLB-specific gates, not full project qualification or a blanket
tangency rule. Independent dimensional/mating checks, normal STL reload and
browser checks remain separate. The exporter still permits an unchecked STL
preview to be published before the shared validator reports an STL failure.
Do not claim its entire multi-file publication is atomic.

Source inputs may be in inches but convert once at the model boundary. Do not
scale an already-normalized `Part` or `Placement` a second time.
Do not call STL "editable parametric CAD"; edit Python parameters and rebuild.

### Optional print-oriented delivery

Keep print poses separate from approved geometry and assembly placement.
[Manufacturing delivery](manufacturing-export.md) adds an opt-in 3MF companion
in a fresh destination, not a new default `Assembly.export` output. Its exact
source/plan/hash binding and serialized geometry checks do not change existing
qualification or turn omitted browser checks into a pass. Current recorded
approval and qualification are required; neither certifies fabrication.
No automatic geometry changes, bed placement, nesting or slicer execution occur.

## Input provenance in generated outputs

Tracked projects bind the brief snapshot, preview, manifest and validation
report to one revision identity. Before handing off, run
`python -m cadkit.revision verify design_brief.json output --validated`.
It rejects changed generated files and stale reports; success still does not
mean a skipped browser check or physical fit was verified. See
[revision state](revision-state.md) for lineage, correction and restore limits.

Carry the brief's unresolved assumptions and dimension statuses into the
assembly parameters/assumptions. Visual estimates must remain distinguishable
from measured geometry in the delivered artifacts, not just the conversation.

If the user asks for only source/STL, do not add a film, BOM, shopping exercise,
cut list or drilling template. Explain exclusions that materially affect use.

## File handling and delivery

The exporter stages a build before replacing generated files, but publication
is not an atomic transaction. A file lock or permissions error must be reported.
The exporter preserves unrelated files. After staging succeeds, it removes
only obsolete local/placed STLs named in the previous manifest, validating
their exact generated paths and refusing linked cleanup targets. The current
manifest is replaced last; this still is not an all-file atomic transaction.
The validator rejects extra STLs in `parts` or `assembled` rather than qualifying
a folder containing old or user-supplied geometry. Keep unrelated STLs elsewhere.
Never delete a whole user folder to "clean" an export.

Provide a short executable command, output path, units and remaining limits.
Include the project source, its local toolkit and requirements together so it
can run independently. A generated HTML viewer can be shared alone.
If the host can attach files, attach actual artifacts rather than merely
describing files that have not been generated.

Refresh a current review surface when supported instead of opening a new tab
for every scalar change. Preserve prior outputs for history; package source at
requested handoff or a meaningful checkpoint, not automatically on every edit.
Always validate the particular exports being delivered, including current
provenance; a previously passed report does not qualify a later modified build.

Keep separate outcomes for native agent execution, geometry/export validation,
host visual review, host-assisted recovery and user approval. Retain the failed
run when the host repairs or finishes artifacts, and identify the recovery as
such. Tests of package mechanics do not establish that new prompt guidance
improves agent behaviour; that requires fresh, bounded conversational trials.

## Evaluation scope

Helper and template checks verify the package mechanics. They do not prove an
LLM will consistently ask the right questions or interpret arbitrary designs.
The [revision evaluation](revision-evaluation.md) uses actual fresh conversations
for bracket, enclosure and simplified assembly revisions, including ambiguity,
adverse inputs and format limitations. Consult its per-turn evidence and trial
versions; one controlled conversation per case does not establish reliability
for arbitrary requests or fabrication suitability.
