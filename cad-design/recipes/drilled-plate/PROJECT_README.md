# Opt-in drilled-plate project

This source was generated from your explicit recipe input. There are no default
dimensions: `design_brief.json` is authoritative, with sourced units/status and
revision dependencies. `recipe-input.json` is the historical initial input,
not the source for future edits. `plate_spec.py` validates the supported topology;
`checks.py` constructs independent direct-solid/material and full-bore probes.
Display material is unspecified. No engineering or fabrication approval.

Use the already approved interpreter from this project directory:

```powershell
python -B -m cadkit doctor --compact
python -B -m cadkit status --compact
python -B -m cadkit.incremental qualify
python -B -m cadkit.incremental verify
```

Doctor/status read only; qualify actually builds and checks reloaded STL/GLB.
Supply an approved `--browser` or existing `CADKIT_BROWSER` to qualify the
viewer; without it report geometry-only, not viewer approval. Source generation
alone does not run code, build, validate, display or approve anything.

After successful qualify + current freshness verify, inspect actual validation
and verified handoff. Reuse exactly covered checks while source/brief/exports
match; diagnose only missing requirements, errors, contradictions or stale hashes,
using bounded exact contracts rather than guessed SDK/reload pipelines. Use
returned paths; inventory once only if needed, without truncation.
Inspect review through an approved surface; launch success is not rendering.
Denied/browser not_run stays blocked/unverified, not a viewer pass or permission
bypass. Preserve pending state; only the user chooses Apply. No manufacturing
consent is inferred from exports, metadata, bounds/volume or mesh validity.

For sourced scalar corrections use the ordinary tracked `revise` path, not
requalification under the same ID. Changing hole count/topology requires full
source/check review and full-tier tracked revision. Unsupported shapes (blind
pockets, clamps, rounded outlines, slots, tangent/overlapping bores) are not
silently approximated. Preserve failed diagnostics and intact accepted exports.
The portable [complete project guide](../../templates/PROJECT_GUIDE.md) contains revision,
recovery, independent validation and pending-review safeguards. Its illustrative
riser examples are not this plate's requirements.
