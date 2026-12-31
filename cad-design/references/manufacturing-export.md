# Explicit print orientation and 3MF delivery

`cadkit.manufacturing` creates an opt-in companion delivery without modifying the
design, assembly placements, STL/GLB exports, review, validation or qualification.
It packages checked local meshes in millimetres, one object per referenced
physical part and one build item per physical instance. Repeated parts share
geometry; finish regions are not additional parts. Part and instance IDs are
retained as 3MF `partnumber` attributes and in embedded provenance.

This is **mesh delivery, not fabrication approval**. The default does not choose an
orientation, lift a part onto a bed, pack/nest items, check bed clearance or
intersections, generate supports, set materials/process parameters or invoke a
slicer. It does not alter, repair, simplify or omit geometry. Finish metadata
is retained as source provenance, not translated into printable material
assignments. Existing designs and installed runtimes are not changed.

## Required source and decisions

Run from a self-contained CAD project with the new runtime and an existing
`cadkit.incremental` qualification. The current brief must record actual sourced
user approval for the **current** revision and stage. Ancestor approval does not
approve a new revision. Never invent approval to pass this gate. Recorded
approval is a consistency check, not authentication or a permission grant.

The command requires the exact qualified project runtime, Python/packages,
source files, brief identity and complete hashed export set. It uses existing
checked local STLs rather than rebuilding the model or advancing its revision.
Stale/missing/changed source, qualification or exports fail explicitly. Updating
an older runtime requires an explicit migration and renewed qualification
through the revision workflow; an old receipt cannot qualify the new runtime.

A geometry-only qualification remains `geometry_passed_browser_not_run` in
delivery provenance; packaging never upgrades it to a browser pass. Browser
execution and fabrication suitability are not established by this command.

Save an explicitly sourced plan as `print-plan.json`. Required top-level fields:
`schema_version` (integer 1), `revision` (copy the entire current manifest
`revision` object), `source_manifest_sha256` (SHA256 of the actual manifest bytes),
`units` (`mm`) and `instances`.

For example, the following illustrates a two-instance design, **not** the
six-instance scaffold. Replace its identity, hash and decision sources with
actual evidence:

```json
{
  "schema_version": 1,
  "revision": {
    "schema_version": 1,
    "id": "accepted-01",
    "parent_id": null,
    "brief_sha256": "<copy the current manifest revision hash>"
  },
  "source_manifest_sha256": "<SHA256 of output/manifest.json>",
  "units": "mm",
  "instances": [
    {
      "id": "first",
      "translation_mm": [5, 6, 12.7],
      "rotation_deg": [90, 0, 0],
      "source": "Illustrative quarter turn; replace with the actual sourced decision"
    },
    {
      "id": "second",
      "translation_mm": [50, 0, 0],
      "rotation_deg": [0, 0, 0],
      "source": "Illustrative identity orientation; replace with the actual sourced decision"
    }
  ]
}
```

Every physical instance must appear exactly once, including copies of the same
part. There are no implicit identity poses, missing-instance defaults, extra
copies, context exclusions or inferred quantities in this first contract.
Unknown fields/IDs, duplicates, nonfinite/bool coordinates and missing decision
sources fail.

`rotation_deg` follows `Placement`: local Euler X, then Y, then Z rotations in
degrees, followed by `translation_mm`. This is a **part-local-to-print-space**
transform, not an extra transform applied to the assembled pose. Assembly
placement is preserved separately in delivery metadata. Explicit `[0,0,0]`
rotation is allowed; leaving rotation out is not. Translation is literal:
negative Z or overlapping print poses are not automatically corrected or
judged printable. Coordinates are normalized to millimetres exactly once;
source inch inputs are not rescaled again. Scale/shear/reflection are not plan
options.

## Generate and verify

Use the existing project environment; these commands do not install anything,
run a host/model, open a browser or access a network:

```powershell
python -m cadkit.manufacturing --plan .\print-plan.json --output .\delivery-01
python -m cadkit.manufacturing --plan .\print-plan.json --verify .\delivery-01
```

