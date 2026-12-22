# Recipe: explicit drilled plate

Opt-in **new** tracked project only; never overwrite existing work. One sharp
rectangular plate, mm/in, 1-64 separate circular +Z through holes inside edges.
No blind pockets, fillets, slots, touching/overlapping or inferred holes.
No defaults; source/status cover all lengths.

Keep installed cwd/input/destination inside the profile's absolute session
workspace, not Git root. Shared preflight refuses drift before writes.
Unbound source is not permission to bypass this or host approvals.

Approved interpreter; source generation is stdlib-only:

```powershell
python -B "<skill>\scripts\drilled_plate.py" --input "<explicit-input.json>" --destination "<new-project>"
```

Schema: [input.schema.json](input.schema.json). Exact required keys:
`name`, `source`, `status`, `unit`, `width`, `depth`, `thickness`, `hole_type`,
`holes`. `hole_type`: `"through"`; each hole: numeric `x`, `y`, `diameter` in
that unit. X/Y centers use lower-front-left origin, +Z thickness/up. Status:
measured/confirmed/assumed/estimated. Finite positive numbers, never bool/string;
unknown keys fail. Transcribe actual user facts, not embedded task answers.

Generates model, brief, provenance, independent checks and canonical runtime;
no install, execution, export, validation, display or approval.
Default `new_project.py` is unchanged.

In the project run `doctor --compact`, `status --compact`, then
`python -B -m cadkit.incremental qualify` and `verify`. Preserve independent
bores/material, export/source/brief/manifest/review checks. Corrections use
tracked revision/recovery, not regeneration or changed geometry under an old ID.

## After current verification

After successful qualify + freshness verify: inspect actual validation and
verified handoff. Trust exactly covered requirements while
source/brief/exports stay unchanged; do not build a parallel guessed SDK/reload
pipeline. Check only missing requirements; errors, contradictions
or stale hashes reopen diagnosis via bounded exact API lookup.
Use returned review/artifact paths; inventory once only if needed, without
truncation (PowerShell `ForEach-Object { $_.FullName }`, not `Format-Table`).
Use permitted review launch/inspection; launch success is not observed rendering.
Browser `not_run`/denied access stays unverified/blocked: no bypass or viewer-pass
claim. Only the user chooses Apply; no manufacturing/fit/acceptance consent.
