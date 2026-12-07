**Their words:**
- "suggest a name for me, I will pick one, and you replace the name"

**What I did:** I suggested four names (Once, Tenet, Ledger, Lore), and they picked "Once". I replaced the name placeholders in the kickoff prompt (outside this repo) with `once`: the store is `.once/`, rule files are `.claude/rules/once-<slug>.md`, and the commands are `/once:tidy` and `/once:status`. I also added a line telling the build session to set the name in both manifest files. I did not change the manifests themselves; the build session does that in milestone 1.

**Files changed:** .worklog/2026-12-07T163931Z-pick-plugin-name.md (the kickoff prompt is outside this repo)

**Where it stands:** Done. The prompt is ready to paste into the build session.
