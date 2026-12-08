**Their words:**
- [pasted: their go-ahead for M7 and M8 together, about 17 hours left. M7: catch about 10 casual ways of stating a decision; never block something harmless that only looks like a broken rule; a secret said in chat ("our staging key is xyz, never commit it") keeps the rule but never the key; one long run of about 10 sessions and 15 decisions, some changing and some expiring, then check CLAUDE.md is short, without duplicates or contradictions, with why/source/where on every line; check hook speed; test installing from GitHub in a clean profile. M8: a README replacing the spec (what it does, install, the six jobs with examples, files written, no network, secrets, requirements, tests, extensions, a video link spot); ./check fully passing with all worklog entries committed; a DEMO.md 3-minute recording script. Commit, push, and say what they need to do themselves. About 25 lines]

**What I did:**
- **Casual decisions:** my probe of 38 casual phrasings, 5 task-style ones and 34 everyday prompts showed most casual phrasings were missed. I rewrote `detect.py`:
  - it checks each sentence on its own and skips questions;
  - decisions and corrections arm the Stop safety net;
  - "maybe" instructions ("don't touch X") only add a hint;
  - the probe now gives 0 misses and 0 false alarms.
- **No wrong blocks:**
  - Bash matchers now see only the parts of a command that run. Text in quotes, heredocs and comments is ignored, and so are grep/echo/cat arguments, while `sh -c`/`eval` strings are still checked.
  - A plain `--match-bash` word is anchored to a command position.
  - A rule marked needs_review only reminds.
  - An explicit exception in the prompt ("anyway", "just this once") is allowed and logged.
  - Learned lessons now remind first, and they cite the project's command files, so they go stale instead of blocking when the scripts change.
- **Secrets said in chat:** "key is X" values are masked even when short. A `once save` that copies such a value is denied; the hook checks it against the transcript and stores nothing.
- **Bugs fixed:**
  - my new redaction masked the `key:` field, which the tests caught;
  - a file cited before it existed was flagged as drift, which the long run caught;
  - a help string printed `\b` as a backspace;
  - make errors weren't recognised as setup errors.
- **Tests:** I wrote 10 new hook tests; 62 pass.
- **Speed:** every hook takes 53–75 ms with 60 memories stored.
- **Long run:** 10 `claude -p` sessions on a new scratch project, with about 19 decisions said casually. pnpm→bun and tabs→4 spaces→prettier each left one line. The src/legacy rule expired on a branch merge and the /v1 rule on a tag. The CLAUDE.md block held 9 rules (14 lines) with why/source/where on every line, and the deploy rules stayed task-only. The staging key appears nowhere in what once wrote.
- **Second run:** a 5-session run showed a commit message and a grep that mention the command go untouched; the first real run got a reminder, the second was blocked, and "just this once" was allowed and logged.
- **Install test:** `claude plugin install once --marketplace ArditAvd/once` worked from GitHub into a clean profile, and the installed copy's hook ran. A full session there needs a login, so I didn't run one.
- **Hand-in files:** I wrote README.md and DEMO.md, bumped the version to 0.2.0, and added notes to PLAN.md. `./check` passes; I committed everything, including all worklog entries, and pushed to origin main.

**Files changed:** README.md, DEMO.md, PLAN.md, solution/.claude-plugin/plugin.json, solution/lib/once/{detect,enforce,hooks,redact,learn,expiry,cli,store}.py, solution/tests/test_once.py, .worklog/2026-12-08T155152Z-m7-m8-harden-readme-demo.md (and outside the repo: scratch projects ~/once-long and ~/once-install-test)

**Where it stands:** M7 and M8 are done and pushed. Left for them: record the video, add its link to the README, and submit. M9 extensions are still to do if they want them.
