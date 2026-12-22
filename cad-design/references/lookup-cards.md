# Exact topic cards

Use `python "<skill>\scripts\lookup.py" --list` before scaffolding or installing.
Keys are exact, not fuzzy searches. Each result includes canonical AST signatures
where applicable and explicit bounded access to its full contract.
Other mechanical helpers remain in the [canonical API index](public-api.md#mechanical-feature-index);
this is deliberately not a second catalog/implementation.

## Initial model

Generic workflow, no supplied shape or executable plan. Use approved
interpreter/cwd and host capabilities; metadata never grants execution.
Use exact bounded API lookup, not guessed SDK names/probes; inspect the
relevant contract after an actual API failure.

1. Resolve deliverable/consequential choices; reuse actual facts/delegation.
   If unresolved, show/inspect cheap checkpoint alternatives, ask and wait.
   Keep accepted work intact.
2. Existing project: reuse it. Inspect `python -B -m cadkit status --compact`
   and `python -B -m cadkit execution show`; missing/stale state is not progress.
3. New design: select a source generator below only for matching supplied
   intent/values. Otherwise use the illustrative starter:
   `python -B "<skill>\scripts\new_project.py" "<new-project>"`.
   One creator once; never scaffold over an existing/generated project.
   Change there, then `python -B -m cadkit doctor --compact`. Reuse dependencies;
   install only after a real finding/intentional change with approval.
4. Adapt `model.py`, sourced `design_brief.json` and independent `checks.py`
   together; inspect rather than rewrite correct generator output. A riser
   copy is not your design. Keep mm/+Z-up, explicit mm/in normalization once,
   canonical revision/exports and void/material/affected-feature/neighbor checks.
   Bounds/volume alone do not prove preservation.
5. Ready source: `python -B -m cadkit.incremental qualify`, then
   `python -B -m cadkit.incremental verify`. Supply approved `--browser` for
   browser checks; otherwise report geometry-only. Metadata is not an ABI/
   geometry pass. Preserve failures; use revision/recovery after publication.
6. Inspect actual review evidence; separate exported/checked/displayed/pending/
   applied. Keep the existing panel/state; only the user chooses Apply.
   Missing access/denial is a blocker, not another transport route.

Execution plans/read records are optional metadata, not execution proof or permission.
Full contracts and generated README/PROJECT_GUIDE remain available. No software
check proves physical fit, fabrication or human approval.

## Revision

Use the approved interpreter from the existing project; inspect
`python -m cadkit status --json` and verify current evidence. Preserve accepted
source/brief/exports while resolving scope. Dimensions keep sourced mm/in facts;
placement/relationship checks are mm, rotation is degrees.

For a sourced scalar update JSON, do not edit the brief first:

```powershell
python -m cadkit.incremental revise --revision correction-02 --delta "Authorized correction" --updates .\correction.json
python -m cadkit.incremental verify
```

Scalar admission requires unchanged source and declared dependencies; all
geometry is rebuilt/checked, not cached. For code/topology, edit model/related
checks but retain accepted brief/exports, then full-tier `revise --tier topology`
with fresh ID, delta and actual browser. Do not requalify changes under an old ID.
Check affected features/neighbors, including fused details, and actual exports.
Verified summaries distinguish declared intent from measured preservation.
Use `verify --include-packet` only for approved transport, not a chat dump.
Retain the same review panel, confirm pending identity; only the user Apply.
No missing capability or denial authorizes a fallback transport.

## Recovery

Failure is not rollback or approval. Keep the advanced failed brief, diagnostics,
accepted exports and qualification history. Use the approved project interpreter.
First inspect `python -m cadkit status --json` and the actual failure evidence;
fix its cause, not the independent requirement.

After confirming a matching recorded failure and intact current/ancestor exports:

```powershell
python -m cadkit.incremental revise --recover --tier topology --revision repair-03 --delta "Authorized repair" --browser "<actual approved browser>"
python -m cadkit.incremental verify
```

Supply `--previous-output` for an intact ancestor if needed. No intact baseline
or unreadable manifest requires restoring an intact project snapshot, not
fabricating records or bypassing guards. `qualify` may renew current consistency
only when publication guards permit; never reuse an old ID for changed geometry.
Datum/units and source requirements remain those of the authoritative brief.
Checks: intact baseline hashes, current source/export/validation bindings,
affected-feature preservation and required real browser evidence.
Pending review, user Apply and actual approval remain separate states.

## Assembly

Local solids/translation are mm; explicit Part/Placement mm/in normalize once.
+Z is up. Placement uses local X/Y/Z Euler degrees, then translation.
IDs start with a letter, contain letters/digits/underscore/hyphen, are unique
ignoring case and avoid platform device names. Union fused material; an
overlapping assembly instance is not a Boolean union or a fit proof.

```python
from cadkit import Assembly, Part, Instance, Placement
from cadkit.geometry import box
a = Assembly("Coupon", "+X right, +Y back, +Z up; mm")
a.add_part(Part("panel", box(20, 12, 4), "Panel", "Illustrative", "#58b9c9"))
a.add_instance(Instance("lower", "panel"))
a.add_instance(Instance("upper", "panel", Placement((0, 0, 10))))
```

This is an in-memory composition, not a tracked/qualified export. Keep the
generated model's provenance/readiness/revision publication path.
Checks: two placed bounds and part/instance counts; expected face gap is 6 mm.
Independent geometry/export checks belong in checks.py/shared validate.py.
Material/color metadata and no-overlap do not certify physical function.

## Checks

Adapt `checks.check(context)` only for project requirements. Return a small
JSON-compatible measurement dictionary; shared validate.py reloads exports,
checks manifest/GLB/STL and static interference. Do not duplicate its pipeline.
Bounds and gaps are mm in the placed +Z-up frame, not camera coordinates.

```python
def check(context):
    context.require(len(context.assembly.instances) == 2, "Expected two panels")
    context.expect_bounds("lower", [[0, 0, 0], [20, 12, 4]])
    context.expect_gap("lower", "upper", 6)
    return {"panel_count": 2}
```

Composition assumes the assembly topic's two panels. Derive real thresholds
from independent sourced requirements, never from a failing result. Retain
full-bore/floor/material probes and named affected neighbors/fused caps; bounds
or aggregate volume alone cannot prove feature survival.
No browser means geometry_passed_browser_not_run, not a viewer pass.
After successful qualify + current freshness verify, inspect actual validation
and verified handoff; reuse exactly covered checks while source/brief/exports
match. Diagnose only missing requirements, errors, contradictions or stale
hashes via bounded exact contracts, not a parallel guessed SDK/reload pipeline.
Use returned paths; inventory once if needed without truncation. Review launch
is not observed rendering; denied/not_run stays blocked/unverified, never Apply.
Pointers: templates/checks.py and validation-and-delivery.md; use qualify then
verify, not custom validation/recovery infrastructure or invented approval.

## Box

Datum: lower corner (0,0,0), +X width, +Y depth, +Z height; mm.
All dimensions must be finite positive numbers, not booleans.

```python
from cadkit.geometry import box
solid = box(20, 12, 4)
```

Check independently: bounds [[0,0,0],[20,12,4]], one connected solid and 960 mm^3
volume; repeat relevant checks on actual exports through the shared validator.
This is unqualified illustrative geometry, not a physical-strength claim.

## Cylinder

Datum: XY centered, base Z=0, axis +Z; radius/height in mm, not diameter.
Finite positive dimensions, no booleans; integer segments >=3.
Inscribed faceted polygons are not exact circles or a fit allowance.

```python
from cadkit.geometry import box, cylinder
solid = box(20, 12, 4) - cylinder(2, 6).translate((10, 6, -1))
```

Check independently: passage at (10,6) through both faces and retained stock
away from bore; nominal diameter is 4 mm. Bounds alone are insufficient.
Pointers: templates/checks.py full-bore probes and shared export reload checks.

## Plate with through holes

Datum: lower corner (0,0,0), width X, depth Y, thickness Z; all mm.
Each hole is (x, y, diameter), NOT radius or a nested coordinate pair.
Positive dimensions/diameters; each entire hole must fit strictly inside stock.
Caller checks edge walls, spacing, actual passage and feature preservation.

```python
from cadkit.geometry import plate_with_holes
solid = plate_with_holes(40, 30, 6, [(10, 15, 4), (30, 15, 4)])
```

Check independently: [[0,0,0],[40,30,6]], one solid, full through probes at both
centers and retained material around them. Repeat on actual exported geometry.
Pointers: templates/checks.py, scripts/foundation/tests/test_foundation.py and shared
validate.py export reloads. No hardware standard/fit/approval is inferred.

## Flat-bottom blind bore

Provisional cutter, not a finished part. All lengths are mm, XY axis (0,0),
stock Z=0..stock_thickness; floor = stock_thickness - bore_depth.
Finite positive real lengths, no booleans; bore_depth < stock_thickness;
integer segments >=3. Diameter spans faceted cylinder vertices, not flats.
Only the top overruns; overrun is not extra in-stock depth or compensation.
No drill point, automatic placement, tap or hardware fit is supplied.

```python
from cadkit.geometry import box, blind_bore_tool
solid = box(30, 24, 8)
solid -= blind_bore_tool(10, stock_thickness=8, bore_depth=5).translate((15, 12, 0))
```

Check independently: opening diameter/location, floor Z=3, retained closed
floor/side walls and one solid; bounds/volume alone cannot distinguish through.
Pointers: scripts/foundation/tests/test_foundation.py blind-bore section/material and
export-reload tests; adapt project checks.py using its independent bore probes.
Unspecified flat-bottom versus drill-point/through topology needs a real choice.

## Bounds alignment

World-axis mesh bounds datums, mm. Axis x/y/z; first_at/second_at min/center/max.
Offset is second minus first; finite nonnegative tolerance. Not face detection,
bore-axis detection or a constraint solver.

```python
def check(context):
    return context.expect_alignment("lower", "upper", axis="x")
```

Use with the assembly topic's panels. Independent check: both X centers are
10 mm; also check dimensions, actual bore/material and affected neighbors.
Pointer: tests/test_shared_validation.py; successful relations are recorded
under validation.json relationships, failures raise.

## Explicit axis concentricity

Each origin/direction is a finite part-local mm length-three vector transformed
by placement. Directions must be nonzero; opposite directions mean the same
axis. Tests angle and maximum transverse displacement of both origins.
Finite nonnegative linear tolerance; angular tolerance is degrees, <90.
Supplied datums do NOT detect cylindrical surfaces or establish a hole exists.

```python
def check(context):
    return context.expect_concentric("lower", "upper",
        first_origin=(10, 6, 0), first_direction=(0, 0, 1),
        second_origin=(10, 6, 0), second_direction=(0, 0, 1))
```

With the assembly topic's panels, these are coincident declared Z axes even
though panels have NO holes. Retain independent full-bore/material probes.
Pointer: tests/test_shared_validation.py; returns/records measurements or raises.

## Solid gap range

Actual placed Manifold solid separation in mm, not bounds or motion clearance.
Finite nonnegative bounds, maximum >= minimum; tolerance finite/nonnegative.
Invalid Booleans or overlap >1e-8 mm^3 fail even at minimum=0. Bounded signed
roundoff uses magnitude. Touching allowed only at zero minimum; positive
minimum requires real positive separation even if tolerance could admit contact.

```python
def check(context):
    return context.expect_gap_range("lower", "upper", 5.9, 6.1)
```

Use with the assembly topic's panels: independently expected facing gap is 6 mm.
Pointer: tests/test_shared_validation.py; success records relationships,
failure raises. Retain wall/bore/material and affected-feature checks.
One static pose does not establish swept motion, arbitrary integrity or fit.
