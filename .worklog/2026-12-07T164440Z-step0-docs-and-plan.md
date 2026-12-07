**Their words:**
- [pasted: the kickoff brief for building the `once` plugin: kit facts, the six jobs and how to deliver each, deliverables, milestones 1–9, working rules; ends with "Start with step 0."; about 110 lines]

**What I did:** I read README.md, CLAUDE.md, try-plugin, check, both manifests and .claude/settings.json. I checked the local tools: python3 is 3.9.6, so the code must stay 3.9-compatible. I started a claude-code-guide helper agent to check the official docs on plugin layout, hooks.json, the input and output of each hook event, PreToolUse deny, Stop blocking, and `.claude/rules` with `paths:`. It reported back: PostToolUseFailure exists; `.claude/rules` with `paths:` load only when a matching file is read or edited, and only if `project` is a setting source; `${CLAUDE_PLUGIN_ROOT}` changes on update. Three points it could not find in the docs: PreToolUse additionalContext with no decision, whether Claude sees the deny reason, and whether `--plugin-dir` hooks need trust. I wrote PLAN.md, which maps each job to its hook, script and file. I found no hard conflict between the brief and the kit; the notes are in my reply. No code was written yet, while I wait for their OK.

**Files changed:** PLAN.md, .worklog/2026-12-07T164440Z-step0-docs-and-plan.md

**Where it stands:** Waiting for them: they need to OK PLAN.md before milestone 1 starts.
