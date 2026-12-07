**Their words:**
- [pasted: hackathon overview, about 15 lines] [pasted: "Never say it twice" challenge brief, about 50 lines] [pasted: Slack channel questions and answers, about 200 lines] [pasted: README of the Cognivio memory server, about 200 lines] — "this is what I want to build something like this cognivio app ... based on all this I want you to give me an initial prompt for the session I will be using to develop this, in this session we will not be developing just creating prompts, our app wont be called coginivio but it will have most of the features (what woulkd be ideal for the hackathon)"
- "what is starter kit?"
- "done, check it and tell me what it contains"

**What I did:** This is a planning session: no plugin code. I wrote a kickoff prompt for the build session in a file outside this repo. I explained what the starter kit is. After the person cloned it, I read every kit file (README spec, CLAUDE.md, try-plugin, check, both manifests, .claude/settings.json, .worklog/README.md). I then rewrote the kickoff prompt to match the kit: build in solution/, design for how try-plugin runs the final round, filter secrets (a stored secret scores 0), use the kit's .worklog instead of a separate log, keep git history unchanged, extensions as tie-breakers, and python3 standard library behind an sh wrapper as the runtime.

**Files changed:** .worklog/2026-12-07T163721Z-review-starter-kit.md (the kickoff prompt is outside this repo)

**Where it stands:** Done. Waiting for them to pick a plugin name and start the build session with the kickoff prompt.
