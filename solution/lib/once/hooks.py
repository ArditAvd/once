"""Hook handlers. Each one reads the hook JSON from stdin and prints at most one JSON object.
Any exception is swallowed by main.py: a hook never breaks a session."""
from __future__ import annotations

import json
import os
import re
import sys

from . import compile as C
from . import detect as D
from . import enforce as E
from . import expiry as X
from . import learn as L
from . import match as M
from . import redact as R
from . import store as S
from . import util

ONCE_CMD = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts", "once")
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
# "do it anyway", "just this once", "I know the rule, but", "override the rule", "make an exception"
OVERRIDE = re.compile(
    r"\b(?:anyway|anyways|regardless|just this (?:once|time)|this one time|make an exception|exception to|"
    r"override|ignore the (?:rule|once)|despite the rule|i know (?:the|it'?s a|about the) rule|"
    r"(?:the )?rule doesn'?t apply|i'?m sure|i really want|yes,? (?:do|run) it)\b", re.I)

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
    "If the rule forbids a command or touching some files, add a matcher so once can enforce it: "
    "--match-bash REGEX (Python regex) for a command, or --match-path GLOB [--match-content REGEX] for edits. "
    "If it holds only until something happens (\"until the redesign is merged\", a version, a date), add "
    "--expires (e.g. branch_merged:redesign, tag:v2*, date:2027-01-31). Name the files it is about with --cites "
    "so once notices when they change. "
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
    expired, flagged = X.run(root)
    C.compile_all(root)
    parts = [standing()]
    if expired:
        parts.append("[once] These rules ended since the last session and were removed from CLAUDE.md and "
                     ".claude/rules (history in .once/history.log):\n" + "\n".join(
                         "- %s (%s) `[%s]`" % (m["statement"], m["status_reason"], m["id"]) for m in expired))
    review = flagged + [m for m in S.load_all(root) if m["status"] == "needs_review" and m not in flagged]
    if review:
        parts.append("[once] These memories may be stale because the code moved. When you next work on that "
                     "code, check each one: still right -> `once verify <id>`; changed -> `once save ... "
                     "--replaces <id>`; no longer true -> `once retire <id> --reason \"...\"`.\n" + "\n".join(
                         "- %s (%s) `[%s]`" % (m["statement"], m["status_reason"], m["id"]) for m in review[:10]))
    _emit("SessionStart", "\n\n".join(parts))


# ---------- UserPromptSubmit: capture decisions (job 1) and add task rules (job 3) ----------

def user_prompt(root, data):
    prompt = data.get("prompt") or ""
    parts = []

    # job 6: the user explicitly asks for an exception to a rule -> no deny this turn
    S.state_put(root, "prompt", {"session": _session(data), "override": bool(OVERRIDE.search(prompt))})

    said = R.said_secrets(prompt)
    if said:
        parts.append("[once] The user's message contains a secret value. Never copy it into `once save` "
                     "(statement, why, quote) or into any file: refer to it by name (e.g. \"the staging key\"). "
                     "once redacts what it stores, and blocks a save that holds the value.")

    kind = D.classify(prompt)
    if kind == "maybe":
        parts.append("[once] If this message sets a lasting rule for the project (not just for this task), save it "
                     "with `once save` (see the instruction from session start). If it is only for this task, ignore this.")
    elif kind:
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
                "rule, use the same --key or --replaces <id>. If it forbids a command or an edit, add "
                "--match-bash or --match-path/--match-content. If it is not a lasting decision, run `once dismiss`."
            )
        conds = X.until_conditions(prompt)
        if conds:
            parts.append("[once] It holds only until something happens. Save it with "
                         + " ".join('--expires "%s"' % c for c in conds)
                         + " (adjust the name if the branch/tag is called differently).")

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


ONCE_RE = re.compile(r"scripts/once[\"']?\s|(?:^|[\s;&|])once\s+save\b")


