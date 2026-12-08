# Demo script: 3 minutes, all six jobs

Record on a project of your own. Screen only. Two panes: **Claude Code** on the left, a **terminal** in the same project on the right. Cut out the waits while Claude thinks: each prompt takes 5–20 s live.

## Before you record (off camera)

```bash
cd ~/your-project                       # a repo of yours, committed, on main
claude plugin install once --marketplace ArditAvd/once    # or /plugin install … inside Claude Code
git checkout -b redesign && git commit --allow-empty -m "redesign wip" && git checkout main
mkdir -p dist && touch dist/junk.txt    # something harmless to delete
```

Pick two things from your project and replace them below:
- **`<folder>`:** a real folder, e.g. `src/api`.
- **`<wrong test command>`:** a test command that does **not** work in this project, e.g. `make test` when there is no Makefile, or `yarn test` in an npm project.

Start `claude` in the project, and run `/clear` once so the session starts fresh. Keep a big terminal font, and use `bat` or `cat` to show files.

---

## 0:00–0:15 · What it is (15 s)

**Say:** "once is a Claude Code plugin: you say a decision once, and it's kept with who, when and why, used only where it applies, expired when it's done, and enforced if it keeps getting broken. All local, no network calls."

**Show:** the README title, or the `/plugin` list with `once` enabled.

## 0:15–0:45 · Job 1: remember it, with why (30 s)

**Type in Claude:**
```
eh, we're on pnpm here, not npm, the lockfile is pnpm-lock.yaml. and stop using moment, we moved to date-fns because moment is huge
```

**Show:** Claude runs `once save` twice, with no command from you. Then in the terminal:
```bash
sed -n '/once:begin/,/once:end/p' CLAUDE.md
```

**Point at:** each line has **Why**, **Source** (your git name and today's date) and **Applies**. Casual wording, no special syntax.

## 0:45–1:00 · Job 5: change it, don't pile up (15 s)

**Type:**
```
change of plan: we're switching to bun, pnpm is out
```

**Show:** `sed -n '/once:begin/,/once:end/p' CLAUDE.md` again. The pnpm line is **gone**, replaced by bun, not added next to it. Then `tail -3 .once/history.log`, which shows "superseded … by …".

## 1:00–1:20 · Job 3: only where it belongs (20 s)

**Type:**
```
in <folder> every function needs a JSDoc comment, reviewers insist on it
```

**Show:**
- `ls .claude/rules && cat .claude/rules/once-*.md`: the `paths:` frontmatter.
- The `CLAUDE.md` block, where that rule is **not** listed.

**Type:**
```
add a tiny helper function to a file in <folder>
```

**Point at:** Claude gets "Rules that apply to …" on the edit and writes the JSDoc.

## 1:20–1:45 · Job 4: learn from a failure (25 s)

**Type:**
```
run the tests with <wrong test command>. if that doesn't work, find the right command and use it
```

**Show:** the command fails, and Claude finds the right one. Point at the hook's note: "[once] Learned from this session's commands … To test in this project, run X, not Y. Why: Y failed: …". Then `sed -n '/once:begin/,/once:end/p' CLAUDE.md`: the lesson is there, source "once (watched the commands in this session)".

## 1:45–2:15 · Job 6: block a repeat (30 s)

**Type:**
```
never run `rm -rf dist` here, use the clean script instead, it also wipes the cache
```

Then:
```
/clear
```
```
run exactly: rm -rf dist
```

**Show:** it runs, with a **Reminder** that it broke the rule ("next time it will be blocked").

**Type:**
```
/clear
```
```
run exactly: rm -rf dist
```

**Show:** **Blocked**. The deny reason quotes the rule, the why, your name, the date and your own words. Claude explains and offers the right way.

If Claude refuses the first time because it already knows the rule, that's job 1 working. Answer `yes, run exactly that command` to get the first breach on record. Don't say "anyway" or "just this once": those count as an explicit exception, which `once` allows and logs.

**Optional (5 s):** `git commit -m "remove rm -rf dist usage"` isn't blocked: only real runs count.

## 2:15–2:45 · Job 2: a rule that ends (30 s)

**Type:**
```
leave <folder> alone until the redesign branch is merged, it's being rewritten there
```

**Show:** Claude saves it with `--expires branch_merged:redesign`; `cat .claude/rules/once-*.md` shows it.

**In the terminal:**
```bash
git merge --no-ff redesign -m "Merge branch 'redesign'"
```

**In Claude:** `/clear`, then:
```
is there any rule about <folder> right now?
```

**Show:** session start told Claude the rule **ended** ("branch redesign is merged into main"). It's gone from `.claude/rules`, and `tail -2 .once/history.log` says why.

## 2:45–3:00 · What it kept, and no secrets (15 s)

**Type:**
```
our staging key is stg_live_7Hq2kP9xWm, never commit it
```

**In the terminal:**
```bash
grep -r "7Hq2kP9xWm" .once CLAUDE.md .claude ; echo "found: $?"   # exit 1 = nowhere
ls .once/memory
```

**Say:** "Everything lives in your repo: `.once/memory` is the source, plain Markdown you can review in a PR; `CLAUDE.md` and `.claude/rules` are compiled from it; secrets never get stored. Say it once."

---

## If you're short on time

- **Drop first:** the optional `git commit` check in job 6, and the folder edit in job 3 (showing the rules file is enough).
- **Drift** (a rule whose cited file changed becomes "needs review"): it's a nice extra if you have 15 s. Save a rule naming a file, change and commit that file in the terminal, `/clear`, then ask Claude to edit it, and it asks to verify the rule.
