"""Job 6: rule matchers. A memory may carry match = {bash: regex} or {path: glob, content: regex}.
First breach: allow and remind. From the second breach on (or at once for enforce: block): deny."""
from __future__ import annotations

import re

from . import match as M
from . import store as S

# Our own CLI must never be blocked by a rule's matcher (saving "never use npm" mentions npm).
_OWN_CMD = re.compile(r"scripts/once[\"']?\s|(^|[\s;&|])once\s+(save|retire|verify|dismiss|list|show|compile|help|status|tidy)\b")


def _edit_texts(tool, ti):
    if tool == "Write":
        return [ti.get("content") or ""]
    if tool == "Edit":
        return [ti.get("new_string") or ""]
    if tool == "MultiEdit":
        return [e.get("new_string") or "" for e in (ti.get("edits") or [])]
    if tool == "NotebookEdit":
        return [ti.get("new_source") or ""]
    return []


def breaches(mems, tool, ti, relpath):
    """Live memories whose matcher this tool call breaks."""
    out = []
    for m in mems:
        mt = m.get("match") or {}
        if m["enforce"] == "off" or not mt:
            continue
        if tool == "Bash":
            rx = M.py_regex(mt.get("bash"))
            cmd = ti.get("command") or ""
            if rx and not _OWN_CMD.search(cmd) and rx.search(cmd):
                out.append(m)
        elif tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            if not (mt.get("path") or mt.get("content")) or relpath is None:
                continue
            if mt.get("path") and not M.glob_match(mt["path"], relpath):
                continue
            if mt.get("content"):
                rx = M.py_regex(mt["content"])
                if not rx or not any(rx.search(t) for t in _edit_texts(tool, ti)):
                    continue
            out.append(m)
    return out


def rule_text(m):
    return "%s Why: %s. Source: %s. Applies: %s. `[%s]`" % (
        m["statement"].rstrip(".") + ".", (m["why"] or "reason not given").rstrip("."),
        S.source_text(m, with_quote=True), S.where_text(m), m["id"])


def check(root, mems, tool, ti, relpath):
    """Count breaches. Returns (deny_reason or None, reminder or None)."""
    denied, reminded = [], []
    for m in breaches(mems, tool, ti, relpath):
        prior = m["violations"]
        m["violations"] = prior + 1
        S.save(root, m)
        if m["enforce"] == "block" or prior >= 1:
            denied.append(m)
            S.history(root, "blocked breach #%d of %s: %s" % (m["violations"], m["id"], tool))
        else:
            reminded.append(m)
            S.history(root, "reminded on breach #1 of %s: %s" % (m["id"], tool))
    deny = None
    if denied:
        deny = (
            "[once] Blocked: this breaks a project rule that has been broken before.\n"
            + "\n".join("Rule (breach #%d): %s" % (m["violations"], rule_text(m)) for m in denied)
            + "\nDo it the way the rule says instead. If the user explicitly wants an exception or a change, "
            "ask them; then change the rule with `once save ... --replaces <id>` or drop it with `once retire <id>`."
        )
    remind = None
    if reminded:
        remind = (
            "[once] Reminder: this action breaks a project rule (first time, so it is allowed; next time it "
            "will be blocked). Undo or redo it the way the rule says unless the user asked for this:\n"
            + "\n".join("- " + rule_text(m) for m in reminded)
        )
    return deny, remind


_NEVER_CMD = re.compile(
    r"\b(?:never|don'?t|do not|no|avoid|stop)\s+(?:ever\s+)?(?:run(?:ning)?|use|using|call(?:ing)?|invoke|type|do)?\s*`([^`]{2,80})`",
    re.I)


def derive_bash_matcher(statement):
    """'Never run `git push --force`' -> a regex for that command. None if no backticked command."""
    m = _NEVER_CMD.search(statement or "")
    if not m:
        return None
    cmd = " ".join(m.group(1).split())
    if "/" in cmd.split(" ")[0] and "." in cmd.split(" ")[0]:
        return None  # a file path, not a command
    from .learn import command_matcher
    return command_matcher(cmd)
