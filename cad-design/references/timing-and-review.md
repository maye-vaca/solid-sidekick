# Stage evidence and revision review

## Timing the actual path

The runner records CLI-probe and ownership overhead, prompt admission, observed
model/tool/compaction spans, cleanup, first readiness and first host-reported
opening separately. Event receipt is timestamped in the reader, not when a
backlogged event is consumed. Unsupported/missing telemetry is `not_observed`;
an interrupted span is incomplete, not a successful duration or zero.
Model activity is provider/stream elapsed time, not measured GPU compute.

The runner supplies a scoped `CADKIT_STAGE_FILE` and run nonce to its CAD
children. Outside the runner these are optional:

```powershell
$env:CADKIT_STAGE_FILE = "C:\approved-work\evidence\stages.jsonl"
$env:CADKIT_PREVIEW_RUN_ID = "explicit-local-run"
python model.py
python validate.py
```

`export_preview` measures the real builder and export calls. The shared validator
measures its total invocation, rebuild, host-gate wait, project checks, export
reload checks, interference checks, browser checks when requested, and report
write. Readiness markers include geometry/export durations; timing evidence is
not part of hashed geometry snapshots, preserving reproducible exports.
The same-process incremental command does not build the model twice:
`geometry` records its full build and `validation_context` records fresh context
construction using that exported assembly. Its nested `validation_source_guard`
checks source/environment and brief stability after the acknowledgement gate.
Standalone validation retains `validation_rebuild`. These names distinguish
removed duplicate construction from retained mesh/context and check costs;
they are not evidence of partial-kernel caching.
Local CAD spans use the high-resolution monotonic performance counter; the
runner's cross-process orchestration origin remains a separate monotonic clock.

Existing delivery orchestration can instrument its actual packaging operation:

```python
from cadkit.timing import stage
with stage("packaging"):
    # Execute the existing archive creation/verification here.
    create_and_verify_archive()
```

This is not a new packaging engine or an automatic performance optimization.
`run-summary.json` groups scoped stage evidence; malformed evidence is explicitly
invalid, and mismatched-run records are counted rather than adopted. Nested
validation stages overlap the validation total, and tool spans can include all
CAD stages. Do not sum these as disjoint time or infer end-to-end savings from
geometry alone.

`first_ready_orchestration_seconds` includes the CLI probe and owned launch.
`first_visible_preview` is only `host_reported_open` after a matching,
post-publication host acknowledgement; otherwise it is `not_observed`.
Its orchestration seconds measure receipt of that evidence, not the exact
first rasterized frame. First readiness/open observations survive republishing.
Old `first_preview_seconds` retains its cumulative-attempt clock for compatibility.

## One current revision-review panel

Tracked exports add `review.html` and `review-state.json`, both hashed by the
manifest. Preview notifications and starter `--open` use `review.html`.
Untracked legacy exports still use `viewer.html`. Its model metadata and
limitations start collapsed as well; existing exported files are not rewritten.
The read-only review shell reuses the established lightweight renderer for
both views, including when primary exports use the optional embedded backend;
it does not alter the private SDK's public API or require new runtime assets.

By default, reusing an output records the last tracked revision as a reference. For new
output folders, name an existing ancestor explicitly:

```powershell
python model.py --output .\revision-02 --previous-output .\revision-01 --open
```

Prior artifacts are verified before adoption and never modified. The comparison
keeps only current/prior geometry, not an ever-growing history. An unchanged-ID
re-export retains the same prior reference. Unrelated lineage, altered prior
files and incompatible coordinate conventions are rejected.

The page opens with one full-width isometric **Current model**. **Compare revisions**
reveals the prior reference and synchronized comparison presets; it is disabled
when no prior reference exists. Turning comparison on or off preserves the
camera, selection, visibility and pending update. The preference is stored
with that page's browser-session UI state. Narrow layouts stack the two views.
Revision IDs/hashes, captured prior validation status, the deliverable and
file-loading controls remain available under **Review details and updates**.
Staging an update opens that disclosure but does not apply the revision.
The short unchecked-snapshot and concept/fit/safety caveats remain visible.

