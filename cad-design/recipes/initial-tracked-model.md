# Recipe: initial tracked model

Opt-in workflow only: no shape, dimensions, topology or accepted baseline is
provided. The brief remains authoritative. Never run commands from execution
metadata. Use the already approved interpreter and cwd; no automatic setup,
permission change, user approval or Apply.

Keep the installer-selected absolute session workspace separate from the
installed toolkit and generated project. Resolve skill anchors there even after
cwd changes, never from Git root. Installed creators require cwd/input/output/
staging inside that workspace and reject stale/linked paths before writing.
Do not edit/remove the mutable contract or use unbound source to bypass a
refusal; it is a drift guard, not a sandbox or permission grant.

## 1. Scope and read state

Resolve the actual deliverable and consequential choices from supplied intent.
Reuse real choices/delegation. If unresolved, use the installed standalone
checkpoint renderer and drawing-production contract, inspect comparable
alternatives, ask one focused question and wait; do not model past the gate.
Keep existing accepted projects intact.

For an existing project, run from its directory:

```powershell
python -B -m cadkit status --compact
python -B -m cadkit execution show
```

Missing metadata is not failure or permission to invent prior progress.
Stale/corrupt/failed state is not current evidence. Read required source and
evidence before resuming; never overwrite a project to restart this recipe.

## 2. Scaffold and inspect the approved interpreter

For a genuinely new design only, use the installed skill's helper:

```powershell
python -B "<skill>\scripts\new_project.py" "<new-project>"
```

An explicitly selected source generator may fulfill scaffold and source/check
phases instead. If it already created this project, reuse it and skip the
creator above; never run two creators into the same destination.

Change to that generated directory. Its initial geometry is illustrative,
unless a selected generator supplied the requested sourced design.
`cadkit` is project-local, not globally installed.

```powershell
python -B -m cadkit doctor --compact
python -B -m cadkit status --compact
```

These are read-only metadata checks, not geometry/browser qualification.
Reuse compatible installed dependencies. Install only after a real missing
dependency finding or intentional dependency change under normal approvals.

## 3. Source and independent requirements

Use the installed stdlib lookup for the next exact topic, not broad orientation:

```powershell
python -B "<skill>\scripts\lookup.py" initial-model
```

Use exact helper/assembly/checks cards as needed; complete contracts use
`TOPIC --contract --page N`. Retain operating/preservation safeguards.
Adapt `model.py`, `design_brief.json` and `checks.py` together for the actual
design. Record sourced units, dimensions, intent, dependencies and unresolved
decisions; do not hand-advance revision or copy an example as completion.
If a selected generator already supplied these files, inspect/check them
against the actual brief; do not rewrite correct source merely to repeat a phase.
Independent checks must cover voids, retained material and affected neighbors,
not just bounds/aggregate volume or generic mesh validity.

Optional local continuation is explicit and never executes the next action:

```powershell
python -B -m cadkit execution plan --next edit_source
python -B -m cadkit execution record-read --file model.py --start 1 --end 20
```

Select an existing <=120-line/5,000-character range. Record completed outcomes
only with `execution record --action ... --outcome ... --evidence ...`;
these are operator reports, not execution proof. Plans never establish success.

## 4. Build and validate

After actual source/brief/check edits, run the shared initial publication path:

```powershell
python -B -m cadkit.incremental qualify
python -B -m cadkit.incremental verify
```

Qualification builds source, exports and validates actual reloaded artifacts.
For browser qualification supply the approved executable with `--browser`, or
the existing `CADKIT_BROWSER`. Without it, report geometry-only qualification.
On failure preserve diagnostics/lineage; do not claim readiness or bypass checks.
Do not separately repeat exports/qualification without a changed reason.
After publication use the revision/recovery contracts, not initial requalification.

## 5. Review and stop

Inspect the approved review surface and named-feature/neighbor evidence.
Report exported, checked, displayed, pending and applied separately. For an
approved existing-panel transport use `verify --include-packet` without dumping
large packets into chat; preserve active revision/camera/selection/visibility.
Only the user chooses Apply. No panel access is a blocker, not a bypass.
Never describe a generated preview, ledger entry or geometry check as physical
fit, fabrication approval, human acceptance or independent execution proof.
