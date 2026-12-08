# PLAN — `once` ("say it once")

A Claude Code plugin in `solution/`. Hooks are `sh` wrappers around `python3` (stdlib only, **3.9-compatible**; macOS ships 3.9.6). No network, no model calls. If python3 is missing, or anything throws, the hook exits 0 silently. Target: under 300 ms per hook.

## Layout

```
solution/
  .claude-plugin/plugin.json      name "once"
  hooks/hooks.json                {"hooks": {...}}; commands call "${CLAUDE_PLUGIN_ROOT}"/scripts/once-hook <event>
  scripts/once-hook               sh wrapper: python3 present? else exit 0
  scripts/once                    CLI Claude calls via Bash (full path given at SessionStart; not bin/, which
                                  claude.ai refuses): once save|list|show|retire|compile|tidy|status
  lib/main.py, lib/once/          python package: store, redact, compile, hooks, cli (+ detect, match, expiry)
  skills/remember/SKILL.md        how to save a memory (fields, why, source) -> calls `once save`
  skills/tidy/SKILL.md            /once:tidy  merge, prune, re-verify
  skills/status/SKILL.md          /once:status (extension)
  tests/                          run_tests.sh: hook JSON fixtures per job + redaction tests
```

## What the plugin writes, in the project

| Path | What it is |
|---|---|
| `.once/memory/<id>.md` | Source of truth. One memory per file, with frontmatter (fields as in the brief). |
| `.once/history.log` | Append-only log of status changes: expired, superseded, needs_review, and why. |
| `.once/state/` | Per-session scratch: pending decisions, recent failures. Gitignored, and redacted like everything else. |
| `CLAUDE.md` | Managed block between `<!-- once:begin -->` / `<!-- once:end -->`. Rebuilt each time, global rules only, ≤ 40 lines. |
| `.claude/rules/once-<slug>.md` | Folder-scoped rules with `paths:` frontmatter. Rebuilt from the store; stale ones are deleted. |

Every write goes through `redact.py`: known token patterns (the same set `./check` uses, plus more), `KEY=value` from `.env*`, URLs with credentials, `Bearer …`, private keys, and high-entropy strings of 32 characters or more. Raw command output and `.env*` contents are never stored, only a short error signature. Writes are atomic (a temp file, then rename).

## The six jobs

| # | Job | Delivered by |
|---|---|---|
| 1 | Remember what was agreed, and why | **UserPromptSubmit** `detect.py` spots decision language ("always", "never", "we decided", "from now on", "don't … because", "until …"). It adds context telling Claude to run `once save` with who, when (an ISO date), why and the quote, and to ask once for a reason or write "reason not given". The pending item goes in `.once/state`. **Stop**: if an item is still pending and `stop_hook_active` is false, it blocks once with a reason. **Next session**: the CLAUDE.md block and the rules load natively; **SessionStart** adds only what changed (expired, needs review). |
| 2 | Know when a rule stops applying | `expires_when` is a list of checks: `branch_merged:X`, `tag:X`, `file_exists:P`, `file_absent:P`, `dep:name>=ver` (package.json, pyproject, requirements), `date:YYYY-MM-DD`. **SessionStart** runs `expiry.py`: a met condition sets `expired`, recompiles, and writes the reason to the history log. **Drift**: a cited file whose git blob hash changed, or a path that no longer exists, sets `needs_review`. The next PreToolUse on that path tells Claude to verify, update or retire the memory. |
| 3 | Apply a rule only where it belongs | `applies_to.paths`: compiled to `.claude/rules/once-*.md`, which load natively when a matching file is read. **PreToolUse** (Edit, Write, MultiEdit, NotebookEdit) adds the matching rules as `additionalContext`. This covers rules not yet loaded, and Bash edits. **UserPromptSubmit** adds rules whose `applies_to.keywords` match the prompt. Nothing out of scope is added. |
| 4 | Learn from what went wrong | **PostToolUseFailure** (Bash) records the command, its normalized "purpose" (the tool plus its subcommand, e.g. `npm test`, `pytest`), and a redacted error signature (the first matching error line, cut to 120 characters) in `.once/state`. **PostToolUse** (Bash): when a later command for the same purpose succeeds, it tells Claude to save a `lesson` ("use X, not Y, because <signature>") with a prefilled `once save` line. A correction ("no, we use X", "that's wrong") in **UserPromptSubmit** triggers a lesson capture, as in job 1. |
| 5 | Keep the instructions clean | `once save` is an upsert. It matches on `key`, then on the same type with overlapping scope and title or subject token similarity ≥ 0.6. A match whose statement changed supersedes the old memory (`supersedes` / `superseded_by`, old status `superseded`); it never adds a line next to it. The compile step dedupes by normalized statement and keeps to the line budget (it drops lessons before rules). **`/once:tidy`** lists merge and prune candidates for Claude to confirm. |
| 6 | Stop a rule being broken again | An optional `match` on a memory: `bash: <regex>`, or `path: <glob>` + `content: <regex>`. **PreToolUse** checks it (Bash, Edit, Write). The first breach allows the action, adds a reminder and sets `violations += 1`. From the second breach on, or right away for `enforce: block`, it returns `permissionDecision: "deny"`, with a reason that quotes the rule, its why and its source. `enforce: off` disables this. |