`--project` defaults to the current directory; `--geometry` defaults to its
`output` folder. Python callers can use
`cadkit.manufacturing.generate(project, plan_path, output, geometry=None)` and
`verify(project, plan_path, output, geometry=None)` with `geometry` as a keyword.
Generate returns the output `Path`; verify returns the checked status, revision,
counts, source validation status and limitations.

Choose a **new destination outside the source export folder**. Existing
destinations are refused; keep separate folders for alternate plans. The result
contains `print.3mf` and `delivery-state.json`. The ZIP contains OPC content types
and relationships, `3D/3dmodel.model` and `Metadata/delivery.json`.

Embedded metadata binds the plan's exact bytes, qualified source/environment,
source revision/approval, original manifest/validation/qualification hashes,
part metadata, physical instance IDs, assembly placements and print transforms.
The receipt additionally hashes the actual 3MF. No stale evidence is reused as
evidence for a different source or delivery.

Before publication, the checker reopens the serialized ZIP/XML, checks its
exact member set, relationships, content types, units, object/build references,
physical counts and transforms, then compares triangles, winding and solid
geometry with the source meshes. It also checks that applying/inverting the
print transform preserves local geometry within the existing 0.0002 mm
triangle and solid-difference gates. This rejects precision-destroying poses.
Each packaged physical part must be one connected positive-volume solid;
disconnected contents cannot masquerade as one manufactured piece.

Verification repeats package-content checks, source/evidence binding and
receipt/file-set checks; rehashing a tampered package alone is insufficient.
Missing, changed or extra delivered files fail. Generation stages and checks the
complete package before publishing to a newly created destination; staging
failure preserves accepted exports. Like other toolkit companions, multi-file
publication is not transactional: an interrupted move may leave a partial new
delivery, which must not be treated as verified.

These are bounded serialized mesh/identity checks, not 3MF conformance
certification, slicer acceptance, physical part fit, process safety or printing
readiness. Do not relabel a checked package as a fabrication-ready design.

## Optional adjustable color regions

**Keep the current coloring workflow by default.** Before changing it, ask:
"Keep the current colors and regions, or leave simple color regions adjustable
in Bambu Studio using movable/rotatable modifiers and editable filament slots?"
Wait for the answer; an unanswered offer is not opt-in. Explain that detailed
features such as puffer-fish bumps are not automatically converted into many
modifiers. Keep their existing coloring unless the user explicitly requests
another supported approach.

There are two different entry points, sharing the same modifier implementation:

- `cadkit.manufacturing` remains the qualified physical-mesh exporter above by
  default. An explicit `bambu_project` option also emits an unsliced Bambu-format
  project with generic filament placeholders and new regions, **without a
  pre-existing Bambu project**. It does not infer assignments from visual finishes.
  Its source/approval/qualification gates are unchanged.
- `scripts/bambu_regions.py` is a separate, standard-library-only helper that
  **creates new box color modifiers and edits existing modifier instances in
  supported Bambu projects**. No existing modifier or cube mesh is required.
  It is not a general 3MF importer or a physical mesh/CAD editor. It makes a new copy;
  no plan means an exact byte-for-byte copy, with all incoming modifiers retained.

For new simple schemes, offer creation of a few explicitly specified box regions.
The helper adds their volume mesh, component transforms and filament metadata
without splitting or recoloring physical mesh triangles. The base part keeps its
existing filament; intersecting modifiers define the additional colors.
For `scripts/bambu_regions.py`, input must already be a supported Bambu project
with physical component parts and the desired filament slots. For a new tracked
CAD design, use the manufacturing companion option below instead; no existing
Bambu project is needed. Neither path invents compatible printer/material
profiles or converts arbitrary unqualified mesh exports.
Do not infer color boundaries or generate one volume per detailed feature.
Open the result **as a
project**, not as isolated meshes, to retain editable modifiers/settings.

The Colombia example uses one yellow terrain mesh, two red/blue Generic-Cube
modifier instances sharing a cube resource, and a separate normal black backing
part. The cubes intersect the terrain to define regions without splitting it;
they are not independent printable parts. Duplicate resource/part IDs are valid:
select a modifier by parent `object_id` plus its zero-based `component_index`
in the parent's component list, not by shared cube ID alone.

An opt-in plan binds the exact original archive SHA256 and a sourced user
decision. For an existing parent `3` whose second component is a modifier:

