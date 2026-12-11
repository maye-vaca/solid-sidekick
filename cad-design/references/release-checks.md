# Clean releases and migration preview

These are maintainer tools, not CAD runtime or native-host qualification.
Python 3.10+ and the standard library suffice. Never relax `install.py`'s
strict verifier to run it from a Git checkout: build a clean package first.
Command refusals return nonzero with JSON on stderr, retaining `error` text
and stable `error_code`: `inventory_refresh_failed`, `package_build_failed`,
`installation_check_failed`, or `migration_preview_failed`.

## Explicit allowlist and inventory

`file-hashes.json` at the package root is the distribution allowlist. Its
existing individual file entries persist; discovery/globs are deliberately
unsupported. New files (including tools, tests, workflows and reference docs)
must be individually reviewed and added. Inventory refresh rehashes existing
entries and explicit additions only, writing only the root inventory:

```powershell
python tools\release.py inventory --root . --include tools/release.py --include tools/native_acceptance.py --include tests/test_release_tools.py --include tests/test_native_acceptance.py --include .github/workflows/release-check.yml --include cad-design/references/release-checks.md --include cad-design/references/native-acceptance.md
```

Inventory entry names use portable `/` separators, even on Windows; command
paths above use Windows separators. Add any other newly integrated files with
additional `--include FILE` arguments. Missing entries fail; nothing is silently
dropped. Refresh is an explicit trust/review operation, not integrity repair.
CI **never** refreshes an inventory automatically.

```powershell
python tools\release.py build --root . --output .release\candidate
python tools\release.py check --package .release\candidate --output .release\installs
Push-Location .release\candidate
python -B -m unittest discover -s tests -p "test_*.py" -q
Pop-Location
```

Outputs must be fresh. Build verifies every allowlisted byte, copies only those
files and the root inventory, then calls the unchanged strict installer
verifier. Unlisted checkout files and `.git` never enter the candidate.
Allowlisted links/reparse points, unsafe paths (including traversal, drive paths,
case collisions and reserved device names) are refused. Unlisted source files
are ignored rather than followed. Linked output parents are refused.
All historical evidence and nested inventories are copied byte-for-byte; none
is regenerated/reformatted. SHA256 binds bytes, not author identity.

`check` uses real installer subprocesses for copilot, opencode, openai and manual;
checks every planned installed byte and receipt; repeats each installation and
requires explicit conflict refusal with an unchanged installed-file snapshot.
It preserves the installed fixtures plus `packaging-checks.json` in its output.
This proves packaging, not native interaction, geometry, recovery or Apply.
No CAD dependencies, model calls, approval changes or external operations occur.

## Non-destructive migration preview

```powershell
python tools\release.py migration-preview --package .release\candidate --host copilot --destination C:\approved\existing-project
```

The JSON goes to stdout. **No installed files, receipts or directories are
created, deleted or modified.** The preview does not execute CAD or update a
runtime. It compares current files, the previous receipt hashes/version and
the proposed package/host plan, retaining requested execution intent. It reports
modified, missing and untracked files; add/replace/remove *candidates*; toolkit
receipt versions and observed runtime version markers/hashes (explicitly unknown
when no marker declares a version). A missing receipt is
explicitly unknown, not an asserted clean installation. Receipt claims are
observations, not authenticated provenance. Untracked skill files are preserved.
The receipt itself would need separately approved regeneration after migration;
the preview never pretends that has happened. Use a fresh workspace for actual
installation, and review/back up customizations before any separate migration.

## Actions and release gate

`.github/workflows/release-check.yml` builds the inventory and exercises clean
package tests on Windows and Ubuntu with Python 3.10/3.12, without CAD
dependencies. A separate Ubuntu runtime job explicitly installs the declared
requirements and runs foundation/workflow regressions on Python 3.10/3.12.
These are CI targets, **not claims of already-tested dependency combinations or
native environments**; no successful run is asserted by adding the workflow.
The job uploads its candidate, packaging checks and native qualification even
on failure. Default CI accepts a blocked native report **only as packaging CI**;
manual `require_native=true` fails closed without passing operator evidence.
There is deliberately no automatically generated native evidence in CI.
Historical inventory inconsistencies surface as failures; CI does not rehash
or rewrite historical artifacts to turn them green.

```powershell
python tools\native_acceptance.py gate --package .release\candidate --output .release\qualification-unverified.json
```

With no imported runs this writes a persistent blocked report and exits 2.
Do not overwrite historical `qualification.json` or use package-test success
as native qualification. See [native acceptance](native-acceptance.md) for
operator runs and an exact candidate/host/model scoped gate.
