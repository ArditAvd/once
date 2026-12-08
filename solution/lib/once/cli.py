"""`once`: the command Claude (or a person) uses to save and manage memories."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

from . import compile as C
from . import store as S
from . import enforce as E
from . import expiry as X
from . import match as M
from . import util

HELP = r"""once: say it once. A project memory for Claude Code.

  once save --statement "..." --why "..." [options]   save or update a memory
  once list [--all]                                    list memories (live ones unless --all)
  once show <id>                                       print one memory
  once retire <id> [--reason "..."]                    mark a memory expired
  once verify <id>                                     a needs-review memory is still right
  once compile                                         rebuild CLAUDE.md block and .claude/rules/once-*.md
  once dismiss                                         the last message held no lasting decision

save options:
  --type decision|rule|lesson|incident|playbook|map    (default: rule)
  --title "short title"          --statement "what to do, one sentence"
  --why "the reason"             --quote "the user's words"
  --who NAME (default: git user.name)    --when YYYY-MM-DD (default: today)
  --paths "src/api/**,lib/*.py"  folders/files it applies to (leave out for the whole repo)
  --keywords "deploy,release"    only for task-specific rules (leave out for repo-wide rules)
  --tools "Bash"
  --cites "path/to/file"         files the rule is about (used to notice drift)
  --expires "branch_merged:redesign" | "tag:v2.0" | "file_exists:P" | "file_absent:P" |
            "dep:react>=19" | "date:2027-01-31"   (repeatable)
  --match-bash REGEX             command that breaks this rule (Python regex)
  --match-path GLOB --match-content REGEX   edit that breaks this rule
  --enforce off|warn|block       warn: remind, then block from the second breach (default when a matcher is set)
  --key KEY                      short stable subject, e.g. package-manager; saving the same key again
                                 replaces the old memory
  --replaces ID                  this changes an earlier memory (ids are shown as `[id]` in CLAUDE.md)
