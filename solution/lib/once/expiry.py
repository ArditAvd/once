"""Job 2: know when a rule stops applying.

expires_when holds conditions a machine can check, run at SessionStart:
  branch_merged:<name>   the branch (or one whose name contains it) is merged into the main branch
  tag:<name or glob>     a git tag exists                version:>=2.0   the project's own version
  file_exists:<path>     file_absent:<path>              date:YYYY-MM-DD  on or after that day
  dep:<name>             dep:<name>>=<version>           dep:!<name>      (package.json, requirements, pyproject)
Drift: a cited file whose git blob hash changed, a cited path that is gone, or a path/command named in the
statement that no longer exists -> needs_review.
"""
from __future__ import annotations

import datetime as _dt
import glob as _glob
import hashlib
import json
import os
import re

from . import store as S
from . import util

KINDS = ("branch_merged", "merged", "tag", "version", "file_exists", "file_absent", "date", "dep")


def valid(cond):
    kind, _, arg = (cond or "").partition(":")
    return kind.strip() in KINDS and bool(arg.strip())


# ---------- helpers ----------

def blob_hash(path):
    """The git blob hash of a file (same as `git hash-object`), computed without git. None if missing."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4]) or (0,)


def _cmp(have, op, want):
    a, b = _vtuple(have), _vtuple(want)
    n = max(len(a), len(b))
    a, b = a + (0,) * (n - len(a)), b + (0,) * (n - len(b))
    return {">=": a >= b, ">": a > b, "<=": a <= b, "<": a < b, "==": a == b, "=": a == b}.get(op, a >= b)


def _deps(root):
    """{name: version spec} from package.json, requirements*.txt and pyproject.toml."""
    out = {}
    pj = util.read_text(os.path.join(root, "package.json"))
    if pj:
        try:
            d = json.loads(pj)
            for k in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                out.update({n.lower(): str(v) for n, v in (d.get(k) or {}).items()})
        except ValueError:
            pass
    for f in _glob.glob(os.path.join(root, "requirements*.txt")):
        for line in (util.read_text(f) or "").splitlines():
            m = re.match(r"^\s*([A-Za-z0-9_.\-]+)\s*(?:\[[^\]]*\])?\s*([=<>!~]=?\s*[\w.*]+)?", line)
            if m and not line.strip().startswith("#"):
                out[m.group(1).lower()] = (m.group(2) or "").strip()
    pp = util.read_text(os.path.join(root, "pyproject.toml")) or ""
    for arr in re.findall(r"(?s)dependencies\s*=\s*\[(.*?)\]", pp):  # PEP 621 lists
        for spec in re.findall(r"[\"']([^\"']+)[\"']", arr):
            m = re.match(r"^\s*([A-Za-z0-9_.\-]+)\s*(?:\[[^\]]*\])?\s*([=<>!~]=?\s*[\w.*]+)?", spec)
            if m:
                out.setdefault(m.group(1).lower(), (m.group(2) or "").strip())
    sec = re.search(r"(?s)\[tool\.poetry\.(?:dev-)?dependencies\](.*?)(?:\n\[|$)", pp)  # poetry tables
    if sec:
        for m in re.finditer(r"(?m)^([A-Za-z0-9_.\-]+)\s*=\s*[\"'{]([^\"'\n]*)", sec.group(1)):
            out.setdefault(m.group(1).lower(), m.group(2))
    return out


def _project_version(root):
    pj = util.read_text(os.path.join(root, "package.json"))
    if pj:
        try:
            v = json.loads(pj).get("version")
            if v:
                return str(v)
        except ValueError:
            pass
    pp = util.read_text(os.path.join(root, "pyproject.toml")) or ""
    m = re.search(r"(?m)^version\s*=\s*[\"']([^\"']+)", pp)
    return m.group(1) if m else None


def _main_branch(root):
    head = util.git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], root)
    if head:
        return head
    for b in ("main", "master", "trunk", "develop"):
        if util.git(["rev-parse", "-q", "--verify", "refs/heads/" + b], root):
            return b
    return util.git(["rev-parse", "--abbrev-ref", "HEAD"], root)


def _branch_merged(root, name):
    base = _main_branch(root)
    if not base:
        return False, ""
    short = name.rsplit("/", 1)[-1]
    refs = (util.git(["for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes"], root) or "").split()
    cands = [r for r in refs if r != base and (r == name or r.endswith("/" + name) or short.lower() in r.lower())
             and not r.endswith("/HEAD") and r.rsplit("/", 1)[-1] != base.rsplit("/", 1)[-1]]
    base_tip = util.git(["rev-parse", base], root)
    first_parent = set((util.git(["rev-list", "--first-parent", "-n", "2000", base], root) or "").split())
    for r in cands:
        tip = util.git(["rev-parse", r], root)
        if not tip or tip == base_tip:
            continue
        if util.git(["merge-base", "--is-ancestor", r, base], root) is not None and tip not in first_parent:
            return True, "branch %s is merged into %s" % (r, base)
    # branch deleted after merging: look for a merge commit that names it
    log = util.git(["log", base, "--merges", "-n", "500", "--format=%s"], root) or ""
    for subj in log.splitlines():
        if re.search(r"(?<![\w-])" + re.escape(short) + r"(?![\w-])", subj, re.I):
            return True, "%s was merged into %s (%s)" % (name, base, subj[:80])
    return False, ""


def check(root, cond, today=None):
    """(met, reason) for one condition."""
    kind, _, arg = (cond or "").partition(":")
    kind, arg = kind.strip(), arg.strip()
    today = today or _dt.date.today()
    if kind in ("branch_merged", "merged"):
        return _branch_merged(root, arg)
    if kind == "tag":
        tags = util.git(["tag", "-l", arg], root)
        return (True, "tag %s exists" % tags.split()[0]) if tags else (False, "")
    if kind == "version":
        m = re.match(r"^(>=|<=|==|=|>|<)?\s*(.+)$", arg)
        have = _project_version(root)
        if have and m and _cmp(have, m.group(1) or ">=", m.group(2)):
            return True, "project version is %s (%s)" % (have, arg)
        return False, ""
    if kind == "file_exists":
        hit = _glob.glob(os.path.join(root, arg))
        return (True, "%s now exists" % arg) if hit else (False, "")
    if kind == "file_absent":
        hit = _glob.glob(os.path.join(root, arg))
        return (True, "%s no longer exists" % arg) if not hit else (False, "")
    if kind == "date":
        try:
            d = _dt.date.fromisoformat(arg[:10])
        except ValueError:
            return False, ""
        return (True, "the date %s has come" % arg[:10]) if today >= d else (False, "")
    if kind == "dep":
        deps = _deps(root)
        if arg.startswith("!"):
            n = arg[1:].strip().lower()
            return (True, "dependency %s was removed" % n) if n not in deps else (False, "")
        m = re.match(r"^([@A-Za-z0-9_./\-]+)\s*(>=|<=|==|=|>|<)?\s*(.*)$", arg)
        if not m:
            return False, ""
        n, op, want = m.group(1).lower(), m.group(2), m.group(3)
        if n not in deps:
            return False, ""
        if not op:
            return True, "dependency %s is present" % n
        if _cmp(deps[n], op, want):
            return True, "dependency %s is %s (%s%s)" % (n, deps[n], op, want)
        return False, ""
    return False, ""


# ---------- drift ----------

_BACKTICK = re.compile(r"`([^`]{2,120})`")
_SCRIPT_CMD = re.compile(r"^(npm run|pnpm run|yarn run|bun run|pnpm|yarn|bun|make|just)\s+([\w:.\-]+)")
_BUILTIN = {"install", "add", "remove", "test", "run", "exec", "dlx", "x", "i", "ci", "update", "upgrade", "init", "start", "build"}


def _package_scripts(root):
    pj = util.read_text(os.path.join(root, "package.json"))
    try:
        return set((json.loads(pj).get("scripts") or {}).keys()) if pj else None
    except ValueError:
        return None


def _make_targets(root):
    mk = util.read_text(os.path.join(root, "Makefile"))
    if mk is None:
        return None
    return set(re.findall(r"(?m)^([A-Za-z0-9_.\-]+)\s*:", mk))


def named_things_missing(root, m):
    """Paths and project commands named in backticks in the statement that no longer exist."""
    missing = []
    for tok in _BACKTICK.findall(m["statement"]):
        tok = tok.strip()
        sc = _SCRIPT_CMD.match(tok)
        if sc:
            tool, name = sc.group(1), sc.group(2)
            if tool in ("make", "just"):
                targets = _make_targets(root)
                if targets is not None and name not in targets:
                    missing.append("make target `%s`" % name)
            elif name not in _BUILTIN or tool.endswith(" run"):
                scripts = _package_scripts(root)
                if scripts is not None and name not in scripts and (tool.endswith(" run") or name not in _BUILTIN):
                    missing.append("script `%s` in package.json" % name)
            continue
        if " " in tok or any(c in tok for c in "*?{}<>|$()=,"):
            continue
        if "/" in tok and re.match(r"^[\w.\-/]+$", tok) and not tok.startswith(("http", "/")):
            # only judge paths whose first folder exists: a typo'd example is not drift
            first = tok.strip("./").split("/")[0]
            if os.path.isdir(os.path.join(root, first)) and not os.path.exists(os.path.join(root, tok)):
                missing.append("`%s`" % tok)
    return missing


def refresh_cites(root, m):
    """Fill in blob hashes for cited files (at save / verify)."""
    for c in m["cites"]:
        p = c.get("path") or ""
        c["blob"] = blob_hash(os.path.join(root, p)) or ""
    m["verified"] = util.now_iso()
    return m


def drift(root, m):
    """Reason string if the memory has drifted from the code, else ''."""
    reasons = []
    for c in m["cites"]:
        p = c.get("path") or ""
        if not p:
            continue
        h = blob_hash(os.path.join(root, p))
        if not c.get("blob"):
            continue  # it did not exist when the rule was saved (e.g. a lockfile still to come): not drift
        if h is None:
            reasons.append("cited file %s no longer exists" % p)
        elif c.get("blob") and h != c["blob"]:
            reasons.append("cited file %s changed since %s" % (p, (m["verified"] or m["updated"])[:10]))
    for x in named_things_missing(root, m):
        reasons.append("%s no longer exists" % x)
    return "; ".join(reasons)


# ---------- SessionStart pass ----------

def run(root):
    """Expire rules whose condition is met and flag drifted ones. Returns (expired, flagged) memories."""
    expired, flagged = [], []
    today = _dt.date.today()
    for m in S.load_all(root):
        if m["status"] not in S.LIVE:
            continue
        done = None
        for cond in m["expires_when"]:
            met, why = check(root, cond, today)
            if met:
                done = (cond, why)
                break
        if done:
            m["status"] = "expired"
            m["status_reason"] = "%s (condition %s, checked %s)" % (done[1], done[0], today.isoformat())
            S.save(root, m)
            S.history(root, "expired %s: %s" % (m["id"], m["status_reason"]))
            expired.append(m)
            continue
        if m["status"] == "active":
            why = drift(root, m)
            if why:
                m["status"] = "needs_review"
                m["status_reason"] = why
                S.save(root, m)
                S.history(root, "needs_review %s: %s" % (m["id"], why))
                flagged.append(m)
    return expired, flagged


# ---------- "until ..." in a prompt -> a condition ----------

_UNTIL = [
    (re.compile(r"\buntil\s+(?:the\s+)?[`'\"]?([\w./\-]+?)[`'\"]?\s+(?:branch\s+|pr\s+|work\s+)?(?:is\s+|gets\s+|has\s+been\s+|was\s+)?merged\b", re.I),
     lambda m: "branch_merged:" + m.group(1)),
    (re.compile(r"\buntil\s+(?:we\s+)?(?:ship|release|tag|cut)\s+v?(\d+(?:\.\d+)*)\b", re.I),
     lambda m: "tag:v%s*" % m.group(1)),
    (re.compile(r"\buntil\s+(?:version\s+|v)(\d+(?:\.\d+)*)\s*(?:ships|is\s+(?:released|out|shipped|tagged)|lands|goes\s+out|is\s+live)?", re.I),
     lambda m: "tag:v%s*" % m.group(1)),
    (re.compile(r"\buntil\s+(\d{4}-\d{2}-\d{2})\b", re.I), lambda m: "date:" + m.group(1)),
    (re.compile(r"\buntil\s+we\s+(?:upgrade|move|migrate|switch)\s+to\s+([@\w./\-]+)\s+v?(\d+(?:\.\d+)*)", re.I),
     lambda m: "dep:%s>=%s" % (m.group(1).lower(), m.group(2))),
    (re.compile(r"\buntil\s+[`'\"]?([\w./\-]+\.[\w]+|[\w.\-]+/[\w./\-]*)[`'\"]?\s+(?:is\s+)?(?:gone|removed|deleted)\b", re.I),
     lambda m: "file_absent:" + m.group(1)),
    (re.compile(r"\buntil\s+[`'\"]?([\w./\-]+\.[\w]+|[\w.\-]+/[\w./\-]*)[`'\"]?\s+(?:exists|is\s+(?:added|created|in\s+place))\b", re.I),
     lambda m: "file_exists:" + m.group(1)),
]


def until_conditions(prompt):
    out = []
    for rx, fn in _UNTIL:
        for m in rx.finditer(prompt or ""):
            c = fn(m)
            if c not in out:
                out.append(c)
    return out
