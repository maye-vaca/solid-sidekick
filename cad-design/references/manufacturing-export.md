# Explicit print orientation and 3MF delivery

`cadkit.manufacturing` creates an opt-in companion delivery without modifying the
design, assembly placements, STL/GLB exports, review, validation or qualification.
It packages checked local meshes in millimetres, one object per referenced
physical part and one build item per physical instance. Repeated parts share
geometry; finish regions are not additional parts. Part and instance IDs are
retained as 3MF `partnumber` attributes and in embedded provenance.

This is **mesh delivery, not fabrication approval**. It does not choose an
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
