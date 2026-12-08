"""Compile the store into what Claude Code loads natively.

- CLAUDE.md: one managed block between markers, rebuilt each time (never appended to), global rules
  only, at most BLOCK_BUDGET lines.
- .claude/rules/once-<slug>.md: one file per path scope, with `paths:` frontmatter.

Every compiled line carries its why, its source and where it applies, inline.
"""
from __future__ import annotations

import os
import re

from . import store as S
from . import util

BEGIN = "<!-- once:begin -->"
END = "<!-- once:end -->"
BLOCK_BUDGET = 40  # total lines of the block, markers included
GLOBAL_GLOBS = {"", "**", "**/*", "*", "./**", "/**"}
TYPE_ORDER = {"decision": 0, "rule": 1, "playbook": 2, "map": 3, "lesson": 4, "incident": 5}
LIVE = ("active", "needs_review")


def is_global(m):
    """Applies everywhere: no folder and no task keywords. Only these go in CLAUDE.md."""
    return not scoped_paths(m) and not m["applies_to"]["keywords"]


def is_task_only(m):
    """Applies to certain tasks only: kept out of every compiled file, injected when a prompt matches."""
    return not scoped_paths(m) and bool(m["applies_to"]["keywords"])


def scoped_paths(m):
    return [p for p in m["applies_to"]["paths"] if p.strip() not in GLOBAL_GLOBS]


def _sentence(s):
    s = " ".join((s or "").split())
    if s and s[-1] not in ".!?":
        s += "."
    return s


def line(m, where=None):
    """One compiled line: statement, why, source, where, id."""
    why = (m["why"] or "reason not given").strip().rstrip(".")
    where = where or S.where_text(m)
    out = "- %s Why: %s. Source: %s. Applies: %s." % (_sentence(m["statement"]), why, S.source_text(m), where)
    if m["status"] == "needs_review":
        out += " **Needs review:** %s." % ((m["status_reason"] or "cited code changed").rstrip("."))
    return out + " `[%s]`" % m["id"]


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _dedupe(mems):
    seen, out = set(), []
    for m in mems:
        k = _norm(m["statement"])
        if k in seen:
            continue
        seen.add(k)
        out.append(m)
    return out


def _order(mems):
    return sorted(mems, key=lambda m: (TYPE_ORDER.get(m["type"], 9), m["created"] or "", m["id"]))


def build_block(mems):
    items = _order(_dedupe([m for m in mems if m["status"] in LIVE and is_global(m)]))
    if not items:
        return None
    head = [
        BEGIN,
        "## Project memory (kept by the `once` plugin)",
        "Rules agreed in this project. Each says why, who said it and when, and where it applies. "
        "Folder rules live in `.claude/rules/once-*.md`; task rules are added when a task needs them. "
        "Change them with `once save` / `once retire <id>`, not by hand: this block is rebuilt from `.once/memory/`.",
        "",
    ]
    room = BLOCK_BUDGET - len(head) - 1  # minus END
    body = [line(m) for m in items]
    if len(body) > room:
        hidden = len(body) - (room - 1)
        body = body[: room - 1] + ["- ...and %d more in `.once/memory/` (run `once list`)." % hidden]
    return "\n".join(head + body + [END])


def apply_block(text, block):
    """Replace the managed block in CLAUDE.md text (or remove it when block is None)."""
    text = text or ""
    pat = re.compile(re.escape(BEGIN) + r"[\s\S]*?" + re.escape(END) + r"\n?")
    if pat.search(text):
        if block is None:
            new = pat.sub("", text)
            return re.sub(r"\n{3,}$", "\n", new)
        return pat.sub(lambda _m: block + "\n", text, count=1)
    if block is None:
        return text
    if text and not text.endswith("\n"):
        text += "\n"
    return text + ("\n" if text else "") + block + "\n"


def _rule_slug(paths, used):
    base = util.slug(re.sub(r"[*{}\[\]?]", "", paths[0]).replace("/", "-"), 40) or "scoped"
    s, i = base, 2
    while s in used:
        s, i = "%s-%d" % (base, i), i + 1
    used.add(s)
    return s


def build_rules(mems):
    """Return {filename: content} for .claude/rules/once-*.md."""
    groups = {}
    for m in _order(_dedupe([m for m in mems if m["status"] in LIVE])):
        ps = scoped_paths(m)
        if not ps:
            continue
        groups.setdefault(tuple(sorted(set(ps))), []).append(m)
    out, used = {}, set()
    for paths in sorted(groups):
        name = "once-%s.md" % _rule_slug(list(paths), used)
        where = ", ".join(paths)
        lines = ["---", "paths:"] + ['  - "%s"' % p.replace('"', '\\"') for p in paths] + ["---", ""]
        lines += [
            "# Rules for %s (kept by the `once` plugin)" % where,
            "<!-- Generated from .once/memory/; change with `once save` / `once retire <id>`. -->",
            "",
        ]
        lines += [line(m, where) for m in groups[paths]]
        out[name] = "\n".join(lines) + "\n"
    return out


def compile_all(root, mems=None):
    """Rebuild CLAUDE.md's block and .claude/rules/once-*.md. Only writes files that change.
    Returns a list of the paths written or removed."""
    mems = S.load_all(root) if mems is None else mems
    changed = []

    cpath = os.path.join(root, "CLAUDE.md")
    cur = util.read_text(cpath)
    block = build_block(mems)
    if cur is not None or block is not None:
        new = apply_block(cur, block)
        if new != (cur or ""):
            util.write_atomic(cpath, new)
            changed.append("CLAUDE.md")

    rdir = os.path.join(root, ".claude", "rules")
    want = build_rules(mems)
    try:
        have = [n for n in os.listdir(rdir) if n.startswith("once-") and n.endswith(".md")]
    except OSError:
        have = []
    for n in have:
        if n not in want:
            os.unlink(os.path.join(rdir, n))
            changed.append(".claude/rules/" + n + " (removed)")
    for n, content in want.items():
        p = os.path.join(rdir, n)
        if util.read_text(p) != content:
            util.write_atomic(p, content)
            changed.append(".claude/rules/" + n)
    return changed
