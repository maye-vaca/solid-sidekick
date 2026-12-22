# OpenCode host mapping

Session workspace: `{{SESSION_WORKSPACE}}` (the host-approved installation
destination). This is distinct from the installed skill directory and any
generated CAD project. Resolve profile project-root anchors from this absolute
workspace even after a tool changes cwd; Git root is not the workspace.
Keep command cwd, input JSON and generated projects inside it. The installer
writes an adjacent workspace contract used automatically by scaffold and
drilled-plate creation before any parent/staging/destination writes. There is
no model-supplied root flag. A moved/stale installation must be inspected and
freshly installed through the approved host route, not unbound or edited to
bypass refusal. The contract is mutable defense-in-depth, not a sandbox,
permission grant or protection from arbitrary shell/file changes.

Requested execution: `{{EXECUTION_REQUEST}}`. Treat this as intent, not detected
access or a permission grant. Follow the
[shared capability contract]({{SKILL_PATH}}/references/host-capabilities.md).

Use the installed host's actual read/edit/shell tools under normal approvals.
Ask through an available question UI or one visible reply followed by waiting.
Do not invoke Copilot canvas, attachment or session APIs, or the Copilot CLI
harness. Those are not dependencies of this host.

Open the verified review page automatically in the user's default browser when
the host has no in-app canvas or file viewer. OpenCode has no canvas (GitHub
Copilot does); do not wait to be asked to launch a review page. Opening a fresh
page for the first review is fine; the user still uses Load newer review for
checked packets and chooses Apply. Do not substitute a remote workspace's file
URL for a local downloadable file.

If direct access is denied, stop and report the host/access blocker. Do not
switch transport to evade file permissions or DLP. Keep the existing review
page and use verified packets there; a replacement page is not staging.

For the first display only, an already approved loopback HTTP server is an
optional delivery mode, not a denial workaround:
- from a new project with the helper, run `python serve_review.py --port 0`
  (or `python -m cadkit.review_server --output "<output folder>"`);
- the helper selects a free loopback port, prints the real URL, disables
  directory listings and opens the review page in the default browser;
- confirm the server responds before telling the user it is ready, then stop
  the server after the user has the page.
Loopback only: never bind the server to another interface. Do not strip DLP
tags or infer policy approval from the server being technically reachable.

Ollama serves a model; OpenCode provides agent tools. A localhost endpoint in
a remote workspace is local to that workspace, not necessarily the user's
computer. Endpoint choice and enabled integrations determine model/data
processing boundaries. This adapter does not configure Ollama, cloud fallback,
web tools or telemetry. No local-only privacy claim follows from installation.
Denied operations stop without switching tools or endpoints.

Setup notes for a fresh OpenCode + Ollama project:
1. Install this adapter into the project (the installer refuses package
   folders containing unlisted files; use the explicit clean-release tooling
   in the shared release guide rather than installing from a Git checkout).
2. Add an Ollama provider to your opencode.json (for example
   `ollama` with `npm: "@ai-sdk/openai-compatible/chat"`, a
   `http://localhost:11434/v1` baseURL, and the model IDs you want);
   OpenCode does not discover Ollama automatically.
3. Quit and restart OpenCode so the `cad-designer` agent and `cad-design`
   skill are loaded.
4. For detailed modeling, check the approved project interpreter against
   `{{SKILL_PATH}}/scripts/foundation/requirements.txt`. Reuse compatible
   installed dependencies; install only when required under normal approvals.

The installation root is not a generated CAD project, and the bundled
`cadkit` package is not installed into global site-packages. Before a topology
choice, invoke the profile's exact project-relative checkpoint renderer as a
script with explicit `--project` and `--input` paths. It uses only Python's
standard library and writes beneath `exploration`; no scaffold, venv or
geometry-package installation is needed for comparable interpretation pages.
Use approved delivery/inspection capabilities and report unavailable display;
neither page creation nor a prose fallback establishes inspected visuals.

For a selected/delegated detailed design, use the installed `new_project.py`
helper and switch to the generated project before `python -m cadkit` commands.
The helper copies the package locally without installing or executing geometry.
From there, `python -B -m cadkit doctor --json` checks the approved interpreter.
An import failure from the installation root is not evidence that these
bundled entry points are absent, nor a reason to upgrade pip or global packages.

The installed agent includes the manifest's exact project-relative host-guide,
skill and checkpoint paths. Resolve them from OpenCode's session working directory, which can differ
from the Git root. Default OpenCode glob searches can omit hidden `.opencode`;
use the named file rather than treating an empty glob as a missing installation.
The profile also limits reference reads to explicit pages of at most 120 lines.
These are loading/usability safeguards, not a hard context limit or evidence of
native CAD success. Keep the provider budget matched to the effective serving
context; automatic compaction does not make oversized tool results safe.
