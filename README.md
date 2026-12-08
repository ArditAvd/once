# once: say it once

A Claude Code plugin that gives Claude a project memory. You say a decision once, in passing ("stop using moment, we moved to date-fns"), and `once` does the rest:

- keeps it with **who** said it, **when** and **why**;
- brings it back in later sessions, **only where it applies**;
- ends it when its **condition is met** ("until the redesign is merged");
- notices when it went **stale** because the code moved;
- turns failed commands into **lessons**;
- **blocks** an action that breaks a rule that has already been broken once.

`CLAUDE.md` stays short and has no contradictions: a changed decision replaces the old line instead of sitting next to it.

Everything runs locally in hooks: `python3` standard library behind a small `sh` wrapper, **no network calls, no model calls**.

**Demo video:** _link coming_ <!-- VIDEO LINK HERE -->

## Install

In Claude Code:

```
/plugin install once --marketplace ArditAvd/once
```

or from a terminal:

```bash
claude plugin install once --marketplace ArditAvd/once
```

I tested the terminal command from GitHub into a clean Claude Code profile. It adds the `once` marketplace and installs `once@once`.

The two-step form also works:

```
/plugin marketplace add ArditAvd/once
/plugin install once@once
```

Then start Claude Code in any project. There is nothing to configure.

To try it without installing:

```bash
claude --plugin-dir /path/to/this/repo/solution
```

**Requirements:**
- Claude Code with plugin support;
- `python3` 3.9 or newer (standard library only; macOS ships 3.9);
- `git`, which is optional: it's used for the "who" name, branch, tag and drift checks.

If `python3` is missing, every hook exits 0 and does nothing: a hook never breaks a session.

## How it works in one picture

```
you say something ──► UserPromptSubmit spots decision/correction language ─┐
                      SessionStart gives Claude a standing instruction      ├─► Claude runs `once save ...`
                      Stop: safety net if a spotted decision wasn't saved ──┘          │
                                                                                         ▼
          .once/memory/<id>.md  (one file per memory: statement, why, who, when, quote, scope, expiry, matcher)
                                                                                         │  compiled
               ┌─────────────────────────────────────┬───────────────────────────────────┤
               ▼                                     ▼                                   ▼
  CLAUDE.md block (repo-wide rules,     .claude/rules/once-<folder>.md        task rules: added by
  ≤ 40 lines, rebuilt, never appended)  (paths: frontmatter, load per folder)  UserPromptSubmit on keyword
```

Every compiled line carries its own context, for example:

```
- Use bun, not npm or pnpm. Why: bun.lockb is the lockfile now. Source: Ardit Avdylaj, 2026-12-08. Applies: whole repo. `[package-manager-3f9c1a]`
```

## The six jobs, with examples

### 1. Remember what was agreed, and why

You say: *"we're on pnpm now, the lockfile is pnpm-lock.yaml"*

- **SessionStart** gives Claude a standing instruction: when the user states a decision, rule, preference or correction, save it with `once save`, with a statement, why, quote, key and scope. Claude does this in the same turn.
- **UserPromptSubmit** is a second net. It spots decision language in casual wording ("eh let's keep tabs here", "no more lodash", "X is banned", "we dropped redux in favor of zustand", "date-fns over moment", "no, it's pnpm not npm") and reminds Claude to save it. Questions and everyday prompts stay quiet ("stop the dev server", "never mind, revert that", "should we switch to pnpm?").
- **Stop** is the third net. If a spotted decision was still not saved, it asks Claude once to save or dismiss it. Instructions that may be meant only for the current task ("don't touch the migrations folder") only get a hint, never a Stop.
- **Who** is `git config user.name`, or "the user". **When** is today's date. **Why**: if no reason was given, the memory says "reason not given", and Claude asks once. Saving the same statement again with the reason fills it in.
- **Next session:** the rule is in `CLAUDE.md` (or in a folder rules file) with why, source and scope, so Claude reads it natively.

### 2. Know when a rule stops applying

You say: *"leave src/legacy alone until the redesign branch is merged"*

The rule is saved with `--expires branch_merged:redesign`. The hook suggests the condition from the wording: "until X is merged", "until v2 ships", "until 2027-01-31", "until we upgrade to react 19".

| Condition | Met when |
|---|---|
| `branch_merged:NAME` | that branch is merged into the main branch (fuzzy name match) |
| `tag:PATTERN` | a matching git tag exists (`tag:v2*`) |
| `version:X` | the project version (package.json, pyproject) reaches X |
| `dep:name>=X` | a dependency reaches that version (package.json, requirements, pyproject) |
| `file_exists:P` / `file_absent:P` | the path appears or disappears |
| `date:YYYY-MM-DD` | that day has come |

- **Expiry:** at each **SessionStart**, met conditions expire their rules. The rule leaves `CLAUDE.md` and `.claude/rules`, the reason goes to `.once/history.log`, and Claude is told what ended.
- **Drift:**
  - **What is watched:** rules cite the files they're about (`--cites`, or found automatically from backticked paths). The git blob hash is stored. If a cited file changes or disappears, or a named path or `package.json` script is gone, the memory becomes `needs_review`.
  - **What Claude is asked:** the next time Claude edits that code, **PreToolUse** asks it to check the rule. If the rule still holds, Claude runs `once verify <id>`. If it changed, `once save … --replaces <id>`. If it's no longer true, `once retire <id>`.
  - **No blocking:** a rule that may be stale never blocks; it only reminds.