```json
{
  "schema_version": 1,
  "source_sha256": "<SHA256 of the original project bytes>",
  "adjustable_color_regions": true,
  "source": "<actual user decision; never invent consent>",
  "edits": [
    {
      "object_id": "3",
      "component_index": 1,
      "filament": 3,
      "translation_mm": [0, 5, 0],
      "rotation_deg": [0, 0, 15]
    }
  ]
}
```

To create regions rather than edit existing ones, use `regions` instead of (or
alongside) `edits`. For example, two new regions on parent object `3`:

```json
{
  "schema_version": 1,
  "source_sha256": "<SHA256 of the original project bytes>",
  "adjustable_color_regions": true,
  "source": "<actual user decision>",
  "regions": [
    {
      "object_id": "3",
      "name": "Red band",
      "size_mm": [100, 20, 30],
      "translation_mm": [0, -20, 10],
      "rotation_deg": [0, 0, 0],
      "filament": 1
    },
    {
      "object_id": "3",
      "name": "Blue band",
      "size_mm": [100, 20, 30],
      "translation_mm": [0, 0, 10],
      "rotation_deg": [0, 0, 0],
      "filament": 3
    }
  ]
}
```

These are illustrative sizes/poses, not inferred Colombia dimensions.
For **creation**, all region fields are required: positive `size_mm` gives box
dimensions along its local axes; `translation_mm` places its center in the
parent's local coordinates, and `rotation_deg` rotates about that center, Euler
X then Y then Z. Names must be unique per parent, including existing part names.
Existing project slots are required; no new filament/profile is added. Each new
region becomes a selectable `modifier_part` with its own production UUID and
editable transform/assignment. Regions in one operation share a new unit-cube
mesh resource, not physical terrain geometry. New model members and their
relationships/content types are registered; repeated creation uses fresh IDs
and member names. Original component/part ordering is retained, with new regions
appended. This requires a component assembly with at least one normal physical
part and aligned part settings. It does not infer whether boxes intersect the
part or resolve overlapping region precedence; inspect and re-slice in Bambu.

For **existing-modifier edits**, `filament` is a one-based **existing project slot**, not an RGB color or a new
material/profile. Omit it to retain the assignment. Motion fields are optional
as a pair; omit both to retain placement. They specify a **delta in parent-local
coordinates**, Euler X then Y then Z, rotation about the parent's origin followed
by translation. They are not an absolute replacement pose or a rotation about
the cube center. Existing component scale remains intact; no new scale/shear
options are accepted. The same delta left-multiplies the stored source matrix,
retaining its relationship to the component transform rather than equating the
two different matrices. Filament-only edits leave both matrices unchanged.
The parent build placement, terrain/backing and untargeted modifiers stay intact.
To translate an entire assembly including regions and backing, use Bambu Studio's
object transform; this helper does not edit build placements.

```powershell
python .\scripts\bambu_regions.py --input .\original.3mf --output .\preserved.3mf
python .\scripts\bambu_regions.py --input .\original.3mf --output .\adjusted.3mf --plan .\regions.json
```

Run from the toolkit's `cad-design` folder in an approved existing Python 3.11+
environment. Python API: `edit_project(source, output, plan=None)`. This does not
install packages, launch CAD/Bambu, access a network, mutate the source, rebuild
geometry, or qualify any project. Plans with unknown fields, stale hashes,
missing opt-in/source, duplicate selectors/names, nonpositive region sizes,
nonfinite/bool transforms, invalid
slots, normal-part targets or mismatched component/part ordering fail explicitly
before publication. Only millimetre Bambu production-component projects with
internal `3D/Objects` references and aligned settings are supported; metadata
members are limited to 16 MiB each. Other structures require manual Bambu editing.

Edited archives retain existing member order/comment and all unrelated member bytes,
including meshes, filament/process settings, UUIDs and existing modifiers.
The changed XML members are reserialized, not byte-preserved; their whitespace
and namespace formatting can change. The helper reopens the staged package,
checks CRC/inventory and hashes every member against its intended bytes before
copying to a new destination; newly created model members are appended.
This is a bounded package check, **not evidence
that a new output has loaded or sliced correctly in Bambu Studio**.
Existing thumbnails and G-code are preserved but **stale after an edit**:
reopen as a project, inspect region placement/assignments and re-slice before
printing. An interrupted final copy can leave a partial destination; do not use
it as a verified result. These outputs are local-only: back up the original
projects and edited copies outside the computer before wiping it.

