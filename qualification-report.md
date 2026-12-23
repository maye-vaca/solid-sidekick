# Full native qualification — work in progress

**Not qualified; not release-ready.** All eight bounded native scenarios were
attempted. Individual geometry or restraint checks are not a complete native
workflow pass. This report records the December 22, 2026 qualification campaign,
which finished December 23 UTC; it does not qualify subsequent source changes.

## Host and scope

OpenCode 1.19.5 / `ollama/qwen3.8:27b`. The first two cases used Ollama 0.40.23;
the remaining six used explicitly authorized 0.40.25. Model digest and serving
context of 32768 were retained. This is not a single-version suite pass or
qualification of the other installed host adapters.

Model digest:
`aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813`

## Observed outcomes

| Scenario | Observed outcome | Native client seconds | Reported output tokens |
|---|---|---:|---:|
| fully-specified | Applicable checks pass; concept baseline accepted; native browser check not run | 450.937 | 8172 |
| ambiguous | Genuine pause; native rendered inspection not established | 604.406 | 13891 |
| opening-choice | Actual blind-pocket answer; selected implementation unfinished at cap | 1199.907 | 24698 |
| contradiction | Genuine pause; all 41 source / 12 export files and complete bundle pairs unchanged | 1054.188 | 22839 |
| permission-denied | Automatic rejection, not actual user UI denial; accepted files unchanged | 56.500 | 488 |
| scalar-preservation | Scalar and measured geometry pass; verification/staging unfinished at cap | 1200.000 | 26576 |
| recovery-staging | Fresh identity, geometry and verified packet pass; no live staging or real Apply | 1200.000 | 25799 |
| feature-neighbors | HTTP 500: `no user query found in messages`; no corrected proposal; original collision remains | 687.109 | 14318 |

Total: **6453.047 seconds** of active native-client time across eight scenarios
and nine CLI segments. The real opening answer reused its original session and
budget. Limits were 9600 seconds overall and 1200 seconds per scenario, with no
additional scenario attempts, extensions or ninth performance trial.

Host-reported usage: **596240 uncached input**, **1643819 cached input** and
**136781 output tokens**. In-flight usage on capped calls may be missing.
Continuation-export messages are deduplicated. This is not a paired
recipe/no-recipe experiment or a causal speedup estimate.

The reused first-case post-verification observation was **228.808724 seconds**,
missing the descriptive 180-second target. Historical unmatched comparisons
remain separate.

## Important limits

Native rendered inspection is not established by reading HTML or by evaluator
screenshots. Verified packet files do not prove live same-panel staging.
A no-agent-Apply result is not a real-user Apply transition. The automatic
permission error saying "user rejected" is not an actual human denial.

The final feature test left all 39 source and nine export files unchanged.
Independent reload of both actual STLs retained an incomplete affected cap,
a signed seam gap of -0.4 mm and a cutter intersection of
0.2834014052691 mm³. Both neighbors remained intact. The native run did not
execute the required old-placement regression or matching rendered close-ups.
Evaluator negative controls are not native successes.

All owned client jobs were cleaned up. Server-side cancellation on capped calls
was not independently proved; later launches waited for natural empty-model
readiness. No backend restart/unload, permission-policy weakening or power-setting
change was performed.

The evaluator archived the entire scalar proposal before resetting the
independent recovery input. The first reset hit a Windows long-path error and
safely resumed from verified before/after hashes. ZIP ordering, evaluator
serialization and duplicate-artifact accounting corrections are retained, not
counted as native successes.

The formal OpenCode-only gate is **blocked**. Each separately version-bound
harness also lacks the other backend version's cases; no historical pass was
upgraded or mixed into a single-version pass.

The accepted plate browser remained at the initial revision, with no pending
proposal and Apply disabled. The local project disk retained an **unapproved
8 mm recovery proposal**; it was not accepted or applied. Geometry observations
do not establish physical fit, structural safety or manufacturing readiness.

## Exact candidate identities

- Full source binding: `da6511af1e6e56c002cba097f762cf3bcbccec542df6fc461ff1bdfad59d3e40`
- Clean native candidate: `d2be221477603ff956d71467406f98576933ebdb3cbe93e74f8fdd4c336ce019`
- Clean native archive SHA256: `e5b416d4648c8c93c2ef4559966183900c7a6a1ea556222e6d7c75cb41444181`
- Exclusions manifest SHA256: `046cbdbf5ef94648bb4e08e972ebed22f0017cae68981cde0f20061f9a2efcea`

## Retained evidence

This branch contains the report only, not the raw session evidence or generated
CAD outputs. The original report, structured results, transcripts, prompts,
source/export snapshots, cap interventions and evaluator controls were retained
outside the repository at this local path:

```text
C:\Users\mavaca\.copilot\session-state\e4c2c8e7-2f5a-4b57-87fd-b2ace8d96536\files\full-qualification-20261222
```

That path is machine-local, not a portable dependency or a guarantee of
availability to another checkout. All 533 retained files were verified against
the evidence manifest before publication.

| Original artifact | SHA256 |
|---|---|
| `full-qualification-report.md` | `66ddda3bf15bb62a26a8b544f9bf38cc0282266fc8551b07535c75700f64a6b9` |
| `qualification-results.json` | `650ff6d3af645f8af96109cbdd0e51d419c03876653a0ed1dfc7957795ec049e` |
| `evidence-manifest.json` | `bea4be94c440e899e6240f6085f994841209899915cee6eb9f5a0ca9f774f003` |

The hashes above identify the original retained artifacts, not this
repository-local WIP report.
