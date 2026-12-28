# Open WebUI CAD startup

This is an explicitly readable host profile, not an automatically registered
WebUI skill, model preset, plugin or agent. Read [the host guide]({{HOST_GUIDE}}),
then the canonical [SKILL.md]({{SKILL_PATH}}/SKILL.md).
Before modeling, read the installed [public API]({{SKILL_PATH}}/references/public-api.md)
and [operating model]({{SKILL_PATH}}/references/operating-model.md).
Use the current sourced-brief/modeling contract, not APIs recalled from an older
candidate. The installed skill is the single source of CAD and capability policy.

Use the selected Open Terminal's approved workspace and actual tool schemas.
Prefer saved scripts and noninteractive commands, not interactive shell input.
When an experiment requires the installed candidate, use the
[checked execution path]({{SKILL_PATH}}/references/checked-execution.md) for
**every** modeling and independent verifier process.
HTTP/tool transport success is not child process success. Report failed and
recovered attempts separately. Loading a checked revision stages it; only the
user chooses Apply.