### 3. Apply a rule only where it belongs

| Scope | Saved with | Where it shows up |
|---|---|---|
| whole repo | (nothing) | `CLAUDE.md` block |
| a folder | `--paths "src/api/**"` | `.claude/rules/once-src-api.md` with `paths:` frontmatter. It loads natively when Claude reads a matching file. **PreToolUse** also adds it as context when Claude edits a matching file (once per session). |
| a task | `--keywords "deploy,release"` | nowhere permanent. **UserPromptSubmit** adds it only when the prompt mentions the task ("deploy" matches "deploying"). |

Task rules never sit in `CLAUDE.md`, and folder rules never show up for other folders.

### 4. Learn from what went wrong

Claude runs `npm test` and it fails with `Missing script: "test"`. Then `npm run test:unit` works.

- **PostToolUseFailure** records the command, its purpose (test, lint, build, migrate…) and a **one-line, redacted** error signature. Raw output is never kept.
- **PostToolUse** sees a different command for the same purpose succeed after a setup-type failure: missing script, command not found, unknown option, and so on. The hook saves a lesson itself, without relying on Claude:
  `To test in this project, run "npm run test:unit", not "npm test". Why: "npm test" failed: npm error Missing script: "test".`
- **Next session:** the lesson is in `CLAUDE.md`. Running `npm test` again gets a reminder, then a block (see job 6).
- **Repeated failure:** the same setup error twice becomes a lesson even without a fix ("don't run X as is, find the project's command"). A later fix replaces it.
- **Code failures:** a failing test followed by another test run is a code problem, not a lesson.
- **Going stale:** lessons cite the project's command files (`package.json`, `Makefile`, `pyproject.toml`…). If those change, the lesson becomes `needs_review` and stops blocking.
- **Corrections from you:** "no, we use vitest", "that's wrong, the API lives in services/api" become lessons too, through job 1.

### 5. Keep the instructions clean

You say: *"change of plan: we're switching to bun, pnpm is out"*

- **Upsert, not append:** a new memory replaces an old one in these cases:
  - it has the same `--key` (`package-manager`);
  - it is passed with `--replaces <id>`;
  - it has a very similar statement in the same scope.

  The old memory is marked `superseded` (kept in `.once/memory` for history, gone from the compiled files), and the change is logged.
- **Dedupe:** saving the same statement again updates it in place, so there is still one memory.
- **Budget:** the `CLAUDE.md` block is rebuilt every time and capped at 40 lines, repo-wide rules only. Anything over the cap is summarized as "…and N more", never cut silently. Text outside the markers is never touched.

### 6. Stop a rule being broken again

You say: *"never run \`rm -rf dist\`, use \`npm run clean\`, it also wipes .cache"*

- **Matcher:** a rule can carry a matcher, either `--match-bash` for commands or `--match-path`/`--match-content` for edits. "Never run \`X\`" gets one automatically.
- **Breaches:** **PreToolUse** counts them.
  - **First breach:** allowed, with a reminder quoting the rule.
  - **From the second breach** (or at once with `--enforce block`): **denied**. The reason quotes the rule, why, who and when, and the user's words. Claude does it the right way or asks you.
- **Avoiding wrong blocks** (a wrong block is worse than a missed one):
  - Matchers only fire where the command actually runs. Text in quotes, heredocs and comments doesn't count, and neither do `grep`, `echo` and `cat` arguments: `git commit -m "no rm -rf dist"`, `grep 'rm -rf dist'`, `rm -rf dist-old` and `pnpm install` against an "npm" rule all pass. `bash -c "rm -rf dist"` and `cd web && rm -rf dist` are caught.
  - A plain-word matcher (`npm`) is anchored to a command position automatically.
  - A rule that may be stale (`needs_review`) only reminds.
  - If you explicitly ask for an exception ("run it anyway, just this once", "I know the rule, but…"), that turn is allowed, and the exception is logged.
  - `once` never blocks its own command.

## What it writes, and where

All of it is in the project you use it in. Nothing is written anywhere else, and nothing is kept in the plugin folder.

| Path | What | In git? |
|---|---|---|
| `.once/memory/<id>.md` | the memories, one file each: frontmatter (id, key, type, statement, why, source {who, when, session, quote}, applies_to, cites, status, expires_when, supersedes, violations, enforce, match…) plus a readable body | yes, commit it: the team shares it |
| `.once/history.log` | one line per change: created, superseded, expired (and why), needs_review, verified, reminded, blocked | yes |
| `.once/state/*.json` | session scratch: the pending decision, recent failure signatures, which rules were shown this session | no: `once` adds `.once/state/` to `.gitignore` |
| `CLAUDE.md` | only the block between `<!-- once:begin -->` and `<!-- once:end -->`; the rest of the file is yours and is never touched | yes |
| `.claude/rules/once-<folder>.md` | folder rules with `paths:` frontmatter; rebuilt from the store, and stale ones are deleted | yes |