Fresh lightweight exports use a pale neutral canvas, dark text and restrained
blue controls. The compact view-control tray sits below, not over, the model;
the **Components** button at the right of that tray reveals the component picker.
The picker starts closed to leave the full model width available. When opened,
it sits alongside the model on wide screens and follows the tray on narrow
screens. Its search, visibility checkboxes, selection, Show/Hide all, Isolate
selected and Fit selected controls remain available. Enter or Space operates
the disclosure button; Tab reaches the picker and Escape from within it closes
it and returns focus to the button. Closing and reopening retains the filter,
selection and visibility without resetting the camera or applying a revision.
Each comparison view has its own disclosure. Expanded notes and inspection tools
take normal document space rather than covering geometry. Long names and controls
wrap, with scrolling available
for larger component lists. On wide screens the picker fills the combined model
and control-tray height without its content enlarging those grid rows.
This presentation is included in newly scaffolded
projects; existing historical exports are not rewritten. Rendering, units,
offline single-file packaging and the optional backend contract are unchanged.

The **Theme** selector offers **System**, **Light** and **Dark** in standalone
and review pages. System follows the browser's color preference initially;
an explicit choice is saved locally when browser storage is available.
Storage is optional: a visible notice explains read/save failures and the
selected theme still works for the open page. The review shell supplies its
theme to both sandboxed views, including after Apply, without granting them
storage access. Theme changes only repaint the UI, canvas and approximate
inspection overlays; they do not stage or apply geometry, reset the camera,
selection or visibility, clear measurements, or change packet identity.

Both views use one physical-mm orthographic frame, not independently
normalized fits. Camera, zoom, pan and component-ID visibility synchronize.
Presets deliberately reset the shared camera. Ordinary interaction does not.
Resizing or revealing a hidden frame does not broadcast unchanged camera state
back over a newer interaction. The embedded renderer avoids duplicating the
page title and caveat; standalone viewers retain both.

Drag orbits, moving two fingers together or Shift/right-drag pans, and a
two-contact pinch or the wheel zooms. Two-contact input uses the first two
active contacts, batches their moves per animation frame, and waits for 6 CSS
pixels of midpoint or separation movement before selecting pan or zoom.
If only one contact has moved, recognition allows up to 60ms for the other
contact's event before deciding, avoiding false pinches from staggered delivery.
The selected gesture stays locked until a participating contact changes:
lift and touch again to switch between two-finger pan and pinch. This prevents
small finger wobble during a pan from zooming. Pinch changes zoom only;
two-finger pan changes screen-space pan only, never orbit. Releasing or
canceling one contact retains the others without a camera jump. Losing focus
cancels active gestures. Zoom limits and wheel behavior are unchanged.
The renderer's depth range includes the framing span, keeping geometry within
the camera's declared frame visible during large positive/negative-depth motion
without changing the camera, zoom, or projected size.
The focusable canvas supports arrow-key orbit, Shift + arrow pan, + / - zoom
and Home to fit visible geometry. **Move / zoom** also exposes click/tap
alternatives to dragging and scrolling. Components have named visibility
checkboxes, selection buttons with pressed states, dimensions and materials.
Model metadata and assumptions remain in keyboard-operable disclosures.
Input boundaries contrast by at least 3:1 with adjacent surfaces in both themes.
Filter-result counts use a polite, atomic status region without moving focus
or changing geometry visibility.
These controls and source/DOM checks are accessibility improvements, not a
claim of WCAG conformance or screen-reader/assistive-technology certification.

Each review view also has **Inspect mesh (approximate)**. Enable mesh picking,
then click/tap a visible triangle to read point A's world XYZ coordinates in mm;
pick B for the straight-line distance. A third successful pick starts a new pair.
Arrow keys move a crosshair and Enter (or **Pick at crosshair**) picks there.
Escape exits picking. While picking, primary dragging does not orbit or select;
disable picking for normal orbit, or use the existing camera controls.
Shift/right-drag still pans. A second touch converts picking into two-finger pan or pinch zoom
without adding a measurement; a remaining touch cannot orbit or pick until
all contacts are released. Misses leave measurements unchanged.
**Clear measurements** clears only the picked points.

These are approximate measurements of the exported float32 triangle mesh,
not sourced/nominal dimensions, exact CAD geometry, minimum clearances or fit
verification. Markers are overlays and may appear through other surfaces.
Hidden components cannot be picked; their existing readouts are marked hidden
and their markers are suppressed. Measurements stay local to each displayed
revision/view and are not synchronized as camera or selection state. Staging
an update and toggling comparison preserve them; explicit Apply or reloading
the page resets them, so old points cannot label a newer mesh.

