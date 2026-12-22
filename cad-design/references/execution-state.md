# Compact execution continuation (opt-in)

Use the approved interpreter and existing project cwd. `-B` also suppresses
Python's import-cache writes. These commands do not execute geometry, install
anything, open a browser, stage a revision or perform Apply:

```text
python -B -m cadkit status --compact
python -B -m cadkit doctor --compact
python -B -m cadkit execution show --json
```

`status --compact` includes revision/qualification, recorded choice gates and
local continuation metadata. Missing metadata is explicitly `missing`;
observations without a next hint are `unknown`. A changed binding or evidence
is `stale`, with no eligible next hint. Corrupt metadata is a structured error,
not missing state. No inspection creates, repairs or prunes the ledger.
Existing `status --json` and `doctor --json` behavior remains unchanged;
`status --json --execution` opts into full execution diagnostics.

Compact views emit at most 4,000 characters, including the newline. A common
continuation targets 2,000; long paths or blockers can require more. Overflow
fails explicitly, with no partial success or silently truncated blockers.
Use the full diagnostics and `execution show --full --json` for all retained
observations, read ranges and evidence pointers.

## Explicit writes, separate from inspection

Only the following operations create/update `.cadkit-local/execution.json`.
The scaffold's existing ignore rule keeps this project-local metadata out of
version control. Nothing is initialized automatically.

```text
python -B -m cadkit execution plan --next inspect_environment
python -B -m cadkit execution plan --next inspect_evidence --blocker "Checks failed; inspect retained log"
python -B -m cadkit execution record --action check_run --outcome failed --evidence output/check-result.txt
python -B -m cadkit execution record-read --file README.md --start 1 --end 30
```

`record` is an explicit **operator-reported observation** of a completed action.
Run the separately authorized action first and retain its actual result. A log,
report or edited source must already exist inside the project; its bytes are
hash-bound. This metadata does not independently verify the asserted outcome.
Supported action IDs: `source_edit`, `check_run`, `export_run`, `visual_inspection`.
Only `passed`/`failed` outcomes are admitted; `planned`, approval, human Apply
and installation are not recordable actions. Never record a proposal or
scaffold copy as completed custom modeling.

`plan` stores exactly one next-action identifier and an optional full blocker,
never a completion. IDs: `inspect_status`, `inspect_environment`,
`inspect_evidence`, `edit_source`, `run_checks`, `qualify`, `verify`. These are
hints, **not executable commands or permission grants**. No ledger command is
executed. Blockers/recorded choices restrict hints to diagnostics; metadata
readiness is required for check/qualification hints, and existing status
eligibility still governs qualify/verify. A recorded failure cannot be
promoted to qualify/verify. Unrecorded ambiguity is not detected.

Bindings cover project cwd, source/runtime bytes, authoritative brief bytes,
revision identity, actual interpreter/platform, package discovery and browser
environment evidence. Changing them invalidates the hint. Recording a new
observation also invalidates the old hint until explicitly replanned. Altered
or missing observation evidence suppresses hints even after replanning.
Relocation preserves history but requires a fresh explicit plan; paths in
evidence remain project-relative. Interpreter/cwd identities are observations,
not proof that an execution location or tool was approved.

## Content-keyed read coverage

`execution read` is read-only. `record-read` explicitly records the range
returned by that invocation. Ranges are inclusive, 1-based, at most 120 lines,
and the complete emitted JSON must fit 5,000 characters. Oversize reads fail
without recording coverage. No source/template is imported or executed.

An explicitly selected reference root permits bounded canonical-document reads
without searching hidden/global folders:

```text
python -B -m cadkit execution record-read --reference-root "<installed-skill>" --file references/public-api.md --start 85 --end 100
python -B -m cadkit execution read --file PROJECT_GUIDE.md --start 1 --end 20
```

Coverage is keyed by whole-file SHA256 plus line range, not path. Byte-identical
canonical/copied documents share coverage; changed bytes do not. This records
returned reads, not human comprehension or model retention. It does not infer
coverage for reads performed through another tool.

## Limits and safety boundary

Dimensions, intent, design choices and recipe parameters stay exclusively in
the authoritative brief. Do not copy them into blockers or logs as a second
design specification. Doctor readiness is metadata-only, never import/ABI,
geometry, browser interaction or CAD acceptance success.

The ledger is limited to 256 KiB, 64 observations and 128 read ranges; blockers
are accepted in full up to 1,200 characters (longer input is refused).
It never automatically drops history, failed evidence or blockers. If full,
explicitly preserve/archive it before starting fresh. Evidence files are
limited to 8 MiB each; point to a compact retained report for larger artifacts.
Source binding admits at most 512 files/directories and 16 MiB per root.
Paths reject traversal, absolute paths/streams and linked/reparse components.
Writes use an exclusive lock and a same-directory replacement, rejecting a
concurrent update. A leftover lock is an explicit error, never auto-deleted.
Hashes are integrity checks, not signatures or authenticated execution proof.
## Installed session workspace

Installed scaffold/recipe creation reads the adjacent installer-generated
absolute workspace contract, not Git root, ledger values or a model-selected
root flag. The toolkit, session workspace and generated project are distinct.
The project retains a hash-bound pointer; compact status/doctor report the
identity without writing. Changed cwd/project/contract makes continuation stale
or explicitly invalid; it never silently grants a new root or repairs evidence.
Planned/recorded observations do not confer authorization. This mutable drift
guard cannot intercept arbitrary shell bypass or concurrent malicious path
replacement; filesystem permissions and host approvals remain authoritative.
Uninstalled standalone source remains unbound and preserves explicit external
destinations, not a native-session escape route.

