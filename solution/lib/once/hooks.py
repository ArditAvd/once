"""Hook handlers. Each one reads the hook JSON from stdin and prints at most one JSON object.
Any exception is swallowed by main.py: a hook never breaks a session."""
from __future__ import annotations

import json
import os
import sys

from . import compile as C
from . import store as S
from . import util

ONCE_CMD = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts", "once")

STANDING = (
    "[once] This project keeps a memory with the `once` plugin. The `once` command is: \"%s\" "
    "(below, `once` means that path). When the user states a decision, rule, "
    "convention or preference, or corrects you (\"no, we use X\"), save it right away with `once save` "
    "(run `once help` for the options). Give --why (if they gave no reason, ask once; otherwise "
    "write \"reason not given\"), --quote with their words, and where it applies: --paths "src/api/**" for a folder, --keywords only for a rule that "
    "matters for certain tasks (e.g. deploy); leave both out for a repo-wide rule. Who and when are filled in for you. Saved rules show up in "
    "CLAUDE.md and .claude/rules/once-*.md: never edit those parts by hand."
)


def standing():
    return STANDING % ONCE_CMD


def _emit(event, context=None, **extra):
    out = dict(extra)
    if context:
        out["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": context}
    if out:
        sys.stdout.write(json.dumps(out))


def session_start(root, data):
    S.ensure_store(root)
    S.state_put(root, "session", {"id": data.get("session_id", ""), "started": util.now_iso()})
    C.compile_all(root)
    _emit("SessionStart", standing())


HANDLERS = {
    "SessionStart": session_start,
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