**Mesh section**, in the same inspection disclosure, intersects the visible
triangles with a world-axis plane. Choose its normal X/Y/Z and world offset in
mm, then **Update section**. Changing the normal starts at that axis's model
midpoint. The resulting lines overlay the unchanged 3D model and appear in a
separate fitted 2D profile; named world-coordinate ranges and spans remain
approximate mesh measurements, not sourced dimensions. No camera preset,
selection, visibility or model cut is applied. Hidden geometry is excluded.
Invalid offsets retain the last valid section with an explicit error; an
empty intersection is reported instead of reusing an old contour.
Coplanar triangles are omitted and counted, with the plane tolerance shown.
The profile does not establish closed loops, area, watertightness or an exact
CAD section. Like picked points, sections are per-view inspection state:
staging and comparison toggles retain them; Apply/reload resets them.

**Approximate visual highlighting** is a separate, opt-in visual aid. It compares
the already checked current/prior packets, matching triangles within the same
physical instance ID (or legacy component name), regardless of vertex order,
at the displayed coordinate tolerance. Amber marks unmatched current triangles;
magenta marks unmatched prior triangles when **Compare revisions** is visible.
Visibility, camera, selection and pending revisions are not changed. The
existing WebGL renderer redraws those mesh triangles; no replacement renderer,
new packet fields, external assets or guardrails-summary integration is needed.

This is not a Boolean shape difference or semantic feature-change evidence.
Remeshing and component-ID changes can highlight unchanged shape. Coordinate
matches within tolerance do not prove exact geometry or preservation.
Colors/materials, sourced dimensions and declared preservation scopes are not
comparison inputs. Counts describe unmatched triangles, including hidden ones;
hidden components stay hidden. Staging and comparison toggles retain the
displayed revision pair's highlighting; Apply/reload turns it off and discards
its cached result rather than reusing old face indices on new geometry.

In the same panel use **Load newer review** with the newer `review-state.json`.
The packet and brief hashes are checked before staging an update. **Apply newer
revision** preserves world-space camera and matching visibility; it defers while
a pointer interaction is active. New component IDs default visible. Browser
session storage, when available, retains UI preferences, never old geometry.
Reloading a file older than the revision already shown in that panel blocks
rendering instead of silently restoring old geometry when that last-shown
identity was saved. Sandboxed hosts may deny session storage. A separate status
notice then explains that controls still work in memory for the open page,
but preferences and last-shown revision protection cannot survive reload.
Persistence stops after a storage failure instead of retrying on each camera
change or replacing revision/update messages. Invalid saved JSON and unexpected
storage errors are reported separately from denied/unavailable storage.
The last-shown identity remains the recovery floor: after showing C and
reloading embedded A, intermediate B cannot unblock the page. A checked packet
for exactly C can recover the display, or a descendant can advance it. The
same revision ID with a different brief hash cannot recover it.

The default checked host recipe uses
`python -m cadkit.incremental verify --include-packet` for direct serialized
data transport to `cadReview.loadHandoff(result)` in the **existing** panel.
It verifies exact packet bytes and revision identity before staging; no `fetch`
of local files, server or browser-security change is needed. This
does not navigate/reload or automatically apply. Confirm the returned pending
identity with `cadReview.getState()` and leave **Apply newer revision** to the
user. See [the complete handoff recipe](regions-and-incremental.md) for first
opening, exact checked data and the manual file-chooser fallback. Never inject
custom reload banners or claim packet publication means visible application.
Older already-open pages without `loadHandoff` can still use their file
chooser with a compact verified packet; do not reload away the user's view
merely to gain the newer staging API.

Treat missing existing-panel access, unsupported JavaScript/data transport or
an unavailable file chooser as explicit host capability blockers. Preserve the
panel and provide the checked packet path for the user's manual load; do not
replace/reopen `viewer.html` or `review.html` as a substitute for staging.
Record the actual panel handle and before/after active and pending identities,
camera, selection and visibility. Report **pending** only after observing the
matching pending identity, and **applied** only after observing an actual user
Apply and the new active identity. Disk exports alone establish neither.
Browser automation tests demonstrate tool mechanics, not native conversational
acceptance or an actual user's Apply.

For changed-feature review, inspect matching before/after framing and a useful
oblique close-up containing the changed feature AND affected neighbors. Do not
hide a collision by isolating the changed part or cropping out the neighbor.
After the user applies, use the existing synchronized comparison; before that,
retain pending geometry and inspect labeled offline evidence separately if
needed. See [feature-preservation evidence](validation-and-delivery.md#feature-preservation-after-an-edit).

Current geometry is explicitly **unchecked at export**. A prior validation label
is a captured report status tied to its old manifest, not live certification.
Run the shared validator and `revision verify --validated` separately. The
offline page cannot detect external disk edits while idle: refresh or explicitly
load newer data. Different file URLs/panels have separate UI state; no global
revision registry, live file watcher, user approval or fabrication certification
is claimed.
