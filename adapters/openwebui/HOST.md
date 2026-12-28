# Open WebUI + Open Terminal host mapping

Requested execution: `{{EXECUTION_REQUEST}}`. This is intent, not detected
access or approval. Follow the [shared capability contract]({{SKILL_PATH}}/references/host-capabilities.md).

## Install and start explicitly

Use a clean toolkit distribution and an approved persistent workspace on the
selected Open Terminal machine. Run `install.py --host openwebui --destination
"<approved workspace>" --dry-run`, inspect the plan, then repeat without
`--dry-run`, using that machine's path syntax.
Installation copies `.openwebui/skills/cad-design`, this guide and
`.openwebui/cad-designer.md`, plus `.mechanical-design-toolkit/openwebui.json`.
It does not register a WebUI skill, configure the terminal, select a model or
install dependencies.

In an already configured, authenticated chat, select the intended Open Terminal
connection and native-tool-capable model. Confirm the connection identity,
established execution boundary, approved workspace and Python interpreter from
supplied context and actual tools. Chat uploads, localhost inference and a
terminal's home directory do not grant machine/path access. Read
`<workspace>/.openwebui/cad-designer.md` and its linked installed references with
the selected terminal's file tools. Report actual file, command, browser and
delivery capabilities before CAD work. Machine/server provisioning is outside
this adapter.

Use the [read-only doctor]({{SKILL_PATH}}/references/environment-doctor.md)
before scaffolding. It is not a CAD/import execution smoke or proof for a later
process. Do not expand doctor into execution or install missing dependencies
silently. The current modeling contract requires a sourced, ready brief, bounded
`initial-model` lookup and the applicable scaffold/build/validator identity.
Checked execution does not waive creator cwd/input/output guards or publication
gates. The illustrative starter is not an approved substitute for the requested model.

## Actual operations and child status

Consult the selected instance's exposed definitions; names/schemas vary.

| Operation | Mapping, only when actually exposed |
| --- | --- |
| Read/locate | `list_files`, `read_file`, `search_files`, `match_files`; bounded reads at returned paths |
| Edit | `write_file` / `replace_file_content` under normal approvals; preserve existing work |
| Execute | Noninteractive `run_command` with explicit approved interpreter/cwd and finite host timeout |
| Lifecycle | Retain actual command ID; use exposed status/log/stop operations in the same authenticated chat |
| Show | `display_file` requests preview, not model file readback or proof of rendering |
| Browser | Exposed shared-browser operations with actual returned session IDs and fresh element refs |
| Deliver | Authenticated Files-tab download or the host's actual attachment mechanism; verify exact files |

For installed-candidate experiments, the sole supported launch pattern is
[checked execution]({{SKILL_PATH}}/references/checked-execution.md):
pin the fresh installation receipt, run model and independent verifier as
separate guarded Python processes, retain per-step status/logs/provenance, and
stop the sequence on its first nonzero status. Use its status-preserving POSIX
or PowerShell wrapper when logging an exit code. Never use bare
`python model.py; echo "EXIT_CODE=$?"`: the echo masks Python failure.
An HTTP 200, native tool success envelope, output file or later repair does not
erase that failure or establish validation/publication success.

Do not substitute Python execution in a different environment for missing
terminal access. A response timeout can leave a command running; inspect/stop
only that owned command, not the server. Permission denials are not repairable
command failures. Disable pagers, bound logs and follow the separately released
trial limits. Interactive shell framing/submission remains unqualified.
This adapter does not repair server-side chat-context/lifecycle problems.

## Browser and artifact reachability

Inference server, Python workspace, terminal browser and user's browser can be
different machines. Remote localhost/file URLs and filesystem paths are not
automatically user-reachable. Keep authentication in the host; never embed
credentials or expose an unauthenticated listener.

Prefer authenticated Files-tab HTML preview/download where suitable. Do not
weaken iframe sandboxes. A shared Browser tab may render on the terminal, not
the user's machine. For approved loopback serving use the project's canonical
`serve_review.py --port 0 --no-open --timeout 180`, verify its actual response
and stop the owned server afterward. Do not bind to all interfaces, invent a
proxy route or open an unshared browser.

If remote preview is unavailable, download the review HTML/checked packet
through authenticated files, preserving companion paths. Verify delivery
separately from rendering. If neither route works, report delivery blocked.
Use the [checked handoff protocol]({{SKILL_PATH}}/references/regions-and-incremental.md)
in the existing page. Do not click Apply, synthesize its input or invoke
`apply()`. Report exported, checked, displayed, pending and applied separately.

## Qualification boundary

Packaging/subprocess tests enforce only the supported deterministic path.
They do not prove a model will select it, independent geometry correctness,
browser/WebGL behavior, authenticated delivery or user Apply.
The closed A/C v2.1 baseline remains a failed/incomplete episode with no
comparison winner; no new native run or release is implied here.
New trials require a new hash-bound candidate/freeze and separate release.
Use the [native recorder]({{SKILL_PATH}}/references/native-acceptance.md) without
converting historical observations into new passes. Record actual WebUI,
Open Terminal, interpreter and dependency versions, not assumed versions.

Upstream leads, not deployment authority:
- https://docs.openwebui.com/features/open-terminal/
- https://docs.openwebui.com/features/open-terminal/file-browser/
- https://github.com/open-webui/open-terminal

The deployed authenticated API documentation and exposed tool schemas are
authoritative for that deployment, not upstream main.
