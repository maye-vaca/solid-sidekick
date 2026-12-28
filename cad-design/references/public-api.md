# Public API: complete contracts

For a bounded phase/API entry, run
`python "<skill>\scripts\lookup.py" --list`, then an exact topic key.
Each card includes datum/units, constraints, a tiny composition and check
pointers; signatures come from canonical source without importing CAD packages.
`TOPIC --contract --page N` exposes every line of its full section explicitly,
in pages bounded by both 120 lines and 5,000 emitted characters.
Other helpers remain indexed below; cards never waive required safeguards.

Use the existing project Python. Resolve the skill folder once. Scaffold only
into a new destination:

```powershell
python "<skill>\scripts\new_project.py" "<new project>"
python "<project>\model.py"
python "<project>\validate.py" --browser "<Edge or Chromium executable>"
```

An existing working environment needs no reinstall. `CAD_VALIDATION_PYTHON`
and `CADKIT_BROWSER`, when supplied by the host, identify those executables.
Install requirements only after an actual missing-dependency failure or an
intentional dependency change. Browser automation additionally uses Playwright.

An experiment requiring an exact installed candidate must instead use
[checked installed-candidate execution](checked-execution.md) for each modeling
and independent verifier process. It pins the current installation without
changing normal project-local runtime behavior or relaxing the modeling contract.

## Local empirical fit observations

From an updated design project, use the following command to bind a sourced
physical observation to the exact tested
tracked export without changing its brief, geometry, revision or files.

```powershell
python -m cadkit fit record .\trial.json --output .\output
```