Memories are plain Markdown. Read them with `once list`, `once show <id>`, or any editor. Change them through `once save` or `once retire`, not by hand: the compiled files are rebuilt from the store.

## Network and model calls

**None.** The plugin never opens a connection and never calls a model. Hooks are local `python3` (standard library only) behind an `sh` wrapper. Git is called locally, read-only: `config user.name`, `rev-parse`, `merge-base`, `tag`, `log`, and `hash-object`-equivalent hashing done in Python. You can check with `grep -rn "socket\|urllib\|http\|requests" solution/lib`: the only hits are regexes that *recognise* URLs in order to redact them.

## Secrets

A kept secret is the worst possible bug, so every write goes through `redact.py` (memory files twice: field by field, then over the final text).

- **Token shapes:** private key blocks, `sk-`/`sk-ant-`, GitHub (`ghp_`, `github_pat_`…), GitLab, npm, AWS key ids, Slack tokens and webhooks, Google API keys, Stripe, SendGrid, JWTs, Hugging Face, PyPI, and others.
- **Credentials in URLs:** a user name and password written before the host.
- **Authorization headers:** `Bearer …`, `Basic …`.
- **Secret-ish assignments:** `API_KEY=…`, `password: …`, `client_secret=…`, and any `UPPER_CASE=value` whose value isn't short and plain.
- **Secrets said in words:** "our staging key is X", "the db password was Y". The value is masked even when it's short.
- **High-entropy strings:** 24+ characters mixing letters and digits, and hex of 32+.

On top of that:

- **Never stored:** raw command output and the contents of `.env*` files. A failure keeps one redacted line, with home paths replaced by `~`.
- **Secrets said in chat:** if you say a secret, Claude is told to refer to it by name only. A `once save` command that still contains the value is **denied** before it runs. To know the value, the hook reads the session transcript at that moment and stores nothing.
- **State files:** they are redacted the same way.
- **Tests:** they check that no fake secret ever appears in anything once writes. The fakes are built at runtime, so the repo itself holds no secret-shaped string.

## Hooks and speed

Six events:
- `SessionStart`;
- `UserPromptSubmit`;
- `PreToolUse` on Edit, Write, MultiEdit, NotebookEdit and Bash;
- `PostToolUse` and `PostToolUseFailure` on Bash;
- `Stop`.

Each hook is one `python3 -s` process: **53–75 ms** measured with 60 memories stored (about 25 ms of that is starting Python). Any error is swallowed, and the hook exits 0. Set `ONCE_DEBUG=1` to see tracebacks.

## The `once` command

Claude calls it; you can too. The full path is given to Claude at session start (`<plugin>/scripts/once`).

```
once save --statement "..." --why "..." [--key K] [--paths G] [--keywords K] [--expires C] [--cites F]
          [--match-bash RE | --match-path G --match-content RE] [--enforce warn|block] [--replaces ID]
once list [--all]      once show <id>      once retire <id> --reason "..."
once verify <id>       once compile        once dismiss       once help
```

## Tests

```bash
sh solution/tests/run_tests.sh
```

62 tests pipe real hook JSON into `scripts/once-hook` on scratch git repos and check the output and every file written. They cover:

- all six jobs;
- casual phrasings and everyday prompts;
- harmless commands that must never be blocked;
- explicit exceptions, stale rules and learned lessons going stale;
- secrets said in chat;
- redaction of every token shape;
- garbage input, no `python3`, and hook speed.

Beyond the unit tests, I drove the plugin with real `claude -p` sessions on scratch projects:
- **a 9-session run:** one per job;
- **a 10-session run:** about 19 decisions said casually, some changed, two expired by a branch merge and a tag. Afterwards I checked that `CLAUDE.md` was short, with no duplicates or contradictions, and that every line had why, source and scope.

## Extensions

Beyond the six jobs:

- **Lessons straight from the hooks:** a command that keeps failing becomes an instruction without anyone typing it, and the hook writes it, not Claude (job 4).
- **Rules that know when they're stale:** blob-hash drift on cited files, gone paths and gone `package.json` scripts. Learned lessons cite the project's command files, so they retire themselves from blocking when the scripts change.
- **Exceptions:** an explicit "just this once" from you is honoured and logged instead of fighting you.
- **Secret guard on saves:** a save that copies a secret you said in chat is denied. The check reads the transcript and stores nothing.
- **Readable history:** `.once/history.log` explains every change (who replaced what, what expired and why, every reminder and block).

## Limits

- **Detection:** the decision spotting is pattern-based (no model calls), so it's a safety net; the standing instruction is what makes Claude save decisions in any wording.
- **Matchers:** they're deliberately conservative. Rewording a command (`rm -r -f dist`) isn't caught; a missed block was preferred over a wrong one.
- **Folder rules:** `.claude/rules/` files load when Claude touches a matching file, and only if the project's settings are loaded. The PreToolUse hook covers edits either way.