def _said_in_session(data, max_bytes=262144):
    """Secret values the user said in this session's recent messages (read from the transcript tail;
    nothing is stored)."""
    path = data.get("transcript_path") or ""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            raw = f.read().decode("utf-8", "replace")
    except (OSError, TypeError):
        return []
    found = []
    for line in raw.splitlines():
        if '"user"' not in line:
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        msg = ev.get("message") or {}
        if ev.get("type") != "user" and msg.get("role") != "user":
            continue
        content = msg.get("content")
        texts = [content] if isinstance(content, str) else [
            c.get("text", "") for c in (content or []) if isinstance(c, dict) and c.get("type") == "text"]
        for t in texts:
            for v in R.said_secrets(t):
                if v not in found:
                    found.append(v)
    return found


def pre_tool(root, data):
    tool = data.get("tool_name") or ""
    ti = data.get("tool_input") or {}
    parts = []
    live = _live(root)
    relp = M.rel(root, _edit_path(data)) if tool in EDIT_TOOLS else None

    # never store a secret the user said in chat: a `once save` that copies one is stopped
    if tool == "Bash" and ONCE_RE.search(ti.get("command") or ""):
        leaked = [v for v in _said_in_session(data) if re.search(r"(?<![\w-])" + re.escape(v) + r"(?![\w-])",
                                                                   ti.get("command") or "")]
        if leaked:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason":
                "[once] This save would store a secret value the user said in chat. Run it again without the "
                "value: refer to it by name (e.g. \"the staging key\"), in the statement, why and quote."}}))
            return

    # job 6: matchers. Deny from the second breach (or at once for enforce: block).
    if tool == "Bash" or tool in EDIT_TOOLS:
        p = S.state_get(root, "prompt", {}) or {}
        override = bool(p.get("override")) and p.get("session") == _session(data)
        deny, remind = E.check(root, live, tool, ti, relp, override)
        if deny:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": deny}}))
            return
        if remind:
            parts.append(remind)

    if tool in EDIT_TOOLS:
        if relp:
            # job 2: memories about this code that may be stale
            stale = [m for m in live if m["status"] == "needs_review" and (
                any(c.get("path") == relp for c in m["cites"]) or M.applies_to_path(m, relp, C.scoped_paths(m)))]
            fresh_ids = set(_not_yet_shown(root, data, ["review:" + m["id"] for m in stale]))
            stale = [m for m in stale if "review:" + m["id"] in fresh_ids]
            if stale:
                parts.append("[once] You are editing code that these memories are about, and they may be stale: "
                             "check them now. Still right -> `once verify <id>`; changed -> `once save ... "
                             "--replaces <id>`; no longer true -> `once retire <id> --reason \"...\"`.\n" + "\n".join(
                                 "- %s (%s) `[%s]`" % (m["statement"], m["status_reason"], m["id"]) for m in stale))
            hits = [m for m in live if M.applies_to_path(m, relp, C.scoped_paths(m))]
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


# ---------- PostToolUse / PostToolUseFailure on Bash: learn from failures (job 4) ----------

def _lesson_note(m):
    return ("[once] Learned from this session's commands and saved as a lesson (it is in CLAUDE.md now): "
            "%s Why: %s. If this is wrong, run `once retire %s`." % (m["statement"], m["why"], m["id"]))


def post_tool(root, data):
    if data.get("tool_name") != "Bash":
        return
    m = L.record_success(root, (data.get("tool_input") or {}).get("command") or "", data.get("session_id"))
    if m:
        C.compile_all(root)
        _emit("PostToolUse", _lesson_note(m))


def post_tool_failure(root, data):
    if data.get("tool_name") != "Bash" or data.get("is_interrupt"):
        return
    m = L.record_failure(root, (data.get("tool_input") or {}).get("command") or "", data.get("error") or "",
                         data.get("session_id"))
    if m:
        C.compile_all(root)
        _emit("PostToolUseFailure", _lesson_note(m))


HANDLERS = {
    "PostToolUse": post_tool,
    "PostToolUseFailure": post_tool_failure,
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
