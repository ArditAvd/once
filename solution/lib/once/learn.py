"""Job 4: learn from failed commands, straight from the hooks (no reliance on Claude remembering).

- PostToolUseFailure (Bash): record the command's purpose, its core and a short redacted error signature.
  Never the raw output.
- PostToolUse (Bash): a later success for the same purpose with a different core -> a lesson
  "to <purpose>, run X, not Y, because Y failed: <signature>", with a matcher that stops Y next time.
- The same core failing twice with the same environment-type error -> a lesson even without a fix.
"""
from __future__ import annotations

import os
import re
import shlex
import time

from . import redact as R
from . import store as S
from . import util

RUNNERS = {
    "npm", "pnpm", "yarn", "bun", "make", "cargo", "go", "poetry", "uv", "pipenv", "docker", "docker-compose",
    "kubectl", "gradle", "./gradlew", "gradlew", "mvn", "./mvnw", "bundle", "rails", "rake", "mix", "dotnet",
    "deno", "just", "task", "composer", "php", "pip", "pip3", "python", "python3", "node", "npx", "bunx",
    "pnpx", "turbo", "nx", "git", "terraform", "helm", "flask", "django-admin", "./manage.py",
}
SKIP_SEGMENT = {"cd", "export", "source", ".", "echo", "set", "printf", "true", "pushd", "popd", "unset"}
INTENTS = [
    ("test", r"\b(?:test|tests|spec|jest|vitest|pytest|mocha|rspec|phpunit|unittest|ava|karma|cypress|playwright)\b"),
    ("lint", r"\b(?:lint|eslint|ruff|flake8|pylint|rubocop|clippy|golangci-lint|stylelint)\b"),
    ("typecheck", r"\b(?:typecheck|type-check|tsc|mypy|pyright)\b"),
    ("format", r"\b(?:format|fmt|prettier|black|isort|gofmt)\b"),
    ("migrate", r"\b(?:migrate|migration|migrations|alembic|prisma\s+migrate)\b"),
    ("build", r"\b(?:build|compile|bundle|webpack|rollup|esbuild)\b"),
    ("install", r"\b(?:install|add|ci|sync|restore|i)\b"),
    ("start the app", r"\b(?:dev|start|serve|server|runserver|up)\b"),
    ("deploy", r"\b(?:deploy|release|publish)\b"),
]
ENV_ERROR = re.compile(
    r"command not found|not found|missing script|no script|unknown (?:command|option|script|flag)|unrecognized|"
    r"no such file or directory|enoent|modulenotfounderror|no module named|cannot find module|is not recognized|"
    r"not installed|could not determine executable|err_pnpm|no such command|no rule to make target|no targets specified|no makefile|usage:|"
    r"invalid (?:choice|option|argument)|does not exist|unsupported|eresolve|ebadengine|lockfile|"
    r"permission denied|not a git repository|requires|version|exit code 127", re.I)
SIG_LINE = re.compile(r"error|err!|not found|cannot|can't|failed|missing|denied|unknown|no such|invalid|"
                      r"unrecognized|exception|fatal|usage", re.I)
WINDOW = 6 * 3600   # a success fixes a failure seen in the last 6 hours
MAX_KEEP = 30


def _segments(cmd):
    return [s.strip() for s in re.split(r"&&|\|\||;|\|(?!\|)|\n", cmd or "") if s.strip()]


def _words(seg):
    try:
        w = shlex.split(seg)
    except ValueError:
        w = seg.split()
    while w and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w[0]) or w[0] in ("sudo", "time", "env", "command", "exec", "nohup")):
        w = w[1:]
    return w


def main_segment(cmd):
    for seg in _segments(cmd):
        w = _words(seg)
        if w and w[0] not in SKIP_SEGMENT:
            return w
    return []


def core(cmd):
    """The command's tool and sub-command, e.g. 'pnpm test:unit', 'npm run build', 'python -m pytest', 'pytest'."""
    w = main_segment(cmd)
    if not w:
        return ""
    tool = w[0].rsplit("/", 1)[-1] if not w[0].startswith("./") else w[0]
    rest = [x for x in w[1:] if not x.startswith("-")]
    if tool in ("python", "python3") and len(w) > 2 and w[1] == "-m":
        return "%s -m %s" % (tool, w[2])
    if tool in ("npx", "bunx", "pnpx") and rest:
        return "%s %s" % (tool, rest[0])
    if tool in RUNNERS and rest:
        if rest[0] in ("run", "exec", "x") and len(rest) > 1:
            return "%s %s %s" % (tool, rest[0], rest[1])
        return "%s %s" % (tool, rest[0])
    return tool


def intent(cmd):
    w = main_segment(cmd)
    text = " ".join(w[:4]).lower()
    for name, rx in INTENTS:
        if re.search(rx, text):
            return name
    return core(cmd)


