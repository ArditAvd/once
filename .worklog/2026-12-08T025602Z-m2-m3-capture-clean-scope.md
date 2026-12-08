**Their words:**
- [pasted: their go-ahead for M2 and M3 together. M2: keyword detection in UserPromptSubmit plus the Stop safety net, upsert and supersede, dedupe, line budget, corrections. M3: PreToolUse path injection, prompt keyword injection, and task-keyword rules kept out of CLAUDE.md. Also: fix the [[:space:]] matcher, build fake secrets in tests at runtime, add tests/run_tests.sh, do a real claude -p run across two sessions, then run tests, commit, push, and show a summary and commands. About 25 lines]

**What I did:**
- **New modules:** `detect.py` spots decision and correction language; questions skip the loose patterns. `match.py` does path globs and translates POSIX regex classes like [[:space:]] to Python.
- **Upsert in the store:** a same statement updates in place, so a reason can be added later. A same key, `--replaces <id>`, or similar text in the same scope supersedes the old memory, and the history log records it.
- **Hooks:** UserPromptSubmit captures decisions and corrections and adds task rules that match the prompt. PreToolUse adds folder rules for the edited file, once per session. Stop blocks once when a spotted decision was not saved, guarded by stop_hook_active. `once save` now upserts, checks regexes and clears the pending item. I added `once dismiss`.
- **Compile:** task-keyword rules are no longer compiled anywhere.
- **Bugs found and fixed:**
  - My last M1 edit left a SyntaxError in hooks.py, which made every hook fail silently in the pushed M1 commit. The new tests caught it. Hooks now print tracebacks when ONCE_DEBUG is set.
  - Redaction masked memory ids again; it now leaves our own `id:` line alone.
  - Questions such as "which package manager do we use?" were flagged as corrections.
- **Tests:** I wrote `solution/tests/test_once.py` and `run_tests.sh`: 32 tests covering jobs 1, 3 and 5, redaction with fake secrets built at runtime, and robustness. All pass.
- **End-to-end:** `claude -p` did not load CLAUDE.md for a project inside Claude Code's temp folder, so I ran it in a folder next to the repo, then deleted it. Session 1 saved two decisions. Session 2 recalled who, when and why. Session 3 changed pnpm to bun, which superseded the old rule. Session 4 saw only bun. A fifth session's edit in src/api followed the folder rule.
- **Check and commit:** `./check` flagged two lines as secrets, and I reworded them. The only FAIL left is README, which is due in M8. I added a root .gitignore for __pycache__, and committed (cfed09b) and pushed to origin main. I saved a memory note about the temp-folder finding.

**Files changed:** solution/lib/main.py, solution/scripts/once-hook, solution/lib/once/{cli,compile,hooks,redact,store,detect,match}.py, solution/tests/test_once.py, solution/tests/run_tests.sh, .gitignore, PLAN.md, .worklog/2026-12-08T025602Z-m2-m3-capture-clean-scope.md

**Where it stands:** M2 and M3 are done and pushed. Waiting for their OK before M4.
