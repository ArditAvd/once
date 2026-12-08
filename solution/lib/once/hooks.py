"""Hook handlers. Each one reads the hook JSON from stdin and prints at most one JSON object.
Any exception is swallowed by main.py: a hook never breaks a session."""
from __future__ import annotations

import json
import os
import sys

from . import compile as C
from . import detect as D
from . import match as M
from . import redact as R
from . import store as S
from . import util

ONCE_CMD = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts", "once")
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")

STANDING = (
    "[once] This project keeps a memory with the `once` plugin. The `once` command is: \"%s\" "
    "(below, `once` means that path). When the user states a decision, rule, convention or preference, "
    "or corrects you (\"no, we use X\"), save it right away with `once save` (run `once help` for the options). "
    "Give --statement (one imperative sentence), --why (if they gave no reason, save with \"reason not given\" "
    "and ask once; when they answer, save the same statement again with the reason), --quote with their words, "
    "a short --key naming the subject (e.g. package-manager), and where it applies: --paths \"src/api/**\" "
    "for a folder, --keywords only for a rule that matters for certain tasks (e.g. deploy); leave both out "
    "for a repo-wide rule. When the user changes an earlier rule, save the new one with the same --key or "
    "--replaces <id> (ids are shown as `[id]`), so the old one is replaced, never kept next to it. "
    "Who and when are filled in for you. Saved rules show up in CLAUDE.md and .claude/rules/once-*.md: "
    "never edit those parts by hand."
)


def standing():
    return STANDING % ONCE_CMD


def _emit(event, context=None, **extra):
    out = dict(extra)
    if context:
        out["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": context}
    if out:
        sys.stdout.write(json.dumps(out))


def _session(data):
    return (data.get("session_id") or "")[:8]


def _live(root):
    return [m for m in S.load_all(root) if m["status"] in C.LIVE]


def _not_yet_shown(root, data, ids):
    """Each rule is added once per session (the state resets at SessionStart, compaction included)."""
    if not ids:
        return []
    st = S.state_get(root, "injected", {}) or {}
    if st.get("session") != _session(data):
        st = {"session": _session(data), "ids": []}
    fresh = [i for i in ids if i not in st["ids"]]
    if fresh:
        st["ids"] = st["ids"] + fresh
        S.state_put(root, "injected", st)
    return fresh


# ---------- SessionStart ----------

def session_start(root, data):
    S.ensure_store(root)
    S.state_put(root, "session", {"id": data.get("session_id", ""), "started": util.now_iso()})
    S.state_put(root, "injected", {"session": _session(data), "ids": []})
    S.state_put(root, "pending", {})
    C.compile_all(root)
    _emit("SessionStart", standing())


# ---------- UserPromptSubmit: capture decisions (job 1) and add task rules (job 3) ----------

def user_prompt(root, data):
    prompt = data.get("prompt") or ""
    parts = []

    kind = D.classify(prompt)
    if kind:
        quote = R.redact(" ".join(prompt.split()))[:300]
        S.state_put(root, "pending", {"session": _session(data), "kind": kind, "quote": quote, "at": util.now_iso()})
        if kind == "correction":
            parts.append(
                "[once] This looks like a correction: the user is telling you how this project really works. If it is a "
                "lasting fact about the project (not a one-off), save it as a lesson: `once save --type lesson "
                "--statement \"...\" --why \"...\" --quote \"...\" --key <subject>`, with --paths if it is about "
                "one folder. If an earlier memory said otherwise, use the same --key or --replaces <id>. "
                "If it is not lasting, run `once dismiss`."
            )
        else:
            parts.append(
                "[once] The user seems to state a decision or rule. Save it with `once save` before you finish "
                "this turn: who and when are filled in; give --statement, --why (or \"reason not given\" and ask "
                "once), --quote, --key, and --paths/--keywords if it only applies somewhere. If it has an end "
                "condition (\"until X is merged\", a date, a version), add --expires. If it changes an earlier "
                "rule, use the same --key or --replaces <id>. If it is not a lasting decision, run `once dismiss`."
            )

    hits = [m for m in _live(root)
            if C.is_task_only(m) and D.keyword_hits(prompt, m["applies_to"]["keywords"])]
    fresh = set(_not_yet_shown(root, data, [m["id"] for m in hits]))
    hits = [m for m in hits if m["id"] in fresh]
    if hits:
        parts.append("[once] Rules for this task:\n" + "\n".join(C.line(m) for m in hits))

    if parts:
        _emit("UserPromptSubmit", "\n\n".join(parts))


# ---------- PreToolUse: rules for the file being edited (job 3) ----------

def _edit_path(data):
    ti = data.get("tool_input") or {}
    return ti.get("file_path") or ti.get("notebook_path") or ti.get("path")


def pre_tool(root, data):
    tool = data.get("tool_name") or ""
    parts = []
    if tool in EDIT_TOOLS:
        relp = M.rel(root, _edit_path(data))
        if relp:
            hits = [m for m in _live(root) if M.applies_to_path(m, relp, C.scoped_paths(m))]
            fresh = set(_not_yet_shown(root, data, [m["id"] for m in hits]))
            hits = [m for m in hits if m["id"] in fresh]
            if hits:
                parts.append("[once] Rules that apply to %s:\n%s" % (relp, "\n".join(C.line(m) for m in hits)))
    if parts:
        _emit("PreToolUse", "\n\n".join(parts))


# ---------- Stop: safety net for a decision spotted but not saved (job 1) ----------

def stop(root, data):
    if data.get("stop_hook_active"):
        return
    p = S.state_get(root, "pending", {}) or {}
    if not p or p.get("session") != _session(data):
        return
    S.state_put(root, "pending", {})  # block at most once per spotted message
    what = "correction" if p.get("kind") == "correction" else "decision"
    sys.stdout.write(json.dumps({
        "decision": "block",
        "reason": (
            "[once] The user's last message looked like a %s that was not saved: \"%s\". If it is a lasting "
            "rule or fact about this project, save it now with `once save` (who, when, why, where it applies). "
            "If it is not, run `once dismiss` or simply finish." % (what, p.get("quote", "")[:200])
        ),
    }))


HANDLERS = {
    "SessionStart": session_start,
    "UserPromptSubmit": user_prompt,
    "PreToolUse": pre_tool,
    "Stop": stop,
}


def run(event):
    raw = sys.stdin.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        data = {}
    fn = HANDLERS.get(event)
    if not fn:
        return
    root = util.project_root(data.get("cwd"))
    fn(root, data)
