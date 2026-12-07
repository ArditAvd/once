**Their words:**
- "what I did is copy paste everything inside the --- and pasted in claude session here [Image #5], what Do i say to it next?"

**What I did:** I read the PLAN.md that their build session wrote, and the screenshot of its questions. I judged the plan sound. I drafted a reply for them to paste into the build session. The reply answers its three questions (commit `.once/memory/`, keep `.once/state/` gitignored, a 40-line CLAUDE.md block), and adds four changes:
- The compiled CLAUDE.md and rules lines must show why, source and scope inline, because the scorer reads those.
- A standing SessionStart instruction to save decisions and corrections even when the keyword detector misses them.
- "Who" taken from git user.name, falling back to "the user".
- Stop after each milestone for their OK.

**Files changed:** .worklog/2026-12-07T164538Z-review-plan-reply.md

**Where it stands:** Waiting for them to paste the reply into the build session.