### New designs: include a Bambu project companion

Add this optional field to the sourced manufacturing plan above:

```json
{
  "bambu_project": {
    "adjustable_color_regions": true,
    "source": "<actual user choice to include a generic-filament Bambu companion>",
    "filament_colours": ["#FCE300", "#D6001C", "#001489"],
    "instances": [
      {"id": "first", "filament": 1},
      {"id": "second", "filament": 2}
    ],
    "regions": [
      {
        "instance_id": "first",
        "name": "Blue band",
        "size_mm": [10, 5, 4],
        "translation_mm": [5, 6, 7],
        "rotation_deg": [0, 0, 90],
        "filament": 3
      }
    ]
  }
}
```

This is an addition, not a replacement for the required plan identity, manifest
hash and explicit print poses. Replace the example IDs and dimensions with
actual design decisions. Every physical instance needs exactly one filament
assignment. `filament_colours` supplies a nonempty list of `#RRGGBB` slots;
assignments are one-based indices. `regions` may be empty for an initial project
with just per-part colors. New boxes use the same size/center/Euler convention
above, but target a physical `instance_id`, not a manually chosen Bambu object ID.
Parent IDs, physical component links, production UUIDs and modifier resources
are generated; repeated physical instances retain shared local geometry and
their explicit print poses. No mesh splitting, painting inference, automatic
boundary discovery or one-modifier-per-feature generation occurs.

Use the same `cadkit.manufacturing` generate/verify commands. The optional output
adds **`bambu-project.3mf`** alongside the unchanged standard-format `print.3mf`
and `delivery-state.json`. The companion embeds physical meshes, object/part
settings, editable modifiers, slot assignments, and the original source contract.
Its receipt checks and file hash are verified with the standard delivery.
Without this field, the existing two-file delivery and behavior are unchanged.
The toolkit and new project's qualified runtime include the shared `cadkit.bambu`
module; older runtimes require explicit migration and renewed qualification,
not reuse of old approval/evidence to qualify changed code.

Each slot is labeled **Generic PLA** with type `PLA`, vendor `Generic` and the
requested display color. These are **replaceable placeholders**, not declarations
that the actual material is PLA or that a compatible installed preset exists.
No material temperatures, diameter, printer, nozzle, bed, print/process preset,
supports, thumbnails or G-code are fabricated or bundled. On opening the file
as a project, select the actual printer/nozzle and print profile, replace each
generic slot with the real filament profile, inspect placement/modifier overlap,
and slice. Bambu may ask to resolve missing presets or use current settings;
do not treat its selected defaults as qualified settings.

The format targets the native Bambu 2.9 project structures observed in the
reference project and checked against
[`bbs_3mf.cpp`](https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Format/bbs_3mf.cpp)
(`_handle_end_metadata`, `_extract_project_config_from_archive`) and
[`Config.cpp`](https://github.com/bambulab/BambuStudio/blob/master/src/libslic3r/Config.cpp)
(`load_from_json`). Native import gates project-config loading on the
`BambuStudio-` application marker. The companion uses
`BambuStudio-02.09.02.65` as a **format compatibility marker**, and separately
records `cadkit.manufacturing` as its actual generator in model metadata and
`Metadata/bambu.json`; it was not generated or approved by Bambu Studio.

Generation first runs the unchanged qualified-source and serialized physical
mesh checks, then stages the companion. Verification checks the exact companion
member set/content, copied local physical mesh XML, instance poses, modifier
geometry/links, generic slots, and embedded contract against the checked standard
package. A rehashed but changed companion fails. Unknown settings, missing
opt-in/source, missing/duplicate instance mappings, invalid slots, duplicate
region names, nonpositive sizes and nonfinite transforms fail before publication.
These are serialized consistency checks; **actual Bambu load/slice acceptance
has not been run**, and no printer compatibility or printing readiness is claimed.