`python -m cadkit fit list` reads the persistent per-design log, including
historical trials. See [trial JSON and boundaries](../templates/PROJECT_GUIDE.md#local-physical-fit-trial-log).
The gitignored `.cadkit-local\fit-trials` directory is outside generated output,
not shared toolkit data. Back it up with the design. Hash consistency is not
physical-fit verification, geometry qualification or authenticated provenance.
An actual authorized adjustment still uses the existing sourced revision path;
reference the trial in the correction's source/delta, never auto-promote an
observed fit to a confirmed nominal dimension.

## Mechanical feature index

The mechanical-feature set contains **14 provisional helpers**: eight subtraction
tools, four positive solids and two position layouts. These are bounded geometry
contracts, not frozen APIs, hardware presets or SOLIDWORKS feature equivalents.
Existing primitives and the internal-thread cutter remain available separately.
Follow a link for the complete signature, example, constraints and evidence.

| Kind | Helper and recipe | Important distinction |
|---|---|---|
| Cutter | [`counterbore_tool`](#provisional-mounting-hole-helpers) | Through passage with a larger flat-bottom recess; explicit recess depth. |
| Cutter | [`countersink_tool`](#provisional-mounting-hole-helpers) | Through passage with a conical opening; full included angle determines recess depth. |
| Cutter | [`slot_tool`](#straight-mounting-slots) | Straight rounded-end through-slot; length is end-to-end. |
| Cutter | [`hex_nut_pocket_tool`](#hex-nut-pockets) | Blind hex recess sized across flats; no passage or nut retention supplied. |
| Cutter | [`blind_bore_tool`](#flat-bottom-blind-bores) | Flat-bottom blind cylindrical recess; depth includes the entire recess. |
| Cutter | [`drill_point_bore_tool`](#drill-point-blind-bores) | Blind cylindrical recess with an ideal conical point; straight depth excludes the extra point depth. |
| Cutter | [`rounded_rect_pocket_tool`](#rounded-rectangle-pockets) | Blind pocket; `depth` is the Y opening extent, `pocket_depth` is the downward cut. |
| Cutter | [`annular_groove_tool`](#annular-face-grooves) | Blind top-face ring recess with a floor and central island; not a radial shaft groove. |
| Positive solid | [`mounting_boss`](#mounting-bosses) | Annular material with explicit root overlap; does not drill its supporting base. |
| Positive solid | [`enclosure_lip`](#rectangular-enclosure-lips) | Rectangular rim; height is visible above the attachment plane, excluding root overlap. |
| Positive solid | [`enclosure_shell`](#open-top-rectangular-enclosure-shells) | Open-top rectangular body; height includes the retained floor. |
| Positive solid | [`gusset_rib`](#triangular-gusset-ribs) | Triangular rib; explicit base and wall datums with separate root overlaps. |
| XY positions | [`bolt_circle_positions`](#bolt-circle-layouts) | Full-circle centers; diameter is measured through centers, not feature edges. |
| XY positions | [`rectangular_grid_positions`](#rectangular-grid-layouts) | Centered rows/columns; X/Y pitches are center-to-center, not edge gaps. |

A **bore** is a hole/cavity; **through** means it opens through both stock faces,
while **blind** means it stops inside the stock. Blind does not imply a flat
bottom: choose the flat-bottom or drill-point contract explicitly. A counterbore
has a stepped flat shoulder; a countersink has a tapered opening.

All eight cutters use local stock Z=0 through `stock_thickness` and must be
subtracted from actual stock. Blind cutters overrun only the top; through cutters
overrun both faces. Overrun is a Boolean extension outside stock, not extra
in-stock depth or manufacturing compensation. Place/rotate the tool explicitly.
Positive solids are material to union, not overlapping assembly parts. Layouts
return immutable XY pairs, not solids, feature rotations or clearance checks.
Coordinates differ between centered cutters/bosses and lower-corner shells/lips;
use the linked datum contract rather than assuming a common origin.

The regressions independently measure feature sections, transitions and retained
material, reject meaningful incorrect controls, and repeat representative checks
on actual STL/GLB reloads. New-project smoke coverage exercises the complete set
from a copied runtime. This is sampled geometric evidence, not physical fit,
load, sealing or manufacturing acceptance. Check each finished design and its
exports; keep observed physical results in the separate
[local fit log](#local-empirical-fit-observations), without treating a logged
observation as toolkit-wide certification. Existing designs and saved review
projects are not migrated automatically.

## Modeling contract

For an unfamiliar mating/moving/manufacturing feature, use the
[mechanical idiom guardrails](mechanical-idioms.md) before choosing geometry.
They distinguish available helpers from project-specific prototypes and
unsupported functional/production claims.

For requested parts/assembly instructions, use the qualified construction
variant and [construction publication](construction-production.md):
`python -m cadkit.construction --plan .\construction-plan.json --output .\construction-01`.
It binds guide, quantities, storyboard/video and review to one checked revision;
bounded translational access checks are not physical/fabrication approval.

```python
from cadkit import Assembly, Part, Instance, Placement
from cadkit.geometry import box, cylinder, plate_with_holes

a = Assembly("Example", "+X right, +Y back, +Z up; mm",
             assumptions=["Nominal stock; fit unverified"], parameters={"stage": "concept"})
a.add_part(Part("panel", box(100, 60, 4), "Panel", "Plywood", "#d9b079"))
a.add_instance(Instance("lower", "panel"))
a.add_instance(Instance("upper", "panel", Placement((0, 0, 30))))
```

Callable forms:

- `box(width, depth, height)`: lower corner origin, +X/+Y/+Z extents, mm.
- `cylinder(radius, height, segments=96)`: +Z axis, base Z=0, XY centered.
- `plate_with_holes(width, depth, thickness, holes)`: each hole `(x, y, diameter)`.
- `bolt_circle_positions(diameter, count, *, start_angle_deg=0.0)`:
  **provisional full-circle XY layout**, centered at (0, 0), returning immutable
  `(x, y)` pairs. Diameter passes through hole centers; count is at least two.
- `rectangular_grid_positions(columns, rows, *, pitch_x, pitch_y)`:
  **provisional centered rectangular XY layout**, returning immutable `(x, y)`
  pairs. Positive pitches are center-to-center spacings; counts are at least one.
- `blind_bore_tool(diameter, *, stock_thickness, bore_depth, overrun=1.0,
  segments=96)`: **provisional flat-bottom blind top-face cutter**, XY-centered.
  Stock Z=0..thickness; floor at `stock_thickness - bore_depth`. Top overrun only.
- `drill_point_bore_tool(diameter, *, stock_thickness, cylindrical_depth,
  included_angle_deg, overrun=1.0, segments=96)`: **provisional blind cutter with
  an ideal conical point**, XY-centered. Cylindrical depth excludes the additional
  tip depth; full point angle is required. Top overrun only; no breakthrough.
- `counterbore_tool(through_diameter, counterbore_diameter, *, stock_thickness,
  counterbore_depth, overrun=1.0, segments=96)`: **provisional** top-face
  subtraction tool; axis X=Y=0, stock Z=0 through `stock_thickness`, mm.
  Thickness and recess depth are keyword-only. See the mounting-hole recipe below.
- `countersink_tool(through_diameter, countersink_diameter, *, stock_thickness,
  included_angle_deg, overrun=1.0, segments=96)`: **provisional** top-face
  conical subtraction tool in mm, with the same axis/stock datum. The included
  angle is required in degrees; recess depth is derived, not independently set.
- `slot_tool(length, width, *, stock_thickness, overrun=1.0, segments=96)`:
  **provisional** straight rounded-end through-slot, XY-centered and long axis
  along +X. Length is end-to-end, not the distance between cap centers.
- `rounded_rect_pocket_tool(width, depth, *, corner_radius, stock_thickness,
  pocket_depth, overrun=1.0, segments=96)`: **provisional blind rounded-rectangle
  cutter**, XY-centered; width along X and depth along Y. Four equal corner
  radii, four straight sides and a flat floor; top overrun only.
- `hex_nut_pocket_tool(across_flats, *, stock_thickness, pocket_depth,
  overrun=1.0)`: **provisional** top-face blind regular-hex cutter, XY-centered
  with a flat facing +X. Screw passages and fit allowances are separate.
- `mounting_boss(outer_diameter, bore_diameter, *, height, base_overlap,
  segments=96)`: **provisional positive annular solid**, not a cutter.
  XY-centered, attachment plane Z=0, root at `-base_overlap`, top at `height`.
- `annular_groove_tool(inner_diameter, outer_diameter, *, stock_thickness,
  groove_depth, overrun=1.0, segments=96)`: **provisional top-face blind ring
  cutter**, XY-centered; flat floor at `stock_thickness - groove_depth`.
- `enclosure_lip(outer_width, outer_depth, *, wall_thickness, height,
  base_overlap)`: **provisional positive rectangular rim**, not a cutter.
  Lower XY corner (0, 0), attachment plane Z=0, root at `-base_overlap`,
  top at `height`. Wall thickness offsets every inner edge, not a scale factor.
- `enclosure_shell(outer_width, outer_depth, *, height, wall_thickness,
  floor_thickness, overrun=1.0)`: **provisional open-top rectangular solid**,
  lower corner (0, 0, 0), uniform inward wall offset and retained floor.
  Height is the total outside height, including the floor.
- `gusset_rib(length, height, thickness, *, base_overlap, wall_overlap)`:
  **provisional positive triangular rib**, centered across Y. Base datum Z=0,
  wall datum X=0; visible legs extend in +X/+Z, roots in -Z/-X.
- `internal_thread_tool(major_diameter, pitch, height, *, radial_clearance=0.0,
  steps_per_turn=144)`: simplified single-start right-hand 60-degree internal
  thread cutter in mm. Full threads cover Z=0 through `height`; the tool
  overruns both faces for subtraction. Requires positive dimensions, a nominal
  major greater than `1.08253 * pitch`, nonnegative finite clearance and integer
  requested resolution of at least 12 steps/turn. The request is a floor:
  the helix and bore core use enough facets to limit radial chord sag to
  2% of profile depth or 0.01 mm, whichever is smaller; helix steps round up
  to a multiple of four. This is a geometric approximation bound, not a
  thread-fit tolerance or class. See the thread recipe below.
- `Part(id, solid, name, material, color, units="mm", notes="", visual_regions=())`.
- `VisualRegion(id, name, color, triangles)`: disjoint final physical-mesh triangle
  indices, not extra solids. Import from `cadkit`; derive after final Booleans.
  See [physical finish regions](regions-and-incremental.md) for segmentation and export limits.
- `Placement(translation=(0,0,0), rotation=(0,0,0), units="mm")`: X/Y/Z Euler
  degrees locally, then translate. `matrix()` returns its 4x4 mm transform.
- `Instance(id, part_id, placement=Placement())`.
- `Assembly(name, coordinate_system, assumptions=[...], parameters={...})`;
  use fresh lists/dicts. `add_part`, `add_instance`, `meshes`, `export`.

Parts accept Manifold solids. `+` unions, `-` subtracts, `^` intersects;
`.translate((x,y,z))`, `.rotate((rx,ry,rz))`, `.scale((sx,sy,sz))` return solids.
Manifold's own cylinder order differs: `m.Manifold.cylinder(height, radius,
circular_segments=96)`. Use focused Manifold docs only for unfamiliar geometry.
Parts and placements normalize explicit `mm`/`in` once; never double-scale.
IDs start with a letter, contain letters/digits/underscore/hyphen, are
case-insensitively unique and must avoid platform device names.

### Provisional mounting-hole helpers

The first increments are counterbore, countersink and straight-slot cutters,
not a Hole Wizard, hardware catalog or permanent API commitment. Revise these
experimental interfaces as concrete designs teach us what is useful.
Curved slots and standards-based presets remain separate future work.

`counterbore_tool` requires finite positive real dimensions (not booleans),
`counterbore_diameter > through_diameter`, `0 < counterbore_depth < stock_thickness`,
and an integer `segments >= 3`, as with `cylinder`. Both profiles use inscribed
regular polygons with the same angular registration and a vertex on +X.
Diameters span the polygons' circumcircles; distance across flats is smaller,
especially with coarse segmentation. No radial or diametral fit allowance is
added, and no fastener standard is inferred.

The shoulder is at `stock_thickness - counterbore_depth`. The through cutter
extends from `-overrun` through `stock_thickness + overrun`; the larger recess
extends from the shoulder through that same top. Overrun is a Boolean extension,
not extra recess depth or process compensation. Rotating/translating the cutter
is explicit; selecting the correct stock datum and retaining enough surrounding
material remain the caller's responsibility.

For example, share explicit positions between a lid mounting-interface coupon
and its base, without inventing a fastener standard:

```python
from cadkit.geometry import box, counterbore_tool, plate_with_holes

positions = ((8, 15), (32, 15))
lid = box(40, 30, 3)
tool = counterbore_tool(3.4, 6.8, stock_thickness=3, counterbore_depth=1.2)
for x, y in positions:
    lid -= tool.translate((x, y, 0))
base = plate_with_holes(40, 30, 5, [(x, y, 3.4) for x, y in positions])
# Use separate parts; place the lid at Z=5 to meet the base's top face.
```

These are illustrative dimensions, not a functional enclosure or selected screw
connection. Source units are mm; handle other units once at the model boundary.
Bracket and matching lid/base regressions independently measure polygon sections,
hole centers, shoulder material and continuous passage. Shoulder sections are
sampled 0.001 mm above/below the intended plane; planar profile coordinates use
0.0002 mm tolerance. Representative cut parts repeat the feature checks after
default STL and actual GLB reload, not merely aggregate volume comparison.
These are test criteria for those specimens, not promised manufacturing tolerances.

Input validation rejects invalid relationships, floating-point collapse of
derived radii/axial extents and invalid, empty or nonfinite cutter results.
It is not an exhaustive detector of all kernel-resolution limits: independently
check each finished part, retained walls and actual exports. Physical hardware
fit, load capacity and manufacturing acceptance remain unverified.

For a conical recess instead of a flat counterbore shoulder:

```python
from cadkit.geometry import box, countersink_tool

coupon = box(24, 22, 8)
tool = countersink_tool(4.4, 8.4, stock_thickness=8, included_angle_deg=90)
coupon -= tool.translate((12, 11, 0))
```

`countersink_diameter` is the opening diameter **at the stock's top face**,
not the cutter's extended top. The required `included_angle_deg` is the full
ideal cone apex angle, not its half-angle, and must be strictly between 0 and
180 degrees. No angle or screw standard is inferred. Derived recess depth is
`(countersink_diameter - through_diameter) / (2 * tan(included_angle_deg / 2))`,
with degrees converted to radians for `tan`. Depth must be strictly less than
stock thickness, retaining a cylindrical through-passage below the conical
transition. Equal/larger depth is rejected rather than silently breaking through.

The same finite-positive-real, polygon registration, circumcircle diameter and
`segments >= 3` contracts apply. The stated angle describes the circumcone;
facet-normal sections differ, particularly at coarse resolution. The through
cutter extends from `-overrun` through `stock_thickness + overrun`, and the cone
continues its slope above the top face, increasing its upper radius by
`overrun * tan(included_angle_deg / 2)`. Changing overrun does not change the
opening diameter, included angle or removed material **inside** the stock.
Placement, retained side walls and mating hardware selection remain explicit.

Independent regressions measure passage and tapered polygon sections at several
heights, retained material, hole centers, angle variants and overrun invariance.
Straight bores, counterbore-like steps, wrong slopes and wrong-face recesses
must fail those checks. Actual cut-coupon STL and GLB reloads repeat the feature
checks; these sampled geometry checks do not establish hardware seating, fit,
load capacity or manufacturing acceptance.

### Annular face grooves

```python
from cadkit.geometry import annular_groove_tool, box

stock = box(32, 28, 8)
tool = annular_groove_tool(8, 14, stock_thickness=8, groove_depth=3)
part = stock - tool.translate((16, 14, 0))
```

This provisional helper cuts a flat-bottom ring into the **top face**, leaving
a central material island connected to surrounding stock through the retained
floor. It is not a radial groove around the outside of a shaft.
Both diameters are explicit circumcircle diameters of registered polygons,
centered at X=Y=0 with a vertex on +X. Nominal radial width is
`(outer_diameter - inner_diameter) / 2`; with `segments` facets, width along
corresponding facet normals is that value times `cos(pi / segments)`.
The helper does not add fit allowances or rotate/place the ring.

All dimensions must be finite positive reals, not booleans. Inner diameter must
be strictly less than outer diameter, groove depth strictly less than stock
thickness, and `segments` an integer at least three, as with `cylinder`.
Floor Z is `stock_thickness - groove_depth`. Only the top extends above stock
by `overrun`; changing it does not change the in-stock ring or its floor.
Invalid relationships, floating-point collapse and invalid native results raise
`ValueError`. Check the resulting part and exports for each actual use.

Independent checks measure both nested circular profiles, signed contour areas,
centroids/facet registration, floor transitions, retained island/floor/side stock,
tool extents and overrun invariance. Missing islands/floors, wrong diameters/depth,
misplacement/misregistration and a capped entrance fail the finished-part oracle.
Actual STL/GLB reloads repeat the feature checks. Connected material here is
not a strength rating.

This is not an O-ring gland specification or a qualified retaining interface.
Seal cross-section, squeeze/fill, surface finish, pressure, mating clearance,
tool radius/access, material/process compensation and physical/manufacturing
acceptance remain separate. Do not select seal dimensions from appearance.

### Rectangular grid layouts

```python
from cadkit.geometry import rectangular_grid_positions, plate_with_holes

positions = rectangular_grid_positions(2, 3, pitch_x=14, pitch_y=10)
panel = plate_with_holes(48, 40, 8, [(x + 24, y + 20, 3.4) for x, y in positions])
```

This provisional layout helper returns a tuple of XY tuples, not a solid or
an automatic feature pattern. The bounding rectangle of **feature centers**
is centered at (0, 0). Its spans are `(columns - 1) * pitch_x` and
`(rows - 1) * pitch_y`; these are not the finished pattern's outside dimensions.
Pitches measure center-to-center spacing, not retained gaps between hole edges.
The first point has the smallest X/Y; X increases within each row, then Y
increases for the next row. Columns run along X and rows along Y.

Counts must be integers at least one, not booleans. A single column lies at X=0,
a single row at Y=0, and a one-by-one layout returns only (0, 0). Both pitches
remain required finite positive real dimensions even on an unused axis, keeping
the contract explicit. Nonfinite/collapsed spans and coincident floating-point
positions are rejected. Translation/rotation and individual feature orientation
remain caller operations; reuse the same positions across mating parts.

Independent checks cover counts, unique positions, centered extents, row/column
ordering, both pitches and single-axis cases. Two-by-three and three-by-two
counterbore specimens are checked against separately specified center
coordinates and stepped profiles after actual STL/GLB reload. Missing/extra
holes, swapped axes/counts/pitches, shifts and staggered rows must fail.
No automatic non-overlap, retained ligament, edge distance, hardware sizing,
load, fit or manufacturing acceptance is supplied. Large counts still require
an appropriate geometry budget. This is not a staggered lattice, general
feature-dependency engine or automatic feature rotation operation.

### Bolt-circle layouts

```python
from cadkit.geometry import bolt_circle_positions, box, counterbore_tool

stock = box(40, 40, 8)
positions = bolt_circle_positions(24, 6, start_angle_deg=30)
tool = counterbore_tool(3.4, 6.4, stock_thickness=8, counterbore_depth=3)
for x, y in positions:
    stock -= tool.translate((x + 20, y + 20, 0))
```

This provisional layout helper returns a tuple of XY tuples, not a solid or
automatic Boolean operation. `diameter` is the bolt-circle diameter (BCD),
measured through feature centers, not a hole diameter, radius or outside edge.
It must be a finite positive real; `count` must be an integer at least two.
The layout spans one full circle with equal angular spacing of `360/count`
degrees and no repeated endpoint.

The first center lies on +X at zero start angle. Positive `start_angle_deg`
rotates the layout counterclockwise viewed from +Z. Any finite real angle,
including zero or negative angles, is allowed; whole turns are normalized.
Booleans are not dimensions, counts or angles. Radius underflow and positions
that coincide at floating-point precision are rejected.
Caller placement is explicit: add the same XY offset to every returned pair.
The helper does not rotate individual features or select their shape/size.
Reuse one position sequence for corresponding features in mating parts rather
than independently re-entering their coordinates.

Independent checks cover count, radius, centroid, equal chord spacing, ordering,
start angle and periodicity. Four- and six-hole counterbore specimens are
measured against separately specified center coordinates and actual stepped
sections after default STL/GLB reload. Missing/extra holes, wrong BCD/start
angle and uneven positions fail the finished-part oracle.

No collision, edge-distance, retained-ligament, fastener standard or load/fit
acceptance is inferred. Check each resulting feature and surrounding material;
large counts can merge holes, break through edges or exhaust geometry budgets.
This is not a partial-arc pattern, general feature dependency engine or
automatic radial orientation tool.

### Rounded-rectangle pockets

```python
from cadkit.geometry import box, rounded_rect_pocket_tool

stock = box(40, 32, 8)
tool = rounded_rect_pocket_tool(18, 10, corner_radius=2,
                                stock_thickness=8, pocket_depth=4)
part = stock - tool.translate((20, 16, 0))
```

This provisional helper supplies one XY-centered planar rounded rectangle
extruded as a top-face blind cutter. `width` and `depth` are the overall opening
extents along X and Y; `pocket_depth` measures down from the stock top, leaving a
floor at `stock_thickness - pocket_depth`. Corner centers are inset by
`corner_radius` from each opening edge. Radius is not a diameter or a uniform
scaling operation. Placement and any Z-axis rotation are explicit.

All dimensions are finite positive real numbers, not booleans. Radius must be
strictly less than half both opening dimensions, retaining four straight sides;
use `slot_tool` for a capsule through-slot. Pocket depth must be strictly less
than stock thickness. `segments` counts a full circle and must be an integer
multiple of four, at least four, preserving cardinal vertices and exact nominal
opening extents. Quarter-circle corners are faceted chords, not exact B-rep arcs.
Only the top overruns stock; overrun does not change the floor or in-stock profile.
Invalid relationships, floating-point collapse and invalid native results raise
`ValueError`. This is a bounded profile construction, not a general fillet solver.

Independent tests measure all four analytic quarter-circle profiles, straight
sides, opening envelope/centroid, floor transitions, retained corner/side material,
rotated placement and top-overrun invariance. Square, wrong-radius/depth/size,
through, shifted and misoriented pockets must fail. Actual STL/GLB reloads repeat
the feature checks. These geometric criteria are not manufacturing tolerances.

Component seating, insertion clearance, actual cutting-tool radius/access,
material/process compensation, load capacity and physical/manufacturing acceptance
remain separate. An explicit corner radius does not automatically qualify a
recess as machinable or compatible with a square-cornered component.

### Drill-point blind bores

```python
from cadkit.geometry import box, drill_point_bore_tool

stock = box(32, 24, 10)
tool = drill_point_bore_tool(8, stock_thickness=10, cylindrical_depth=4,
                            included_angle_deg=118)
part = stock - tool.translate((16, 12, 0))
```

This is a separate provisional helper, leaving `blind_bore_tool` and existing
designs unchanged. **Cylindrical depth excludes the point**: it measures from the
stock top to the circle where the straight sides meet the cone. The additional
point depth is `diameter / (2 * tan(included_angle_deg / 2))`, converting degrees
to radians. Total deepest depth is cylindrical depth plus point depth, and must
remain strictly less than stock thickness. The tip is at
`stock_thickness - cylindrical_depth - point_depth`; the transition is at
`stock_thickness - cylindrical_depth`. The example has a 4 mm straight-sided
depth, about 2.403 mm extra point depth and about 3.597 mm retained bottom material.

The full included angle must be strictly between 0 and 180 degrees. All dimensions
are finite positive reals, not booleans. The same `segments >= 3` validation,
registered polygon circumcircle diameters and explicit placement as `cylinder`
apply; the angle describes the ideal circumcone, not every facet-normal section.
Only the cylindrical top extends above stock by `overrun`. Changing overrun
does not change the cone, in-stock straight depth or retained bottom material.
Invalid relationships, breakthrough, arithmetic collapse and invalid native
results raise `ValueError`; finished parts and actual exports still need checks.

Independent tests measure several tapered and cylindrical sections, tip/transition
datums, retained material, facet registration and top-overrun invariance, rejecting
flat bottoms, through-holes and wrong dimensions/angles/positions. Actual STL/GLB
reloads repeat these checks. The ideal sharp cone is not a simulated drill:
no chisel edge, flute, drill standard, tool access, cutting performance, hardware
fit or manufacturing acceptance is supplied. Point angles in coupons are explicit
illustrations, not automatic tooling selections.

### Flat-bottom blind bores

```python
from cadkit.geometry import box, blind_bore_tool

stock = box(32, 24, 8)
tool = blind_bore_tool(8, stock_thickness=8, bore_depth=3)
part = stock - tool.translate((16, 12, 0))
```

This helper promotes the existing blind-socket cutter idiom without changing
that example. It supplies only a flat-bottom cylindrical subtraction tool,
not a drill-point shape, thread or automatically selected hardware fit.
The axis is X=Y=0; stock extends from Z=0 to `stock_thickness`.
The floor is at `stock_thickness - bore_depth`; required depth is strictly
less than stock thickness. Overrun extends only above the stock top and must
not remove the floor.

Diameter, stock thickness, bore depth and overrun are finite positive real
values, not booleans. Integer `segments >= 3` uses `cylinder` registration:
vertex on +X, diameter across polygon vertices, not flats. Faceting reduces
the clear bore between vertices. Placement and retained side/floor material
are caller-owned; no clearance or manufacturing compensation is inferred.

Independent regressions measure diameter/facets, floor datum, depth, opening
and retained material on either side of the floor. They test top-only overrun
invariance and equivalence to the existing blind-socket construction. Actual
STL/GLB reloads repeat the feature checks. Filled/incorrect bores, wrong depths,
through or wrong-face cuts, shifted/misregistered facets and closed tops must
fail. Physical hardware fit, retention, load capacity and manufacturing
acceptance remain unverified.

### Straight mounting slots

```python
from cadkit.geometry import box, slot_tool

coupon = box(60, 32, 6)
tool = slot_tool(18, 5, stock_thickness=6)
coupon -= tool.translate((15, 16, 0))
coupon -= tool.rotate((0, 0, 45)).translate((45, 16, 0))
```

`slot_tool` creates a constant-section through cutter, not a blind pocket or
curved slot. All dimensions are finite positive real values, not booleans.
Require `length > width`; use `cylinder` for the equal-dimension circular case.
The slot is centered at X=Y=0 with its long axis along X. Its nominal end-to-end
length is `length`, cap diameter/overall Y width is `width`, and cap centers are
at X=`+/- (length - width) / 2`. The straight center-to-center span is therefore
`length - width`, not `length`. Stock occupies Z=0 through `stock_thickness`;
the cutter spans `-overrun` through `stock_thickness + overrun`. Overrun changes
neither the planar profile nor removed material inside stock.

Rounded ends are faceted, inscribed regular half-polygons, with straight tangent
sides. Here `segments` counts the full circle and must be an integer multiple
of four, at least four. Unlike arbitrary cylinder segmentation, this preserves
cardinal vertices and exact nominal length/width; unsupported counts are rejected,
not silently rounded. Chords lie inside the ideal rounded ends, so coarse facets
can reduce clearance. No fastener envelope, fit allowance or process compensation
is inferred. Rotate before translating for an angled slot about its own center.
The caller must check end/side walls, spacing and the actual mating envelope.

Independent regressions measure actual polygon sections, length/width, cap
centers, orientation and continuous passage through the stock, including coarse
facets and overrun invariance. Deliberately circular, rectangular, disconnected,
wrong-length, blind, misoriented and shifted cuts fail those checks. Actual STL
and GLB reloads repeat the feature checks. These are geometric tests, not
physical fit, adjustment-travel, load or manufacturing acceptance.

### Hex nut pockets

```python
from cadkit.geometry import box, cylinder, hex_nut_pocket_tool

coupon = box(24, 22, 8)
pocket = hex_nut_pocket_tool(8.2, stock_thickness=8, pocket_depth=3.4)
coupon -= pocket.translate((12, 11, 0))
# Optional, separately specified screw passage; not supplied by the pocket helper.
coupon -= cylinder(2.3, 10).translate((12, 11, -1))
```

The helper cuts a **blind regular-hex recess**, not a nut, thread, automatic
screw hole or complete retention mechanism. `across_flats` is the distance
between opposite flats, not the corner-to-corner diameter. The circumradius is
`across_flats / sqrt(3)`; across-corners size is twice that radius. A flat's
outward normal points along +X and vertices start at 30 degrees, in 60-degree
steps. This matches the existing mechanical-idiom hexagon examples, rather than
the unrotated `cylinder` vertex registration. Rotate/translate explicitly.

All dimensions must be finite positive real values, not booleans. Require
`pocket_depth < stock_thickness`. Stock spans Z=0 through `stock_thickness`;
the cutter starts exactly at `stock_thickness - pocket_depth` and extends
through `stock_thickness + overrun`. Overrun never lowers the floor or deepens
the pocket. Without a separate through cut, the floor remains intact.
With a screw passage, independently check the remaining seating ledge,
passage alignment and surrounding walls.

The helper does not choose hardware, add clearance, model lead-ins or prevent
lift-out. A hex shape alone does not establish anti-rotation strength, press
fit, pull-through resistance or nut retention. Keep vendor/measured dimensions,
allowances and process compensation distinct in the brief.

Independent regressions measure actual flats/corners, polygon orientation,
centers, floor position/material and overrun invariance, both blind and combined
with a separately modeled screw passage. Round, across-corners-sized, through,
wrong-face/depth and misplaced/rotated recesses must fail those checks.
Actual STL/GLB reloads repeat the feature checks. Existing example designs are
not migrated or changed; physical hardware fit/retention, loads and manufacturing
acceptance remain unverified.

### Mounting bosses

```python
from cadkit.geometry import box, cylinder, mounting_boss

base = box(24, 22, 4)
boss = mounting_boss(10, 4.6, height=8, base_overlap=1)
part = base + boss.translate((12, 11, 4))
# Optional separate drilling through the base; otherwise the base closes the bore.
part -= cylinder(2.3, 14).translate((12, 11, -1))
```

Unlike the subtraction tools, this helper returns **material to union** with a
base. Its local attachment plane is Z=0. `height` is the visible height above
that plane, not total height including the root. The solid extends down to
`-base_overlap` and up to `height`; `base_overlap` is required and strictly
positive, not a default coplanar contact. Translate the attachment plane onto
the base's intended top surface and check that the root stays inside the actual
base. The helper does not know the base's thickness, extent or attachment site.

Outside and bore diameters are finite positive real values with
`bore_diameter < outer_diameter`; height and overlap are also finite and positive,
not booleans. Both profiles use `cylinder` registration (vertex on +X), integer
`segments >= 3` and circumcircle diameters. The nominal radial difference is
`(outer_diameter - bore_diameter) / 2`; facet-normal wall thickness is smaller
by `cos(pi / segments)`. Faceting also reduces the clear bore between vertices.
No hardware standard, clearance or process compensation is inferred.

The annular bore passes through the **standalone boss**, including its root.
Union with a solid base fills the bore below the base's top plane: this helper
does not drill or hollow its support. Model any required through-base passage
separately, and independently check the final floor or passage. Do not model
a separate overlapping Part and call it a fused joint; Boolean-union material
that is intended to be one physical component.

Independent regressions measure both polygon profiles, bore/wall material,
height/root datum and positive pre-union intersection with a base. They check
the connected fused result, material across the root plane, blind/drilled base
variants and invariance of the visible geometry as overlap changes inside the
base. Actual STL/GLB reloads repeat those feature checks. Solid/incorrect bores,
lost/misplaced roots and shifted/misregistered profiles fail the checks.
Ribs, root fillets, threads, joint strength, pull-out/load capacity and physical
hardware fit are not supplied or certified by this helper.

### Rectangular enclosure lips

```python
from cadkit.geometry import box, enclosure_lip

lid = box(36, 28, 2)
lip = enclosure_lip(31.4, 23.4, wall_thickness=2, height=2.8, base_overlap=.2)
lid += lip.translate((2.3, 2.3, 2))
```

This helper promotes the rectangular lip construction in the existing enclosure
example without changing that design. It returns **positive rim material for
Boolean union**, with sharp rectangular corners and a through opening in the
standalone solid. All dimensions are explicit finite positive real values,
not booleans; twice the wall thickness must be strictly less than both outside
dimensions. The inner rectangle is inset by `wall_thickness` on all four sides:
uniform scaling would produce different wall thicknesses on unequal dimensions.

The local lower XY corner is (0, 0), not a centered axis. Visible `height`
starts at the attachment plane Z=0; required `base_overlap` extends the root
below it. Place this plane on the support's top and verify the root is inside
the actual support. Union with a solid lid fills the opening below the lid top.
Model any support opening separately; this helper does not hollow its base.

Independent regressions check both rectangular contours, all four walls,
opening, height/root datum, positive pre-union overlap and connected root-plane
material. Changing overlap inside a base preserves the visible fused part.
Actual STL/GLB reloads repeat the section/floor checks. Filled openings,
scaled/nonuniform walls, shifted openings and lost/misplaced roots must fail.
Final exterior geometry cannot reveal the buried source overlap depth.

Placement and mating-shell clearance are separate; no automatic fit allowance,
rounded corners, draft, closure, gasket groove, seal or manufacturing compensation
is supplied. Mating fit, retention, removal force, strength and sealing remain
physical/process acceptance questions, not conclusions from a valid mesh.

### Open-top rectangular enclosure shells

```python
from cadkit.geometry import enclosure_shell

body = enclosure_shell(36, 28, height=12, wall_thickness=2, floor_thickness=2)
```

This helper promotes the existing rectangular enclosure body without changing
that example. It returns one open-top solid with sharp rectangular corners,
not a general mesh/B-rep shell-offset solver. The lower corner is (0, 0, 0).
Unlike `enclosure_lip`, `height` is the **total outside height**, including the
floor; cavity height inside the part is `height - floor_thickness`.

All dimensions and the top cutter's `overrun` are explicit finite positive
real values, not booleans. Floor thickness must be strictly less than total
height; twice the wall thickness must be strictly less than both outside
dimensions. All four cavity edges are inward offsets by `wall_thickness`,
not uniform scaling. The void starts at Z=`floor_thickness` and overruns only
the top; increasing a valid overrun does not change the finished geometry.

Independent regressions measure both rectangular contours, all four walls,
total height, cavity opening and retained floor on both sides of its transition.
They check overrun invariance, equivalence to the existing example and actual
STL/GLB reloads. Filled, scaled/nonuniform or shifted cavities, a missing/wrong
floor, a closed top and missing walls must fail the independent checks.

Lids/lips, mating clearance, rounded corners, draft, openings, bosses, closure
and gaskets are separate operations. This helper does not select a manufacturing
process or compensate for it. Fit, strength, removal/retention and sealing remain
physical/process acceptance questions.

### Triangular gusset ribs

```python
from cadkit.geometry import box, gusset_rib

base = box(26, 20, 4).translate((-4, -10, 0))
wall = box(4, 20, 12).translate((-4, -10, 4))
rib = gusset_rib(18, 10, 2, base_overlap=1, wall_overlap=1)
corner = base + wall + rib.translate((0, 0, 4))
```

This bounded thin-wall feature extends the existing boss/rib construction
pattern with a straight triangular taper; existing examples are not migrated.
The helper returns positive material, not a cutter or a separate overlapping
assembly Part. `length` is the visible base leg from X=0 to +length; `height`
is the visible wall leg from Z=0 to +height. Thickness is centered across Y.
The sloped face joins (length, 0) and (0, height) in XZ.

Required, strictly positive `base_overlap` extends the root below Z=0;
`wall_overlap` extends it behind X=0. These are independent source dimensions,
not additions to the visible legs. All five inputs are finite positive real
values, not booleans. Place the two datums on the actual supporting base and
wall, check their extents/thicknesses and Boolean-union the material intended
as one physical component. No support geometry or automatic placement is inferred.

Independent regressions measure taper sections, thickness, roots, material/void
and positive pre-union intersection with each support. They test connected
fused sections and continuity across both planes; changing overlap inside the
supports preserves visible geometry. Actual STL/GLB reloads repeat these checks.
Flat/wrong tapers, wrong thickness, shifted ribs and incorrect roots must fail.
The final exterior does not reveal buried source overlap depths.

This is a sharp straight-sided geometric gusset, not a general B-rep rib solver.
Root fillets, draft, stress concentration, material/process allowances and
strength/load acceptance are not supplied or certified.

### Threaded bores and fit trials

```python
from cadkit.geometry import cylinder, internal_thread_tool

# Illustrative assumed 3/8-16 pitch; 0.50 mm RADIAL clearance, not a fit guarantee.
cutter = internal_thread_tool(9.525, 25.4 / 16, 6, radial_clearance=0.50)
ring = cylinder(7, 6) - cutter
```

The cutter uses an internal major of `major_diameter + 2 * radial_clearance`
and minor of `major_diameter - 1.08253 * pitch + 2 * radial_clearance`.
Clearance is relative to that nominal profile, not automatically to a measured
bolt crest. It is not a class-fit implementation, calibrated gauge, external
bolt generator, multi-start or left-hand thread. Add required lead-in chamfers
and independently check the remaining wall, through-bore, thread engagement,
pitch repetition and default STL reload. Keep `Mesh64`/float64 through custom
mesh Booleans too; ASCII export cannot restore precision already discarded.
Do not judge a helix only at angular sample vertices: coarse chords on a
large-diameter/fine-pitch profile can fall inside the bore radius and interrupt
the cutting groove. Check intermediate angles and compare a finer reference
as well as through-bore, pitch and handedness. The helper increases resolution
instead of silently accepting that interrupted geometry.

Do not infer pitch or thread class from one caliper diameter. A reading in the
grooves is not a pitch/effective-diameter measurement. Keep nominal standard,
measured crest/minor, assumed pitch and trial clearance distinct in the brief.
Resolve consequential uncertainty or explicitly retain the user's chosen
assumption. For FDM trials, use the actual mating part, retain material/print
settings and label each clearance unambiguously. Printed coupons/gauges are
fit aids, not calibrated metrology; a visually plausible thread is not fit proof.
When increasing clearance, report both the diameter change and remaining
engagement with the measured mate. More clearance reduces binding but also
reduces engagement; material stiffness alone does not determine an optimum.
If pitch/profile is wrong, enlarging the hole does not establish a correct fit.

Keep comparison variants separate from accepted output. A variant using
`incremental qualify/revise` needs a complete project, including its own
`requirements.txt`, local runtime and source-bound checks, not just four wrapper
files pointing outside it. Scaffold/adapt a new project or use the existing
project's supported revision path; preserve approval and lineage.

Keep `build(brief_path=DEFAULT_BRIEF) -> Assembly` in `model.py`.
Keep editable dimensions, units, statuses and sources in `design_brief.json`;
derive relationships. Metadata belongs in `parameters`/`assumptions`, not just
chat. The starter's riser is only a smoke test unless it is the requested design.

New starters track revisions in that same brief. Preserve the template's
`revision=make_snapshot(brief)` binding when adapting `build()`. The default
correction path is `cadkit.incremental revise`, below; it uses
`cadkit.revision.advance_revision` to retain lineage, superseded facts and
approval provenance. Do not manually advance before running it. Tracked re-exports reject
same-ID brief/geometry changes. See [revision state](revision-state.md) for
the schema, migration, snapshot/restore and validated-handoff commands.

`a.export(output)` returns the resolved output Path: `parts` and `assembled`
ASCII STLs in mm, shared-instance `assembly.glb` in metres, offline `viewer.html`,
`manifest.json`. Z-up is preserved. These are meshes, not STEP/B-rep.
STL has no units; import as mm. Re-export removes obsolete manifest-owned
local/placed STLs, not unrelated files; keep unrelated STLs outside those folders.
Use separate output folders to preserve revision history.
GLB precision is checked before any export files are created by simulating
metre/float32 positions, then the actual staged GLB is independently reloaded
and checked before publication. Keep local part geometry near its origin and
use `Placement` for offsets; do not silently change geometry or formats when
precision fails. See [the GLB gates](validation-and-delivery.md#glb-precision-gates).
These gates do not replace project checks or normal STL/browser validation.

The lightweight viewer remains the default. For an explicitly requested embedded
component plus matching HTML, see [viewer backends](viewer-backends.md).
`a.viewer_scene()` returns the shared scene. `a.export(output,
viewer_backend="embedded", viewer_assets=trusted_prebuilt_assets_folder)` uses
optional prebuilt assets; it never downloads or silently falls back.

For explicitly requested print orientation and 3MF, use the separate
[manufacturing delivery](manufacturing-export.md) contract:
`python -m cadkit.manufacturing --plan .\print-plan.json --output .\delivery-01`.
It requires current recorded design approval and source-bound qualification,
plus explicit part-local print poses for every physical instance. It preserves
assembly placements and existing STL/GLB/evidence, validates the serialized 3MF
and never infers fabrication readiness, nests parts or calls a slicer.

Tracked exports also create hashed `review.html`/`review-state.json`.
`export(..., previous_output=ancestor_folder)` compares a verified ancestor;
otherwise an existing output supplies the prior revision. The preview wrapper
accepts that same keyword and selects the review panel for tracked source.
See [timing and review](timing-and-review.md) for shared framing, UI-state
retention, staged updates and the difference between readiness and visible review.

For the first requested-geometry preview, preserve the starter's wrapper:

```python
from cadkit.preview import export_preview
assembly, result = export_preview(lambda: build(args.brief), args.output, brief_path=args.brief)
```

The `brief_path` preflight checks known blocking decisions before touching
readiness or calling the builder. Keep `require_modeling_ready(brief)` in
`load_brief()` before creating solids. Without `brief_path`, the wrapper can
only inspect the assembly snapshot after construction; direct tracked export
also rejects blocking snapshots before publication. These are workflow
guards, not a filesystem sandbox or a detector of unrecorded ambiguity.
For admitted builds, it invalidates readiness **before** building and emits a fresh, hashed
`preview-ready.json` only after viewer/manifest publication. It is explicitly
unvalidated. A supervising host can open the viewer immediately; ordinary local
use needs no host. Do not expose an unrelated starter as the requested design.
The same wrapper accepts the optional `viewer_backend` and `viewer_assets`
keyword arguments; preserve it rather than bypassing preview readiness.

## Shape decisions and brief updates

Establish the immediate result and dependency sequence using optional sourced
`deliverable` before detailed modeling. An explicitly awaiting deliverable
blocks modeling; selected/delegated contracts require target, outputs and
sequence. The review page shows the active contract, not a pending replacement.
See [collaboration and drawing tools](drawing-production.md) for its exact
shape, lightweight A/B proposals and portable sheet regeneration.

When geometry intent is unselected, show two cheap A/B sections, ask one visible
question and END THE TURN. Do not build/export/qualify a provisional model.
This overrides preview-first advice. A resolved dimension or incidental
presentation choice needs no detour. Explicit user delegation may proceed,
but is not whole-model or fabrication approval.

The brief optionally contains `decisions`, keyed by stable IDs:

```json
{"decisions":{"profile":{"status":"awaiting_choice","blocks_modeling":true,"selected_option":null,"source":"User has not selected a profile"}}}
```

Status is `awaiting_choice`, `selected` or `delegated`. Resolved/delegated
records require a nonempty selected option and source; awaiting records require
null selection. Only awaiting records with `blocks_modeling: true` block.
Absent/empty decisions retain older-project behavior; free-text
`revision.open_decisions` remain notes, not automatically blocking.

Before the first published model, record the user's selection in the initial
brief, adapt model/checks, then `qualify` once. For an existing accepted project,
keep its source/brief/exports intact while exploring; use a separate draft
under `exploration`. After selection, write `choice.json`, for example:

```json
{"decisions":{"profile":{"status":"selected","blocks_modeling":true,"selected_option":"circular","source":"User explicitly selected the circular section"}},"open_decisions":[]}
```

Then use `python -m cadkit.incremental revise --tier topology --revision shape-02
--delta "Selected circular profile" --brief-updates .\choice.json --browser "C:\path\to\msedge.exe"`
as one command. Adapt related model/check source first, but not the accepted brief.
Decisions merge by ID without deleting unrelated decisions; an existing blocking
flag cannot be cleared to bypass selection. `--brief-updates` accepts only
`decisions`, `retire_decisions`, `deliverable`, `intent`, `assumptions` and `open_decisions`; identity, dimensions,
stage, approval and arbitrary project fields are forbidden. Decision changes/retirement, deliverable and intent
require topology/final tier; scalar updates may also synchronize descriptive
assumptions/open notes. Do not duplicate derived radii/positions as fixed
descriptions: derive display text from current parameters in the builder.
If required changes cannot be represented, report the limitation, not a manual
`advance_revision`/`qualify` workaround.

Updating a decision archives its old sourced record in optional generated
`revision.superseded_decisions`; unchanged decisions are not duplicated.
When a differently named choice replaces an earlier one, retire the earlier ID
explicitly in the same topology/final patch:

```json
{"decisions":{"closure":{"status":"selected","blocks_modeling":true,"selected_option":"Circular screw-on lid","source":"User explicitly replaces the lift-off lid"}},"retire_decisions":{"case_style":{"replaced_by":"closure","source":"Screw closure replaces the earlier lift-off choice"}}}
```

Only existing decisions may retire, with a different current replacement and
nonempty source. Do not update and retire the same ID, retire its replacement
in the same patch or use an unresolved replacement for a blocking decision.
Unrelated decisions remain current. Preserve `decisions` or `decisions.ID` to
reject changes/removal. Later replacement chains retain their history.
Audit affected IDs: the runtime does not infer textual contradictions.

## Checks, not new infrastructure

From the project root, `python -m cadkit.incremental qualify`, then
`python -m cadkit.incremental revise --revision ID --delta "Correction" --updates .\correction.json`
advance/check a scoped correction without reinstalling or packaging.
`python -m cadkit.incremental verify` rejects stale source, exports or reports.
`verify --include-packet` additionally returns the exact checked `review_packet_json`
and `review_page` for the host to stage in the same panel using
`cadReview.loadHandoff(result)`, not local fetching, reload or automatic apply.
The older parsed `review_packet_data` field is retained for existing clients.

For requested drawings, run `python -m cadkit.drawing` from a qualified project.
Its copied runtime and `drawing-settings.json` produce physical-size SVG/HTML,
plans/sections/axonometric outlines and a CSV material schedule without a
session-local generator. `--output` chooses a new destination; `--verify`
checks existing sheets; `--browser` optionally adds PDF through approved
installed Chromium/Edge and Playwright. Unsupported fit at a saved scale
fails rather than shrinking. These are concept views, not fabrication drawings.
For code/topology work,
edit model/check source but retain the old brief/exports, then use
`revise --tier topology --revision ID --delta "Change" --browser "C:\path\to\msedge.exe"`.
Pass sourced facts with `--updates`; full tiers accept a complete replacement
map via `--dependencies`. Recorded failures have an explicit `--recover`
full-tier path with fresh lineage, not silent rollback.
Changed direct exports or rerun validation retire qualification and archive
exact prior records; byte-identical publication retains it.
This is a conservative full rebuild with scope guards, not partial kernel
caching. See [incremental handoff](regions-and-incremental.md) for full tiers,
failure state, qualified-environment limits and staging the existing panel.

Adapt only `checks.check(context)` for design-specific requirements; return a
small JSON-compatible dictionary of measurements. Context exposes:

```python
context.assembly                  # actual Assembly
context.local                    # part-id -> local Trimesh, mm
context.placed                   # instance-id -> placed Trimesh, mm
context.solids                   # instance-id -> placed Manifold
context.require(condition, "failure reason")
context.expect_bounds("instance", [[xmin,ymin,zmin], [xmax,ymax,zmax]])
context.expect_gap("first", "second", expected_mm)  # real native distance
context.expect_alignment("base", "top", axis="x")  # world-X bounds centers
context.expect_alignment("base", "top", axis="z",
                         first_at="max", second_at="min", offset=10)
context.expect_gap_range("base", "top", 9.9, 10.1)
context.expect_concentric("plate", "pin",
                          first_origin=(3, 5, 0), first_direction=(0, 0, 1),
                          second_origin=(0, 0, 0), second_direction=(0, 0, 1))
```

These three assertions return measured dictionaries and record successful
checks in `validation.json` under `relationships`; failures raise with the
measured mismatch. No solver, automatic feature detection or general
declarative schema is introduced:

- `expect_alignment(first, second, *, axis, first_at="center", second_at="center",
  offset=0, tolerance=.0002)` compares **world-axis mesh bounds** datums.
  Axis is `x`, `y` or `z`; datums are `min`, `center`, `max`. Measured offset
  is second minus first in mm. It does not identify a face or a bore axis.
- `expect_concentric(first, second, *, first_origin, first_direction,
  second_origin, second_direction, tolerance=.0002,
  angular_tolerance_degrees=.01)` checks **explicit datum axes** in each
  instance's local mm coordinates, transformed by its actual placement.
  Origins/directions are finite length-three vectors; directions must be
  nonzero and are normalized. Opposite directions represent the same axis.
  Both the acute direction angle and maximum transverse displacement of the
  two datum origins must pass. This does not inspect cylindrical surfaces or
  prove a hole exists: retain independent bore/material probes.
- `expect_gap_range(first, second, minimum, maximum, *, tolerance=.0002)`
  queries actual placed Manifold solids with a search cap above the upper
  tolerance bound. Bounds are finite nonnegative mm with maximum >= minimum.
  Invalid Boolean results and intersection volume above 1e-8 mm^3 fail even
  when minimum is zero; bounded signed roundoff is measured by magnitude.
  Touching is accepted only when minimum is zero. Positive minimum requires
  a positive measured gap, even if tolerance could otherwise admit contact.

All tolerances are finite/nonnegative; the angular tolerance must be below
90 degrees. Datums/thresholds must come from independent requirements, not
be adjusted to match a failing model. These measurements cover the checked
static pose and stated datums, not wall thickness, arbitrary curved-feature
integrity, motion or physical fit.

`validate.py` handles STL solid comparisons, manifest/GLB checks, static
interferences and real offline raster/controls checks. It saves full
`output\validation.json` and prints a concise summary; open full diagnostics
only on failure. Browser checks preflight the executable and Playwright before
qualification retirement or revision advancement; missing prerequisites leave
the current handoff intact. Browser evidence is published only after all checks
pass. No browser means **geometry_passed_browser_not_run**.
`test_model.py` is an optional thin regression wrapper; do not duplicate
the validator in project code. For intentional overlaps or delivery nuances,
consult [validation and delivery](validation-and-delivery.md).

New incremental qualification/revision handoffs and `verify` also return
`change_summary`, `validation_report` and `validation_report_sha256`.
The summary is stored inside the qualification-hash-bound validation report:
`declared` contains requested delta, preservation intent and sourced before/
after dimension facts; `verified` contains actual successful relationship
measurements, validation status and scalar scope evidence when that tier ran.
`baseline_revision` identifies the checked comparison baseline;
`previous_brief_revision` identifies the brief before advancement (these may
differ for recovery/explicit ancestor baselines). Scalar evidence names stable
IDs, unchanged local part STL/metadata and unchanged instance transforms.
It does **not** establish details within changed parts. For full tiers that
did not perform scalar preservation, `scalar_scope` is null, not an implied
preservation pass. Older qualified reports without summaries return null;
verification does not invent or retrofit evidence. No review-packet or
`cadReview` protocol changes, automatic highlighting or Apply are added.

Do not read `cadkit` implementation, renderer, bundled example, or deep
references routinely. Consult them only for a missing API fact or actual
failure. Read only the relevant functions of a large supplied reference; do
not load an entire unrelated assembly. Preserve all requirements and caveats.
