**Their words:**
- [pasted: their go-ahead for M4, M5 and M6 together, about 19 hours left. M4: count matcher breaches in PreToolUse, remind the first time, deny from the second or at once for enforce: block, quoting rule, why and source; a matcher saved automatically for "never do X" commands. M5: record failed commands and a redacted error signature, save a lesson from the hook when a later command for the same purpose works, and a lesson after two identical failures. M6: check expires_when at SessionStart, turn "until ..." phrases into conditions, and mark drift as needs_review, with a prompt at the next edit. For each job: hook tests, a real claude -p run on ~/once-demo, then commit, push, and a summary with commands. About 25 lines]

**What I did:**
- **New modules:** I added three to solution/lib/once:
  - `enforce.py`: matchers for Bash, Edit, Write, MultiEdit and NotebookEdit. A first breach reminds; the second, or `enforce: block`, denies, with a reason that quotes the rule, why and source. Our own `once` CLI is never blocked, and generated matchers only fire at a command position. A matcher is derived from "never run `X`".
  - `learn.py`: failure signatures (one redacted line, never raw output), and lessons saved by the hooks themselves. A fix lesson blocks the old command next time. The same environment error twice also becomes a lesson.
  - `expiry.py`: branch_merged, tag, version, file_exists, file_absent, dep and date conditions; "until ..." phrases become suggested --expires; drift from cited files' blob hashes and from paths or scripts that have gone.
- **Hooks and CLI:** I wired these into SessionStart, UserPromptSubmit, PreToolUse, PostToolUse and PostToolUseFailure. I added `once verify` and auto-citing of named files.
- **Bugs fixed:** the redaction second pass masked blob hashes, and a test helper named `fail` overrode unittest's method.
- **Tests:** I wrote 20 more hook tests (52 in total); all pass.
- **Real runs:** I created ~/once-demo, a small Node project, and ran 9 `claude -p` sessions on it:
  - npm test failed, then npm run test:unit worked: a lesson was saved by the hook, and the next session used the right command directly.
  - "never run `rm -rf dist`": the first breach got a reminder and the second session was blocked, with the rule, why and source.
  - "leave src/legacy alone until the redesign branch is merged": saved with branch_merged:redesign. After I merged a redesign branch, the next session start expired it and removed its rules file.
  - A rule citing src/api/users.js: after I changed that file as a teammate would, it became needs_review. In the next session Claude checked it and ran `once verify`.
- **Check and commit:** `./check` has only the README FAIL, which is due in M8. I committed (f6984bb) and pushed to origin main.

**Files changed:** solution/lib/once/{enforce,learn,expiry,hooks,cli,store}.py, solution/tests/test_once.py, PLAN.md, .worklog/2026-12-08T125640Z-m4-m6-enforce-learn-expire.md (and outside the repo: ~/once-demo, the scratch project they named)

**Where it stands:** M4, M5 and M6 are done and pushed. Waiting for their OK before M7, hardening.
