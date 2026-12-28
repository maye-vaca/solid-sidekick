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

`check` uses real installer subprocesses for copilot, opencode, openai, openwebui and manual;
checks every planned installed byte and receipt; repeats each installation and
requires explicit conflict refusal with an unchanged installed-file snapshot.
It preserves the installed fixtures plus `packaging-checks.json` in its output.
This proves packaging, not native interaction, geometry, recovery or Apply.
No CAD dependencies, model calls, approval changes or external operations occur.

## Historical example byte restoration (2026-12-11)

The first repository commit,
[`2978457e26e2c360af0e211dde72159edd4ac7c0`](https://github.com/maye-vaca/solid-sidekick/commit/2978457e26e2c360af0e211dde72159edd4ac7c0),
already contains six LF/CRLF mismatches in `examples/portable-review/`.
The first failed `LICENSE` assertion masked the other five. The committed
license is 1,095 LF bytes,
SHA256 `6624ce43fa83598cfcd4df7b40b675c910ac404a25dc403fa0801fb02871596a`;
the inventory expects
`f935639b96a228427f9c73e4453e8347fb9c227fc16d4aa4f7079046b149c2c6`.
Replacing only its 21 LF line endings with CRLF produces 1,116 bytes and
**exactly that expected hash**. The same byte-only reconstruction reproduces
each of the other five expected hashes from the
[unchanged historical inventory](https://github.com/maye-vaca/solid-sidekick/blob/2978457e26e2c360af0e211dde72159edd4ac7c0/examples/portable-review/file-hashes.json).

| File | Committed LF bytes | Restored CRLF bytes | Historical SHA256 reproduced |
| --- | ---: | ---: | --- |
| `LICENSE` | 1095 | 1116 | `f935639b96a228427f9c73e4453e8347fb9c227fc16d4aa4f7079046b149c2c6` |
| `START_HERE.html` | 3547 | 3605 | `bee3ddc778aca0a2ae123597fe99d56e7d193f66393d842397157faeefb4f454` |
| `THIRD_PARTY_NOTICES` | 1793 | 1827 | `bdb2c753baf6c3cea4d113af42bf1564d9b55ed3a6d9b7ea0ea33a0a9dd47fd0` |
| `expected-state.json` | 1005 | 1044 | `f3805c4a0ea0e6db36778226454fa18b1eeddd3f0fa2b3b9c8454574e88c466d` |
| `review.html` | 630993 | 631161 | `9d7c722220f15995325beadf95d78390103a706da5e03638bb84160b4e69330e` |
| `updates/revision-b.json` | 1209472 | 1209476 | `840c02d1aa949a3bbff82f553a9a4e36350b3cfdfdc465dca6e26c08b18dc949` |

The pre-repair files remain accessible at the pinned commit; its license is
Git blob `e9c9f3fa7b936125aabdaa0e07435c8ebef40ac7`. This restores the exact
inventory-bound byte formats rather than replacing expected hashes to match
the LF files. `acceptance.json` already matches its expected hash and is not
changed. The nested inventory remains
byte-identical (SHA256
`ed70c63cd5b50680cb719df26ec855bd81a11699a6805bf7e4d0f6dafab45d7f`);
only the root distribution inventory is refreshed for the restored files.
No license wording, copyright notice, terms, root `LICENSE`, decoded geometry,
revision identities or acceptance results change. Existing `-text` attributes
preserve the restored example bytes across checkout settings. A scoped
`cr-at-eol` whitespace rule recognizes this example's CRLF without disabling
other whitespace checks.

The original event that produced the LF/CRLF mismatch is not established by
the available history. The byte-level reconstruction matches the historical
inventory; hashes alone do not authenticate authorship or establish rights.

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