Regexes are Python syntax (\s, \b). A plain command (--match-bash "npm" or "git push --force") is matched
only where it runs as a command, never inside quotes, grep or echo.
Saving the same statement again updates it (e.g. to add the reason later); a changed rule on the same
subject replaces the old one, so never leave two contradicting rules.
"""


def _csv(vals):
    out = []
    for v in vals or []:
        out += [x.strip() for x in v.split(",") if x.strip()]
    return out


def _save_parser():
    p = argparse.ArgumentParser(prog="once save", add_help=False)
    p.add_argument("--type", default="rule")
    p.add_argument("--title", default="")
    p.add_argument("--statement", default="")
    p.add_argument("--why", default="")
    p.add_argument("--quote", default="")
    p.add_argument("--who", default="")
    p.add_argument("--when", default="")
    p.add_argument("--paths", action="append")
    p.add_argument("--keywords", action="append")
    p.add_argument("--tools", action="append")
    p.add_argument("--cites", action="append")
    p.add_argument("--expires", action="append")
    p.add_argument("--match-bash", default="")
    p.add_argument("--match-path", default="")
    p.add_argument("--match-content", default="")
    p.add_argument("--enforce", default="")
    p.add_argument("--key", default="")
    p.add_argument("--id", default="")
    p.add_argument("--replaces", action="append")
    return p


def build_memory(root, a):
    st = S.state_get(root, "session", {}) or {}
    m = S.blank()
    m["type"] = a.type if a.type in S.TYPES else "rule"
    m["statement"] = " ".join(a.statement.split())
    m["title"] = a.title or " ".join(m["statement"].split()[:8])
    m["why"] = a.why.strip() or "reason not given"
    m["source"] = {
        "who": a.who or util.who(root),
        "when": a.when or util.today(),
        "session": (st.get("id") or "")[:8],
        "quote": a.quote.strip()[:200],
    }
    m["applies_to"] = {"paths": _csv(a.paths), "keywords": _csv(a.keywords), "tools": _csv(a.tools)}
    cites = _csv(a.cites)
    for tok in re.findall(r"`([^`\s]+)`", m["statement"]):  # files named in the statement are cited too
        if "/" in tok or "." in tok:
            p = tok.strip("./") if tok.startswith("./") else tok
            if os.path.isfile(os.path.join(root, p)) and p not in cites:
                cites.append(p)
    m["cites"] = [{"path": p, "blob": ""} for p in cites]
    X.refresh_cites(root, m)
    for c in m["cites"]:
        if not c["blob"]:
            print("note: cited file %s does not exist (yet), so it is not watched for drift" % c["path"])
    m["expires_when"] = [e.strip() for e in (a.expires or []) if e.strip()]
    match = {}
    if not (a.match_bash or a.match_path or a.match_content) and m["type"] in ("rule", "decision"):
        derived = E.derive_bash_matcher(m["statement"])  # "Never run `git push --force`"
        if derived:
            a.match_bash = derived
    if a.match_bash:
        match["bash"] = E.bash_matcher_from_user(a.match_bash)
    if a.match_path:
        match["path"] = a.match_path
    if a.match_content:
        match["content"] = a.match_content
    m["match"] = match
    m["enforce"] = a.enforce or ("warn" if match else "off")
    m["key"] = a.key
    m["id"] = a.id
    return m


def cmd_save(root, argv):
    a, rest = _save_parser().parse_known_args(argv)
    if not a.statement.strip():
        print("once save: --statement is required", file=sys.stderr)
        return 2
    for flag, rx in (("--match-bash", a.match_bash), ("--match-content", a.match_content)):
        if rx and M.py_regex(rx) is None:
            print("once save: %s is not a valid Python regex: %r" % (flag, rx), file=sys.stderr)
            return 2
    bad = [e for e in (a.expires or []) if e.strip() and not X.valid(e)]
    if bad:
        print("once save: unknown --expires %r. Use branch_merged:NAME, tag:NAME, version:>=X, file_exists:P, "
              "file_absent:P, dep:NAME>=X, dep:!NAME or date:YYYY-MM-DD" % bad[0], file=sys.stderr)
        return 2
    m, action, suggestions = S.upsert(root, build_memory(root, a), _csv(a.replaces))
    S.state_put(root, "pending", {})  # the decision this turn spotted is now saved
    changed = C.compile_all(root)
    print("%s %s (%s): %s" % ("saved" if action == "created" else action.split()[0], m["id"], m["type"], m["statement"]))
    if action.startswith("superseded"):
        print("  replaces: %s (marked superseded; it no longer shows anywhere)" % action.split(" ", 1)[1])
    print("  why: %s | source: %s | applies: %s" % (m["why"], S.source_text(m), S.where_text(m)))
    if m["match"]:
        print("  enforced (%s): %s" % (m["enforce"], json.dumps(m["match"])))
    if m["expires_when"]:
        print("  ends when: " + ", ".join(m["expires_when"]))
    if C.is_task_only(m):
        print("  task rule: added to the conversation only when a prompt mentions " + ", ".join(m["applies_to"]["keywords"]))
    if changed:
        print("  updated: " + ", ".join(changed))
    for o in suggestions[:3]:
        print("  similar: %s: %s" % (o["id"], o["statement"][:90]))
    if suggestions:
        print("  If this replaces one of those, run the same save again with --replaces <id>.")
    return 0


def cmd_verify(root, argv):
    if not argv:
        print("once verify <id>", file=sys.stderr)
        return 2
    m = S.get(root, argv[0])
    if not m:
        print("no memory %s" % argv[0], file=sys.stderr)
        return 1
    X.refresh_cites(root, m)
    if m["status"] == "needs_review":
        m["status"], m["status_reason"] = "active", ""
    S.save(root, m)
    S.history(root, "verified %s" % m["id"])
    C.compile_all(root)
    print("verified %s: still right, cited files re-hashed" % m["id"])
    return 0


def cmd_dismiss(root, argv):
    S.state_put(root, "pending", {})
    print("ok: nothing to save from that message")
    return 0


def cmd_list(root, argv):
    show_all = "--all" in argv
    mems = S.load_all(root)
    n = 0
    for m in mems:
        if not show_all and m["status"] not in C.LIVE:
            continue
        n += 1
        print("%-34s %-9s %-12s %s" % (m["id"], m["type"], m["status"], m["statement"][:80]))
        print("%-34s why: %s | %s | applies: %s" % ("", m["why"][:60], S.source_text(m), S.where_text(m)))
    if not n:
        print("no memories yet" if not mems else "no live memories (use --all)")
    return 0


def cmd_show(root, argv):
    if not argv:
        print("once show <id>", file=sys.stderr)
        return 2
    m = S.get(root, argv[0])
    if not m:
        print("no memory %s" % argv[0], file=sys.stderr)
        return 1
    print(S.render(m))
    return 0


def cmd_retire(root, argv):
    p = argparse.ArgumentParser(prog="once retire", add_help=False)
    p.add_argument("id")
    p.add_argument("--reason", default="retired by request")
    a, _ = p.parse_known_args(argv)
    m = S.get(root, a.id)
    if not m:
        print("no memory %s" % a.id, file=sys.stderr)
        return 1
    m["status"] = "expired"
    m["status_reason"] = a.reason
    S.save(root, m)
    S.history(root, "expired %s: %s" % (m["id"], a.reason))
    C.compile_all(root)
    print("retired %s: %s" % (m["id"], a.reason))
    return 0


def cmd_compile(root, argv):
    changed = C.compile_all(root)
    print("updated: " + ", ".join(changed) if changed else "up to date")
    return 0


def main(argv):
    if not argv or argv[0] in ("help", "-h", "--help"):
        print(HELP)
        return 0
    root = util.project_root()
    cmds = {"verify": cmd_verify, "dismiss": cmd_dismiss, "save": cmd_save, "list": cmd_list, "show": cmd_show, "retire": cmd_retire, "compile": cmd_compile}
    fn = cmds.get(argv[0])
    if not fn:
        print("once: unknown command %r\n" % argv[0], file=sys.stderr)
        print(HELP)
        return 2
    return fn(root, argv[1:])
