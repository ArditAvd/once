"""Small helpers: project root, git, dates, atomic writes."""
from __future__ import annotations

import datetime as _dt
import os
import re
import subprocess
import tempfile


def git(args, cwd, timeout=2.0):
    """Run git and return stdout (stripped), or None on any failure."""
    try:
        out = subprocess.run(
            ["git"] + list(args), cwd=cwd, capture_output=True, text=True, timeout=timeout
        )
        if out.returncode != 0:
            return None
        return out.stdout.strip()
    except Exception:
        return None


def project_root(cwd=None):
    """The project folder: CLAUDE_PROJECT_DIR if set, else the git top level of cwd, else cwd."""
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env and os.path.isdir(env):
        return os.path.realpath(env)
    cwd = cwd or os.getcwd()
    top = git(["rev-parse", "--show-toplevel"], cwd)
    return os.path.realpath(top or cwd)


def who(root):
    """Who said it: git config user.name, falling back to 'the user'."""
    name = git(["config", "user.name"], root)
    return name or "the user"


def today():
    return _dt.date.today().isoformat()


def now_iso():
    return _dt.datetime.now().replace(microsecond=0).isoformat()


def slug(text, maxlen=40):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (s[:maxlen].rstrip("-")) or "x"


def write_atomic(path, text):
    """Write text to path via a temp file + rename. Creates parent folders."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".once-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None