## Facts I checked in the docs, and what is left to test

- The plugin root holds `hooks/hooks.json`, and the file needs the top-level `"hooks"` wrapper. Skills are namespaced as `/once:<skill>`. `${CLAUDE_PLUGIN_ROOT}` changes on update, so **no state goes in the plugin**; it all lives in the project's `.once/`.
- PostToolUseFailure exists, and a non-zero Bash exit fires it with `error: "Exit code N\n…"` (the docs show this by example).
- Stop: `decision:"block"` needs a `reason`; we check `stop_hook_active`.
- `.claude/rules` with `paths:` load only when a matching file is read or edited, and only when `project` is among the setting sources. The final round includes it.
- **Not documented, so I'll test them in M1:** whether PreToolUse `additionalContext` works with no decision; whether Claude sees the deny reason; and whether `--plugin-dir` hooks fire without a trust prompt in `claude -p`.

## Milestones

M1 skeleton + `plugin validate` → M2 jobs 1, 5 + redaction → M3 job 3 → M4 job 6 → M5 job 4 → M6 job 2 → M7 hook tests + multi-session e2e on a scratch repo → M8 README, `./check`, demo script → M9 extensions (a failing command becomes an instruction, retiring unused rules, a check-backed rule, `/once:status`). I commit to `main` after each one.

## Notes from building

- M3 change: rules with only task keywords are kept out of CLAUDE.md and every rules file; UserPromptSubmit adds them when the prompt mentions a keyword. Only repo-wide rules go in CLAUDE.md.
- End-to-end runs must use a project outside Claude Code's temp folder: `claude -p` does not load the project CLAUDE.md there.
- Tests: `sh solution/tests/run_tests.sh` (stdlib unittest, one scratch git repo per test; fake secrets built at runtime).
- M4: generated command matchers only match at a command position, so `grep npm package.json` is not a breach; our own `once` CLI is never matched. Lessons learned from a fixed command are `enforce: block` (the deny says what to run instead).
- M5: lessons are saved by the hooks themselves. A fix becomes a lesson only when the failure looked environmental (missing script, command not found, ...) and the working command has a different core, so a failing test followed by a different test run is not a lesson.
- M6: drift hashes cited files like `git hash-object` (no git call); `once verify <id>` clears needs_review.
- M7: casual phrasings. Detection now works per sentence, with three outcomes:
  - **decision** and **correction** arm the Stop net;
  - **maybe** ("don't touch X", which can be meant for one task) only adds a hint;
  - **questions** are skipped.
- M7: no wrong blocks.
  - Bash matchers see only what runs: quotes, heredocs, comments and grep/echo/cat arguments are blanked out, while `sh -c` and `eval` strings are kept.
  - A plain `--match-bash` word is anchored to a command position.
  - `needs_review` rules only remind.
  - An explicit exception in the prompt ("anyway", "just this once") allows the action and logs it.
  - Learned lessons are now `warn` and cite the project's command files, so a changed `package.json` makes them stale (they remind, never block).
- M7: a secret said in chat ("our staging key is X") is masked by `redact` even when it is short. A `once save` that copies it is denied: the hook reads the user's messages from the transcript tail and stores nothing.
- M7: a cited file that did not exist when the rule was saved is not drift.
