"""Path globs and rule matchers."""
from __future__ import annotations

import os
import re

_POSIX = {
    "space": r"\s", "digit": r"\d", "alpha": "a-zA-Z", "alnum": "a-zA-Z0-9", "upper": "A-Z",
    "lower": "a-z", "word": r"\w", "punct": r"!-/:-@\[-`{-~", "xdigit": "0-9A-Fa-f", "blank": r" \t",
}


def py_regex(pattern):
    """Compile a matcher regex. POSIX classes like [[:space:]] are translated to Python. None if invalid."""
    if not pattern:
        return None
    p = re.sub(r"\[\[:(\w+):\]\]", lambda m: "[%s]" % _POSIX.get(m.group(1), m.group(0)), pattern)
    p = re.sub(r"\[:(\w+):\]", lambda m: _POSIX.get(m.group(1), m.group(0)), p)
    p = p.replace(r"\<", r"\b").replace(r"\>", r"\b")
    try:
        return re.compile(p)
    except re.error:
        return None


def _conv(g):
    """Glob body to regex body: ** crosses folders, * and ? stay inside one, {a,b} is either."""
    out, i = [], 0
    while i < len(g):
        c = g[i]
        if g.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif g.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c == "{" and g.find("}", i) > 0:
            j = g.find("}", i)
            out.append("(?:%s)" % "|".join(_conv(x) for x in g[i + 1:j].split(",")))
            i = j + 1
        else:
            out.append(re.escape(c))
            i += 1
    return "".join(out)


def _glob_re(g):
    g = g.strip()
    while g.startswith("./"):
        g = g[2:]
    g = g.lstrip("/")
    anchored = "/" in g.rstrip("/")  # "src/api/**" is from the root; "*.py" matches at any depth
    body = _conv(g)
    if g.endswith("/"):
        body += ".*"
    elif not any(ch in g for ch in "*?{"):
        body += "(?:/.*)?"  # a plain folder or file name covers everything under it
    return re.compile("^" + ("" if anchored else "(?:.*/)?") + body + "$")


_CACHE = {}


def glob_match(pattern, relpath):
    rx = _CACHE.get(pattern)
    if rx is None:
        try:
            rx = _glob_re(pattern)
        except re.error:
            rx = re.compile(r"(?!)")
        _CACHE[pattern] = rx
    return bool(rx.match(relpath))


def rel(root, path):
    """Path relative to the project root, with forward slashes. None if outside the project."""
    if not path:
        return None
    p = path if os.path.isabs(path) else os.path.join(root, path)
    p = os.path.realpath(p) if os.path.exists(p) else os.path.normpath(p)
    r = os.path.relpath(p, os.path.realpath(root))
    if r.startswith(".."):
        r2 = os.path.relpath(os.path.normpath(p), root)
        if r2.startswith(".."):
            return None
        r = r2
    return r.replace(os.sep, "/")


def applies_to_path(m, relpath, scoped_paths):
    return any(glob_match(g, relpath) for g in scoped_paths)
