"""The source-of-truth store: .once/memory/<id>.md, one memory per file.

File format: a frontmatter block, then a Markdown body written for people to read.
Each frontmatter line is `key: <JSON value>`, which is also valid YAML, so any YAML reader can parse it
and we need only the stdlib json module. The body is rebuilt from the frontmatter on every save.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

from . import redact as R
from . import util

TYPES = ("decision", "rule", "lesson", "incident", "playbook", "map")
STATUSES = ("active", "needs_review", "expired", "superseded")
ENFORCE = ("off", "warn", "block")

# Field order in the file, with defaults.
FIELDS = [
    ("id", ""),
    ("key", ""),
    ("type", "rule"),
    ("title", ""),
    ("statement", ""),
    ("why", ""),
    ("source", {}),         # who, when, session, quote
    ("applies_to", {}),     # paths, keywords, tools
    ("cites", []),          # [{path, blob}]
    ("status", "active"),
    ("expires_when", []),   # ["branch_merged:x", "date:2027-01-01", ...]
    ("supersedes", []),
    ("superseded_by", ""),
    ("violations", 0),
    ("enforce", "off"),
    ("match", {}),          # {bash: regex} or {path: glob, content: regex}
    ("created", ""),
    ("updated", ""),
    ("verified", ""),
    ("status_reason", ""),
]
FIELD_NAMES = [f for f, _ in FIELDS]


def store_dir(root):
    return os.path.join(root, ".once")


def mem_dir(root):
    return os.path.join(root, ".once", "memory")


def state_dir(root):
    return os.path.join(root, ".once", "state")


def blank():
    return {k: (json.loads(json.dumps(v))) for k, v in FIELDS}


def normalize(m):
    """Fill defaults and fix types so the rest of the code can trust the shape."""
    out = blank()
    for k, v in (m or {}).items():
        if k in out:
            out[k] = v
    if out["type"] not in TYPES:
        out["type"] = "rule"
    if out["status"] not in STATUSES:
        out["status"] = "active"
    if out["enforce"] not in ENFORCE:
        out["enforce"] = "off"
    for k in ("source", "applies_to", "match"):
        if not isinstance(out[k], dict):
            out[k] = {}
    for k in ("cites", "expires_when", "supersedes"):
        if not isinstance(out[k], list):
            out[k] = [out[k]] if out[k] else []
    a = out["applies_to"]
    for k in ("paths", "keywords", "tools"):
        v = a.get(k) or []
        a[k] = [v] if isinstance(v, str) else list(v)
    try:
        out["violations"] = int(out["violations"] or 0)
    except (TypeError, ValueError):
        out["violations"] = 0
    return out


def new_id(title):
    h = hashlib.sha1(("%s%f" % (title, time.time())).encode()).hexdigest()[:6]
    return "%s-%s" % (util.slug(title, 32), h)


# ---------- read / write ----------

def parse(text):
    if not text or not text.startswith("---"):
        return None
    lines = text.split("\n")
    m = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" not in line:
            continue
        k, _, v = line.partition(":")
        k, v = k.strip(), v.strip()
        try:
            m[k] = json.loads(v)
        except ValueError:
            m[k] = v
    return normalize(m) if m.get("id") else None


def where_text(m):
    a = m["applies_to"]
    parts = []
    if a["paths"]:
        parts.append(", ".join(a["paths"]))
    if a["keywords"]:
        parts.append("tasks: " + ", ".join(a["keywords"]))
    if a["tools"]:
        parts.append("tools: " + ", ".join(a["tools"]))
    return "; ".join(parts) or "whole repo"


def source_text(m, with_quote=False):
    s = m["source"]
    who = s.get("who") or "the user"
    when = (s.get("when") or "")[:10]
    out = who + (", " + when if when else "")
    if with_quote and s.get("quote"):
        out += ', "%s"' % s["quote"]
    return out


def render(m):
    head = ["---"] + ["%s: %s" % (k, json.dumps(m[k], ensure_ascii=False)) for k in FIELD_NAMES] + ["---"]
    body = [
        "",
        "# %s" % (m["title"] or m["statement"][:60]),
        "",
        m["statement"],
        "",
        "- **Why:** %s" % (m["why"] or "reason not given"),
        "- **Source:** %s" % source_text(m, with_quote=True),
        "- **Applies to:** %s" % where_text(m),
        "- **Status:** %s%s" % (m["status"], (" (%s)" % m["status_reason"]) if m["status_reason"] else ""),
    ]
    if m["expires_when"]:
        body.append("- **Expires when:** %s" % ", ".join(m["expires_when"]))
    if m["supersedes"]:
        body.append("- **Replaces:** %s" % ", ".join(m["supersedes"]))
    if m["superseded_by"]:
        body.append("- **Replaced by:** %s" % m["superseded_by"])
    return "\n".join(head + body) + "\n"


def load_all(root):
    d = mem_dir(root)
    out = []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for n in names:
        if not n.endswith(".md"):
            continue
        m = parse(util.read_text(os.path.join(d, n)))
        if m:
            out.append(m)
    return out


def get(root, mid):
    return parse(util.read_text(os.path.join(mem_dir(root), mid + ".md")))


def save(root, m):
    """Redact, normalize and write one memory. Returns the saved memory."""
    m = normalize(R.redact_obj(m))
    if not m["id"]:
        m["id"] = new_id(m["title"] or m["statement"])
    m["id"] = util.slug(m["id"], 60)
    if not m["created"]:
        m["created"] = util.now_iso()
    m["updated"] = util.now_iso()
    text = render(m)
    text = R.redact(text)  # second pass over the final text: belt and braces
    ensure_store(root)
    util.write_atomic(os.path.join(mem_dir(root), m["id"] + ".md"), text)
    return m


def history(root, line):
    """Append one redacted line to .once/history.log."""
    ensure_store(root)
    with open(os.path.join(store_dir(root), "history.log"), "a", encoding="utf-8") as f:
        f.write("%s %s\n" % (util.now_iso(), R.redact(line.replace("\n", " "))))


# ---------- setup ----------

GITIGNORE_LINE = ".once/state/"


def ensure_store(root):
    os.makedirs(mem_dir(root), exist_ok=True)
    os.makedirs(state_dir(root), exist_ok=True)
    ensure_gitignore(root)


def ensure_gitignore(root):
    """Add `.once/state/` to the project's .gitignore (git projects only)."""
    if not os.path.exists(os.path.join(root, ".git")):
        return
    gi = os.path.join(root, ".gitignore")
    cur = util.read_text(gi) or ""
    if any(l.strip() in (GITIGNORE_LINE, "/" + GITIGNORE_LINE, ".once/state") for l in cur.splitlines()):
        return
    sep = "" if (not cur or cur.endswith("\n")) else "\n"
    util.write_atomic(gi, cur + sep + "# once plugin: per-session scratch, never committed\n" + GITIGNORE_LINE + "\n")


# ---------- session scratch state (.once/state/*.json) ----------

def state_get(root, name, default=None):
    t = util.read_text(os.path.join(state_dir(root), name + ".json"))
    if not t:
        return default
    try:
        return json.loads(t)
    except ValueError:
        return default


def state_put(root, name, value):
    ensure_store(root)
    util.write_atomic(
        os.path.join(state_dir(root), name + ".json"),
        R.redact(json.dumps(R.redact_obj(value), ensure_ascii=False, indent=1)),
    )
