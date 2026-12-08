"""The source-of-truth store: .once/memory/<id>.md, one memory per file.

File format: a frontmatter block, then a Markdown body written for people to read.
Each frontmatter line is `key: <JSON value>`, which is also valid YAML, so any YAML reader can parse it
and we need only the stdlib json module. The body is rebuilt from the frontmatter on every save.
"""
from __future__ import annotations

import hashlib
import re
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
    # second pass over the final text, belt and braces (the id line is our own slug and cites hold
    # git blob hashes, already redacted field by field: left alone)
    text = "\n".join(l if l.startswith(("id: ", "cites: ", "key: ")) else R.redact(l) for l in render(m).split("\n"))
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


# ---------- upsert: one memory per subject, never a contradicting line next to it ----------

LIVE = ("active", "needs_review")
_STOP = set("""a an the and or but if then else of to in on at for from by with without into onto is are be
been being was were it its this that these those we you they i our your their my me us them do does did
don't dont not no never always use using used should must can will would please here there all any some
just only also so as than too very via per when where which who what why how repo project code file
files""".split())
AUTO_SUPERSEDE = 0.6   # this similar, same scope: the new memory replaces the old one
SUGGEST = 0.3          # this similar: show it so Claude can pass --replaces


def tokens(text):
    words = re.findall(r"[a-z0-9][a-z0-9_.+\-]*", (text or "").lower())
    return {w.strip(".-") for w in words if len(w) > 1 and w not in _STOP}


def similarity(a, b):
    ta = tokens(a["title"] + " " + a["statement"])
    tb = tokens(b["title"] + " " + b["statement"])
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def _scope(m):
    a = m["applies_to"]
    return (tuple(sorted(p for p in a["paths"] if p not in ("**", "**/*", "*"))), tuple(sorted(a["keywords"])))


def same_scope(a, b):
    pa, ka = _scope(a)
    pb, kb = _scope(b)
    if pa or pb:
        return bool(set(pa) & set(pb))
    if ka or kb:
        return bool(set(ka) & set(kb)) or not (ka and kb)
    return True


def _family(t):
    return "rule" if t in ("rule", "decision") else t


def _norm_statement(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def find_related(mems, new):
    """Live memories like `new`: [(score, memory)], best first."""
    out = []
    for m in mems:
        if m["status"] not in LIVE or m["id"] == new.get("id"):
            continue
        out.append((similarity(m, new), m))
    out.sort(key=lambda x: -x[0])
    return out


def upsert(root, new, replaces=()):
    """Save `new`, merging with or superseding what it matches. Returns (saved, action, suggestions).

    action: "created" | "updated" (same subject, same statement) | "superseded <ids>"
    Matching order: explicit --replaces ids, then the same key, then same scope + type family + similar text.
    """
    new = normalize(new)
    mems = load_all(root)
    by_id = {m["id"]: m for m in mems}
    targets = []
    for rid in replaces or ():
        m = by_id.get(rid)
        if m and m["status"] in LIVE:
            targets.append(m)
    if not targets and new["key"]:
        targets = [m for m in mems if m["status"] in LIVE and m["key"] == new["key"]]
    suggestions = []
    if not targets:
        for score, m in find_related(mems, new):
            close = same_scope(m, new) and _family(m["type"]) == _family(new["type"])
            if close and (score >= AUTO_SUPERSEDE or _norm_statement(m["statement"]) == _norm_statement(new["statement"])):
                targets.append(m)
            elif score >= SUGGEST:
                suggestions.append(m)

    # Same statement as one live memory: update it in place (fill in a missing why, refresh scope).
    same = [m for m in targets if _norm_statement(m["statement"]) == _norm_statement(new["statement"])]
    if same and len(targets) == 1:
        old = same[0]
        if new["why"] and new["why"] != "reason not given":
            old["why"] = new["why"]
        for k in ("paths", "keywords", "tools"):
            if new["applies_to"][k]:
                old["applies_to"][k] = new["applies_to"][k]
        for k in ("expires_when", "cites"):
            if new[k]:
                old[k] = new[k]
        if new["match"]:
            old["match"], old["enforce"] = new["match"], new["enforce"]
        if new["key"] and not old["key"]:
            old["key"] = new["key"]
        if new["source"].get("quote") and not old["source"].get("quote"):
            old["source"]["quote"] = new["source"]["quote"]
        return save(root, old), "updated", suggestions

    if not new["key"] and targets:
        new["key"] = next((t["key"] for t in targets if t["key"]), "")
    new["supersedes"] = sorted(set(new["supersedes"]) | {t["id"] for t in targets})
    saved = save(root, new)
    for t in targets:
        t["status"] = "superseded"
        t["superseded_by"] = saved["id"]
        t["status_reason"] = "replaced by %s on %s" % (saved["id"], util.today())
        save(root, t)
        history(root, "superseded %s by %s: %s" % (t["id"], saved["id"], saved["statement"][:120]))
    if not targets:
        history(root, "created %s (%s): %s" % (saved["id"], saved["type"], saved["statement"][:120]))
    action = "superseded " + ", ".join(t["id"] for t in targets) if targets else "created"
    return saved, action, suggestions