def signature(error):
    """One short redacted line that says why the command failed. Never the raw output."""
    lines = [l.strip() for l in (error or "").splitlines() if l.strip()]
    lines = [l for l in lines if not re.match(r"^exit code \d+$", l, re.I)]
    pick = next((l for l in lines if SIG_LINE.search(l)), lines[0] if lines else "")
    pick = re.sub(r"(/Users/|/home/)[^/\s]+", "~", pick)
    pick = re.sub(r"\s+", " ", pick)[:160]
    code = re.search(r"exit code (\d+)", error or "", re.I)
    if not pick and code:
        pick = "exit code %s" % code.group(1)
    return R.redact(pick)


def _bash_matcher(c):
    return command_matcher(c)


def command_matcher(c):
    """Regex for a command at a command position (start, or after ; && || | ( $( ), with optional
    VAR=x / sudo prefixes), so `grep npm package.json` does not count as running npm."""
    parts = [re.escape(p) for p in c.split(" ")]
    return (r"(?:^|[;&|(]|\$\()\s*(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*(?:sudo\s+|npx\s+|exec\s+)?"
            + r"\s+".join(parts) + r"(?=$|[\s;&|)])")


MANIFESTS = ("package.json", "Makefile", "justfile", "pyproject.toml", "Cargo.toml", "composer.json",
             "Gemfile", "go.mod", "build.gradle", "pom.xml", "Taskfile.yml", "deno.json")


def _manifests(root):
    """The files that define the project's commands. If one changes, the lesson may be stale: it is then
    flagged needs_review and reminds instead of blocking."""
    from .expiry import blob_hash
    return [{"path": f, "blob": blob_hash(os.path.join(root, f)) or ""}
            for f in MANIFESTS if os.path.isfile(os.path.join(root, f))]


def _failures(root):
    return S.state_get(root, "failures", []) or []


def _source(session, quote):
    return {"who": "once (watched the commands in this session)", "when": util.today(),
            "session": (session or "")[:8], "quote": R.redact(quote)[:200]}


def record_failure(root, cmd, error, session):
    """Returns a lesson memory when this is the second identical environment-type failure, else None."""
    c = core(cmd)
    if not c:
        return None
    sig = signature(error)
    now = time.time()
    fails = [f for f in _failures(root) if now - f.get("t", 0) < 7 * 24 * 3600]
    same = next((f for f in fails if f["core"] == c and f["sig"] == sig), None)
    if same:
        same["count"] = same.get("count", 1) + 1
        same["t"] = now
    else:
        fails.append({"core": c, "intent": intent(cmd), "cmd": R.redact(cmd)[:200], "sig": sig,
                      "count": 1, "t": now, "session": (session or "")[:8]})
    S.state_put(root, "failures", fails[-MAX_KEEP:])
    if same and same["count"] == 2 and ENV_ERROR.search(sig + " " + (error or "")[:300]):
        return _repeat_lesson(root, same, session)
    return None


def _repeat_lesson(root, f, session):
    key = "fails-" + util.slug(f["core"], 40)
    if any(m["key"] == key and m["status"] in S.LIVE for m in S.load_all(root)):
        return None
    m = S.blank()
    m.update({
        "type": "lesson", "key": key,
        "title": "`%s` fails here" % f["core"],
        "statement": "Don't run `%s` as is in this project: it fails every time. Find the project's own command for %s first (package.json scripts, Makefile, README)." % (f["core"], f["intent"]),
        "why": "it failed twice with the same error: %s" % f["sig"],
        "source": _source(session, "failed twice: " + f["cmd"]),
        "match": {"bash": _bash_matcher(f["core"])}, "enforce": "warn",
        "cites": _manifests(root),
    })
    saved, _, _ = S.upsert(root, m)
    return saved


def record_success(root, cmd, session):
    """A success for the purpose of a recent failure, with a different core -> a lesson. Returns it or None."""
    c = core(cmd)
    if not c:
        return None
    it = intent(cmd)
    now = time.time()
    fails = _failures(root)
    hit = None
    for f in reversed(fails):
        if now - f.get("t", 0) > WINDOW:
            continue
        if f["core"] == c:
            hit = None  # the same command now works: the failure was about the code, not the command
            fails.remove(f)
            S.state_put(root, "failures", fails)
            return None
        if f["intent"] == it and hit is None:
            hit = f
    if not hit or not ENV_ERROR.search(hit["sig"]):
        return None
    fails = [f for f in fails if f is not hit]
    S.state_put(root, "failures", fails)
    key = "cmd-" + util.slug(it, 30)
    m = S.blank()
    m.update({
        "type": "lesson", "key": key,
        "title": "How to %s" % it,
        "statement": "To %s in this project, run `%s`, not `%s`." % (it, c, hit["core"]),
        "why": "`%s` failed: %s" % (hit["core"], hit["sig"]),
        "source": _source(session, "failed: %s | worked: %s" % (hit["cmd"], R.redact(cmd)[:120])),
        "match": {"bash": _bash_matcher(hit["core"])}, "enforce": "warn",
        "cites": _manifests(root),
    })
    mems = S.load_all(root)
    replaces = [x["id"] for x in mems if x["status"] in S.LIVE and x["key"] == "fails-" + util.slug(hit["core"], 40)]
    saved, _, _ = S.upsert(root, m, replaces)
    return saved
