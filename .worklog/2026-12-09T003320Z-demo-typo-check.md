**Their words:**
- "[Image #13]"

**What I did:** In the screenshot the right terminal shows `cat CLOUDE.md` (misspelt) failing, and the Claude window on the left looks empty. I checked ~/once-video: `.once/memory` and `.once/state` exist, so the SessionStart hook ran and the plugin is loaded. There is no CLAUDE.md yet, because nothing has been said to Claude. I told them to type the pnpm sentence in the left window first, wait for Claude to finish, and then run `cat CLAUDE.md` with the right spelling.

**Files changed:** .worklog/2026-12-09T003320Z-demo-typo-check.md

**Where it stands:** Waiting for them to do the practice run.
