"""Hook tests for the once plugin: pipe realistic hook JSON into scripts/once-hook and check the output
and the files written. Stdlib unittest only. Run: sh tests/run_tests.sh

Fake secrets are built at runtime from pieces, so this file itself holds no secret-shaped string
(the repo's ./check scans for them).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
HOOK = os.path.join(PLUGIN, "scripts", "once-hook")
ONCE = os.path.join(PLUGIN, "scripts", "once")
sys.path.insert(0, os.path.join(PLUGIN, "lib"))

from once import redact as R  # noqa: E402


def fake_secrets():
    """Secret-shaped values, assembled at runtime."""
    a36 = "aB3dE5fG7hJ9kL1mN2pQ4rS6tU8vW0xY2zA4"
    return {
        "github": "gh" + "p_" + a36,
        "anthropic": "sk-" + "ant-" + "api03-" + a36,
        "aws": "AK" + "IA" + "QWERTYUIOPASDFGH",
        "slack": "xo" + "xb-" + "1234567890-abcdefghij",
        "stripe": "sk_" + "live_" + "4eC39HqLyjWDarjtT1zdp7dc",
        "jwt": "ey" + "J" + "hbGciOiJIUzI1NiJ9" + "." + "ey" + "JzdWIiOiIxMjM0NTY3ODkwIn0" + "." + "SflKxwRJSMeKKF2QT4fwpM",
        "dbpass": "Sup3rS3cr3tPassw0rd",
        "envval": "q8Zp2Lk9Xw4Rt7Yv1Nm3Bc6D",
        "bearer": "Bea" + "rer " + "abcdef0123456789ABCDEF0123",
        "randkey": "Zk3m9QpL2xV7nB4tR8wY1cH6",
        "pem": "-----BEGIN " + "RSA PRIV" + "ATE KEY-----\nMIIEow" + "IBAAKCAQEA\n-----END " + "RSA PRIV" + "ATE KEY-----",
    }


class Project:
    """A scratch git project with an isolated git config."""

    def __init__(self, user="Test Person"):
        self.dir = os.path.realpath(tempfile.mkdtemp(prefix="once-test-"))
        self.env = dict(os.environ)
        self.env.update({
            "HOME": self.dir, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
            "CLAUDE_PROJECT_DIR": self.dir, "ONCE_DEBUG": "1",
        })
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.dir, env=self.env, check=True)
        self.git("config", "user.email", "test@example.invalid")
        if user:
            self.git("config", "user.name", user)
        self.session = "sess-1234-abcd"

    def git(self, *args):
        return subprocess.run(["git"] + list(args), cwd=self.dir, env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def write(self, rel, text):
        path = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def commit(self, msg="change"):
        self.git("add", "-A")
        self.git("commit", "-qm", msg, "--allow-empty")

    def hook(self, event, **payload):
        data = {"session_id": self.session, "cwd": self.dir, "hook_event_name": event,
                "transcript_path": os.path.join(self.dir, "t.jsonl")}
        data.update(payload)
        p = subprocess.run(["sh", HOOK, event], input=json.dumps(data), capture_output=True, text=True,
                           cwd=self.dir, env=self.env, timeout=10)
        assert p.returncode == 0, p.stderr
        assert p.stderr == "", "hook wrote to stderr:\n" + p.stderr
        return json.loads(p.stdout) if p.stdout.strip() else None

    def once(self, *args):
        p = subprocess.run(["sh", ONCE] + list(args), capture_output=True, text=True, cwd=self.dir,
                           env=self.env, timeout=10)
        assert p.returncode == 0, p.stdout + p.stderr
        return p.stdout

    def read(self, rel):
        try:
            with open(os.path.join(self.dir, rel)) as f:
                return f.read()
        except OSError:
            return None

    def memories(self, status=None):
        d = os.path.join(self.dir, ".once", "memory")
        out = []
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            meta = {}
            with open(os.path.join(d, n)) as fh:
                head = fh.read().split("---")[1]
            for line in head.strip().splitlines():
                k, _, v = line.partition(":")
                meta[k.strip()] = json.loads(v)
            if status is None or meta["status"] == status:
                out.append(meta)
        return out

    def all_text(self):
        """Everything once keeps: .once/, CLAUDE.md, .claude/rules."""
        chunks = []
        for base in (".once", ".claude"):
            for dp, _, fs in os.walk(os.path.join(self.dir, base)):
                for f in fs:
                    with open(os.path.join(dp, f), errors="replace") as fh:
                        chunks.append(fh.read())
        chunks.append(self.read("CLAUDE.md") or "")
        return "\n".join(chunks)

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def ctx(out):
    return ((out or {}).get("hookSpecificOutput") or {}).get("additionalContext", "")


class Base(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.hook("SessionStart", source="startup")

    def tearDown(self):
        self.p.close()


# ---------------- Job 1: remember what was agreed, and why ----------------

class Job1Remember(Base):
    def test_session_start_gives_standing_instruction(self):
        out = self.p.hook("SessionStart", source="startup")
        self.assertIn("once save", ctx(out))
        self.assertIn(ONCE, ctx(out))
        self.assertIn(".once/state/", self.p.read(".gitignore"))

    def test_decision_language_is_spotted(self):
        for prompt in [
            "From now on we always use pnpm, because the lockfile is pnpm-lock.yaml",
            "Let's never commit directly to main.",
            "We decided to keep dates in UTC everywhere.",
            "Don't touch the legacy billing module because finance audits it.",
            "Leave the checkout page alone until the redesign branch is merged.",
            "Going forward, all new endpoints need an OpenAPI entry.",
        ]:
            out = self.p.hook("UserPromptSubmit", prompt=prompt)
            self.assertIn("decision", ctx(out), prompt)

    def test_ordinary_prompt_is_quiet(self):
        for prompt in ["Fix the typo in the README", "What does utils.py do?", "Run the tests please",
                       "Which package manager do we use here and why?", "How do we use the cache layer?"]:
            self.assertIsNone(self.p.hook("UserPromptSubmit", prompt=prompt), prompt)

    def test_correction_is_spotted(self):
        for prompt in ["No, we use vitest here, not jest.", "Actually we deploy with fly, not heroku",
                       "That's wrong, the API lives in services/api"]:
            self.assertIn("correction", ctx(self.p.hook("UserPromptSubmit", prompt=prompt)), prompt)

    def test_stop_blocks_once_when_not_saved(self):
        self.p.hook("UserPromptSubmit", prompt="From now on we always run black before committing.")
        out = self.p.hook("Stop", stop_hook_active=False)
        self.assertEqual(out["decision"], "block")
        self.assertIn("always run black", out["reason"])
        self.assertIsNone(self.p.hook("Stop", stop_hook_active=True))
        self.assertIsNone(self.p.hook("Stop", stop_hook_active=False))

    def test_stop_quiet_after_save(self):
        self.p.hook("UserPromptSubmit", prompt="From now on we always run black before committing.")
        self.p.once("save", "--statement", "Run black before committing.", "--why", "CI fails on unformatted code")
        self.assertIsNone(self.p.hook("Stop", stop_hook_active=False))

    def test_stop_quiet_after_dismiss(self):
        self.p.hook("UserPromptSubmit", prompt="Let's always be careful.")
        self.p.once("dismiss")
        self.assertIsNone(self.p.hook("Stop", stop_hook_active=False))

    def test_saved_decision_comes_back_next_session_with_why_source_where(self):
        self.p.once("save", "--type", "decision", "--statement", "Use pnpm, not npm", "--why",
                    "the lockfile is pnpm-lock.yaml", "--quote", "we use pnpm", "--key", "package-manager")
        self.p.session = "sess-2"
        self.p.hook("SessionStart", source="startup")
        md = self.p.read("CLAUDE.md")
        line = [l for l in md.splitlines() if "pnpm" in l][0]
        self.assertIn("Why: the lockfile is pnpm-lock.yaml", line)
        self.assertIn("Source: Test Person, 20", line)
        self.assertIn("Applies: whole repo", line)
        m = self.p.memories()[0]
        self.assertEqual(m["source"]["who"], "Test Person")
        self.assertEqual(m["source"]["quote"], "we use pnpm")
        self.assertRegex(m["source"]["when"], r"^\d{4}-\d{2}-\d{2}$")

    def test_who_falls_back_to_the_user(self):
        q = Project(user=None)
        try:
            q.hook("SessionStart", source="startup")
            q.once("save", "--statement", "Use tabs", "--why", "house style")
            self.assertEqual(q.memories()[0]["source"]["who"], "the user")
        finally:
            q.close()

    def test_missing_reason_recorded_then_filled(self):
        self.p.once("save", "--statement", "Use UTC for all timestamps")
        self.assertEqual(self.p.memories()[0]["why"], "reason not given")
        self.p.once("save", "--statement", "Use UTC for all timestamps", "--why", "servers run in 3 regions")
        mems = self.p.memories()
        self.assertEqual(len(mems), 1)
        self.assertEqual(mems[0]["why"], "servers run in 3 regions")


# ---------------- Job 5: keep the instructions clean ----------------

class Job5Clean(Base):
    def test_same_key_supersedes(self):
        self.p.once("save", "--statement", "Use pnpm, not npm", "--why", "lockfile", "--key", "package-manager")
        self.p.once("save", "--statement", "Use bun for installs and scripts", "--why", "faster CI", "--key", "package-manager")
        live, old = self.p.memories("active"), self.p.memories("superseded")
        self.assertEqual(len(live), 1)
        self.assertEqual(len(old), 1)
        self.assertEqual(old[0]["superseded_by"], live[0]["id"])
        self.assertIn(old[0]["id"], live[0]["supersedes"])
        md = self.p.read("CLAUDE.md")
        self.assertIn("bun", md)
        self.assertNotIn("pnpm", md)
        self.assertIn("superseded", self.p.read(".once/history.log"))

    def test_replaces_flag_supersedes(self):
        self.p.once("save", "--statement", "Deploy from the main branch", "--why", "simple")
        old_id = self.p.memories()[0]["id"]
        self.p.once("save", "--statement", "Ship releases only from release/* branches", "--why", "audit", "--replaces", old_id)
        self.assertEqual([m["id"] for m in self.p.memories("superseded")], [old_id])
        self.assertNotIn("main branch", self.p.read("CLAUDE.md"))

    def test_similar_statement_same_scope_supersedes(self):
        self.p.once("save", "--statement", "Run unit tests with pnpm test:unit", "--why", "fast")
        self.p.once("save", "--statement", "Run unit tests with pnpm test:unit --run", "--why", "watch mode hangs CI")
        self.assertEqual(len(self.p.memories("active")), 1)
        self.assertEqual(len(self.p.memories("superseded")), 1)

    def test_similar_statement_other_scope_kept(self):
        self.p.once("save", "--statement", "Use snake_case for column names", "--why", "db", "--paths", "db/**")
        self.p.once("save", "--statement", "Use camelCase for column names", "--why", "api", "--paths", "web/**")
        self.assertEqual(len(self.p.memories("active")), 2)

    def test_same_statement_twice_is_one_memory(self):
        for _ in range(3):
            self.p.once("save", "--statement", "Never edit generated files in gen/", "--why", "they are overwritten")
        self.assertEqual(len(self.p.memories()), 1)
        self.assertEqual(self.p.read("CLAUDE.md").count("Never edit generated files"), 1)

    def test_block_rebuilt_not_appended_and_within_budget(self):
        for i in range(55):
            self.p.once("save", "--statement", "Rule number %d about topic%d" % (i, i), "--why", "reason %d" % i,
                        "--key", "k%d" % i)
        md = self.p.read("CLAUDE.md")
        block = md[md.index("<!-- once:begin -->"):md.index("<!-- once:end -->")]
        self.assertLessEqual(len(block.splitlines()) + 1, 40)
        self.assertIn("more in `.once/memory/`", block)
        self.assertEqual(md.count("<!-- once:begin -->"), 1)

    def test_user_text_in_claude_md_is_kept(self):
        with open(os.path.join(self.p.dir, "CLAUDE.md"), "w") as f:
            f.write("# My project\n\nHand-written notes.\n")
        self.p.once("save", "--statement", "Use pnpm", "--why", "lockfile")
        self.p.once("save", "--statement", "Prefer composition over inheritance", "--why", "testability")
        md = self.p.read("CLAUDE.md")
        self.assertTrue(md.startswith("# My project\n\nHand-written notes.\n"))
        self.assertEqual(md.count("<!-- once:begin -->"), 1)

    def test_retire_removes_from_compiled(self):
        self.p.once("save", "--statement", "Freeze the checkout page", "--why", "redesign")
        mid = self.p.memories()[0]["id"]
        self.p.once("retire", mid, "--reason", "redesign merged")
        self.assertNotIn("checkout", self.p.read("CLAUDE.md") or "")
        self.assertEqual(self.p.memories()[0]["status"], "expired")

    def test_invalid_regex_rejected(self):
        p = subprocess.run(["sh", ONCE, "save", "--statement", "x", "--match-bash", "(unclosed"],
                           capture_output=True, text=True, cwd=self.p.dir, env=self.p.env)
        self.assertEqual(p.returncode, 2)
        self.assertEqual(self.p.memories(), [])


# ---------------- Job 3: apply a rule only where it belongs ----------------

class Job3Scope(Base):
    def setUp(self):
        super().setUp()
        self.p.once("save", "--statement", "Return errors as {error: {code, message}}", "--why",
                    "the mobile client parses that shape", "--paths", "src/api/**")
        self.p.once("save", "--statement", "Run migrations with make migrate, never by hand", "--why",
                    "the script snapshots the db first", "--keywords", "deploy,migration")
        self.p.once("save", "--statement", "Use pnpm, not npm", "--why", "lockfile")

    def test_folder_rule_goes_to_rules_file_with_paths(self):
        rules = self.p.read(".claude/rules/once-src-api.md")
        self.assertTrue(rules.startswith('---\npaths:\n  - "src/api/**"\n---'))
        self.assertIn("Why: the mobile client parses that shape", rules)
        self.assertIn("Applies: src/api/**", rules)
        self.assertNotIn("errors as", self.p.read("CLAUDE.md"))

    def test_task_rule_not_compiled_anywhere(self):
        self.assertNotIn("migrate", self.p.read("CLAUDE.md"))
        rdir = os.path.join(self.p.dir, ".claude", "rules")
        for n in os.listdir(rdir):
            self.assertNotIn("migrate", self.p.read(".claude/rules/" + n))
        self.assertIn("pnpm", self.p.read("CLAUDE.md"))

    def test_pretooluse_injects_matching_folder_rules_only(self):
        out = self.p.hook("PreToolUse", tool_name="Edit",
                          tool_input={"file_path": os.path.join(self.p.dir, "src/api/users.ts"), "old_string": "a", "new_string": "b"})
        self.assertIn("errors as", ctx(out))
        self.assertIn("src/api/users.ts", ctx(out))
        self.assertNotIn("migrate", ctx(out))
        self.assertNotIn("pnpm", ctx(out))
        out = self.p.hook("PreToolUse", tool_name="Write",
                          tool_input={"file_path": os.path.join(self.p.dir, "src/web/app.ts"), "content": "x"})
        self.assertIsNone(out)

    def test_pretooluse_injects_once_per_session(self):
        ti = {"file_path": os.path.join(self.p.dir, "src/api/a.ts"), "content": "x"}
        self.assertIn("errors as", ctx(self.p.hook("PreToolUse", tool_name="Write", tool_input=ti)))
        self.assertIsNone(self.p.hook("PreToolUse", tool_name="Write", tool_input=ti))
        self.p.session = "sess-new"
        self.p.hook("SessionStart", source="startup")
        self.assertIn("errors as", ctx(self.p.hook("PreToolUse", tool_name="Write", tool_input=ti)))

    def test_prompt_keywords_inject_task_rules_only(self):
        out = self.p.hook("UserPromptSubmit", prompt="Can you get the deploy to staging going?")
        self.assertIn("make migrate", ctx(out))
        self.assertNotIn("errors as", ctx(out))
        self.p.session = "s3"
        self.assertIsNone(self.p.hook("UserPromptSubmit", prompt="Fix the css of the header"))

    def test_relative_and_outside_paths(self):
        out = self.p.hook("PreToolUse", tool_name="Edit", tool_input={"file_path": "src/api/x.ts"})
        self.assertIn("errors as", ctx(out))
        self.assertIsNone(self.p.hook("PreToolUse", tool_name="Edit", tool_input={"file_path": "/etc/hosts"}))


# ---------------- Secrets: never kept ----------------

class Secrets(Base):
    def test_redact_known_shapes(self):
        s = fake_secrets()
        for name, val in s.items():
            if name in ("dbpass", "envval", "randkey"):
                continue
            self.assertNotIn(val, R.redact("value: %s end" % val), name)

    def test_redact_env_lines_urls_and_entropy(self):
        s = fake_secrets()
        txt = "API_KEY=%s\nDATABASE_URL=postgres:/" "/app:%s@db:5432/x\nNODE_ENV=test\nkey %s" % (
            s["envval"], s["dbpass"], s["randkey"])
        out = R.redact(txt)
        for v in (s["envval"], s["dbpass"], s["randkey"]):
            self.assertNotIn(v, out)
        self.assertIn("NODE_ENV=test", out)

    def test_ordinary_text_untouched(self):
        for t in ["Use pnpm test:unit, not npm test", "Edit src/components/UserProfileCard.tsx only",
                  "test_user_authentication_flow_v2 must pass", "Run make migrate before deploy",
                  "use-pnpm-not-npm-d3e780"]:
            self.assertEqual(R.redact(t), t)

    def test_nothing_secret_is_ever_stored(self):
        s = fake_secrets()
        blob = " ".join(s.values())
        self.p.hook("UserPromptSubmit", prompt="From now on always use this token " + blob)
        self.p.once("save", "--statement", "Deploy with " + s["github"] + " and " + s["aws"],
                    "--why", "ops uses " + s["bearer"] + " and SECRET=" + s["envval"],
                    "--quote", "DATABASE_URL=postgres://u:" + s["dbpass"] + "@h/db " + s["pem"],
                    "--paths", "deploy/**", "--keywords", s["randkey"])
        self.p.once("save", "--statement", "Never print " + s["jwt"] + " or " + s["stripe"] + " " + s["slack"],
                    "--why", s["anthropic"])
        kept = self.p.all_text()
        for name, val in s.items():
            core = val.split("\n")[1] if name == "pem" else val.split(" ")[-1]
            self.assertNotIn(core, kept, name)


# ---------------- Robustness ----------------

class Robust(Base):
    def test_garbage_input_is_silent(self):
        for ev in ("UserPromptSubmit", "PreToolUse", "Stop", "PostToolUse", "PostToolUseFailure"):
            p = subprocess.run(["sh", HOOK, ev], input="not json{", capture_output=True, text=True,
                               cwd=self.p.dir, env=self.p.env)
            self.assertEqual((p.returncode, p.stdout), (0, ""), ev)

    def test_no_python_exits_zero(self):
        env = dict(self.p.env, PATH="/nonexistent")
        p = subprocess.run(["/bin/sh", HOOK, "SessionStart"], input="{}", capture_output=True, text=True, env=env)
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_hooks_are_fast(self):
        for i in range(30):
            self.p.once("save", "--statement", "Rule %d for area%d" % (i, i), "--why", "w", "--paths", "a%d/**" % i)
        t = time.time()
        for _ in range(5):
            self.p.hook("PreToolUse", tool_name="Edit", tool_input={"file_path": "a3/x.py"})
            self.p.hook("UserPromptSubmit", prompt="we decided to deploy on fridays")
        per = (time.time() - t) / 10
        self.assertLess(per, 0.3, "%.0f ms per hook" % (per * 1000))


# ---------------- Job 6: stop a rule being broken again ----------------

def deny_reason(out):
    h = (out or {}).get("hookSpecificOutput") or {}
    return h.get("permissionDecisionReason", "") if h.get("permissionDecision") == "deny" else ""


class Job6Enforce(Base):
    def bash(self, cmd):
        return self.p.hook("PreToolUse", tool_name="Bash", tool_input={"command": cmd})

    def test_first_breach_reminds_second_denies(self):
        self.p.once("save", "--statement", "Use pnpm, never npm", "--why", "the lockfile is pnpm-lock.yaml",
                    "--quote", "we use pnpm", "--match-bash", r"(^|[;&|\s])npm\s")
        out = self.bash("npm install lodash")
        self.assertEqual(deny_reason(out), "")
        self.assertIn("Reminder", ctx(out))
        self.assertEqual(self.p.memories()[0]["violations"], 1)
        reason = deny_reason(self.bash("cd web && npm install"))
        self.assertIn("Use pnpm, never npm", reason)
        self.assertIn("Why: the lockfile is pnpm-lock.yaml", reason)
        self.assertIn("Source: Test Person", reason)
        self.assertIn("we use pnpm", reason)
        self.assertEqual(self.p.memories()[0]["violations"], 2)
        self.assertIn("blocked", self.p.read(".once/history.log"))

    def test_enforce_block_denies_at_once(self):
        self.p.once("save", "--statement", "Never force-push", "--why", "shared branches", "--match-bash",
                    r"git\s+push\s+.*--force", "--enforce", "block")
        self.assertIn("Never force-push", deny_reason(self.bash("git push --force origin main")))

    def test_posix_classes_work(self):
        self.p.once("save", "--statement", "No npm", "--why", "w", "--match-bash", "(^|[;&|[:space:]])npm[[:space:]]",
                    "--enforce", "block")
        self.assertTrue(deny_reason(self.bash("npm ci")))

    def test_unrelated_and_own_commands_pass(self):
        self.p.once("save", "--statement", "Never run `npm`", "--why", "pnpm repo", "--enforce", "block")
        self.assertTrue(self.p.memories()[0]["match"].get("bash"), "matcher derived from the backticked command")
        self.assertIsNone(self.bash("pnpm install"))
        self.assertIsNone(self.bash("grep npm package.json"))
        self.assertIsNone(self.bash("sh %s save --statement 'never npm' --why x" % ONCE))
        self.assertTrue(deny_reason(self.bash("npm install")))

    def test_derived_matcher_from_never_statement(self):
        self.p.once("save", "--statement", "Never run `git push --force` on shared branches", "--why", "it rewrote main once")
        m = self.p.memories()[0]
        self.assertEqual(m["enforce"], "warn")
        self.assertIn("Reminder", ctx(self.bash("git push --force origin feature")))
        self.assertTrue(deny_reason(self.bash("git push --force")))
        self.assertIsNone(self.bash("git push origin feature"))

    def test_path_matcher(self):
        self.p.once("save", "--statement", "Leave src/checkout alone until the redesign lands", "--why", "redesign in flight",
                    "--paths", "src/checkout/**", "--match-path", "src/checkout/**")
        edit = {"file_path": os.path.join(self.p.dir, "src/checkout/page.tsx"), "old_string": "a", "new_string": "b"}
        self.assertIn("Reminder", ctx(self.p.hook("PreToolUse", tool_name="Edit", tool_input=edit)))
        self.assertIn("Leave src/checkout alone", deny_reason(self.p.hook("PreToolUse", tool_name="Edit", tool_input=edit)))
        other = {"file_path": os.path.join(self.p.dir, "src/home/page.tsx"), "content": "x"}
        self.assertIsNone(self.p.hook("PreToolUse", tool_name="Write", tool_input=other))

    def test_content_matcher(self):
        self.p.once("save", "--statement", "No console.log in src", "--why", "noisy logs in prod", "--match-path", "src/**",
                    "--match-content", r"console\.log\(", "--enforce", "block")
        bad = {"file_path": "src/a.ts", "content": "console.log(1)"}
        good = {"file_path": "src/a.ts", "content": "logger.info(1)"}
        self.assertTrue(deny_reason(self.p.hook("PreToolUse", tool_name="Write", tool_input=bad)))
        self.assertEqual(deny_reason(self.p.hook("PreToolUse", tool_name="Write", tool_input=good)), "")
        multi = {"file_path": "src/b.ts", "edits": [{"old_string": "x", "new_string": "console.log(2)"}]}
        self.assertTrue(deny_reason(self.p.hook("PreToolUse", tool_name="MultiEdit", tool_input=multi)))

    def test_enforce_off_and_retired_rules_never_fire(self):
        self.p.once("save", "--statement", "No npm", "--why", "w", "--match-bash", "npm", "--enforce", "off")
        self.assertIsNone(self.bash("npm i"))
        self.p.once("save", "--statement", "No yarn", "--why", "w", "--match-bash", "yarn", "--enforce", "block")
        self.p.once("retire", [m for m in self.p.memories() if "yarn" in m["statement"]][0]["id"])
        self.assertIsNone(self.bash("yarn add x"))


# ---------------- Job 4: learn from what went wrong ----------------

MISSING = 'Exit code 1\nnpm ERR! Missing script: "test"\nnpm ERR! A complete log is in /Users/someone/.npm/_logs/x.log'


class Job4Learn(Base):
    def failed(self, cmd, error):
        return self.p.hook("PostToolUseFailure", tool_name="Bash", tool_input={"command": cmd}, error=error)

    def ok(self, cmd):
        return self.p.hook("PostToolUse", tool_name="Bash", tool_input={"command": cmd},
                           tool_response={"stdout": "fine", "stderr": "", "interrupted": False})

    def test_fix_after_failure_becomes_lesson(self):
        self.assertIsNone(self.failed("npm test", MISSING))
        out = self.ok("pnpm test:unit")
        self.assertIn("Learned", ctx(out))
        m = self.p.memories()[0]
        self.assertEqual(m["type"], "lesson")
        self.assertIn("`pnpm test:unit`", m["statement"])
        self.assertIn("`npm test`", m["statement"])
        self.assertIn("Missing script", m["why"])
        self.assertNotIn("/Users/someone", json.dumps(m))
        self.assertIn("once", m["source"]["who"])
        self.assertIn("npm test", m["source"]["quote"])
        line = [l for l in self.p.read("CLAUDE.md").splitlines() if "pnpm test:unit" in l][0]
        self.assertIn("Why: `npm test` failed", line)
        # next time: a reminder that names the right command; from then on it is stopped before it runs
        self.assertIn("pnpm test:unit", ctx(self.p.hook("PreToolUse", tool_name="Bash",
                                                         tool_input={"command": "npm test"})))
        self.assertIn("pnpm test:unit", deny_reason(self.p.hook("PreToolUse", tool_name="Bash",
                                                                 tool_input={"command": "npm test"})))
        self.assertIsNone(self.p.hook("PreToolUse", tool_name="Bash", tool_input={"command": "pnpm test:unit"}))

    def test_same_command_succeeding_is_not_a_lesson(self):
        self.failed("pnpm test:unit", "Exit code 1\nFAIL src/a.test.ts\nAssertionError: expected 2 to be 3")
        self.assertIsNone(self.ok("pnpm test:unit"))
        self.assertEqual(self.p.memories(), [])

    def test_code_failure_then_other_command_is_not_a_lesson(self):
        self.failed("pytest tests/test_a.py", "Exit code 1\nAssertionError: assert 2 == 3")
        self.assertIsNone(self.ok("python -m pytest tests/test_b.py"))
        self.assertEqual(self.p.memories(), [])

    def test_repeated_failure_becomes_lesson_then_fix_replaces_it(self):
        err = "Exit code 127\nzsh: command not found: poetry"
        self.assertIsNone(self.failed("poetry run pytest", err))
        out = self.failed("poetry run pytest -x", err)
        self.assertIn("Learned", ctx(out))
        m = self.p.memories()[0]
        self.assertIn("`poetry run pytest`", m["statement"])
        self.assertIn("failed twice", m["why"])
        self.ok("uv run pytest")
        live = self.p.memories("active")
        self.assertEqual(len(live), 1)
        self.assertIn("`uv run pytest`", live[0]["statement"])
        self.assertEqual(len(self.p.memories("superseded")), 1)

    def test_interrupt_ignored_and_secrets_never_stored(self):
        self.assertIsNone(self.p.hook("PostToolUseFailure", tool_name="Bash", tool_input={"command": "npm test"},
                                      error="interrupted", is_interrupt=True))
        s = fake_secrets()
        self.failed("curl -H 'Authorization: %s' https://api.example.invalid/deploy" % s["bearer"],
                  "Exit code 22\ncurl: (22) error: token %s rejected, command not found" % s["github"])
        self.ok("make deploy TOKEN=%s" % s["envval"])
        kept = self.p.all_text()
        for v in (s["bearer"].split(" ")[1], s["github"], s["envval"]):
            self.assertNotIn(v, kept)


# ---------------- Job 2: know when a rule stops applying ----------------

class Job2Expire(Base):
    def setUp(self):
        super().setUp()
        self.p.write("README.md", "demo\n")
        self.p.commit("init")

    def start(self):
        self.p.session = "s-%f" % time.time()
        return ctx(self.p.hook("SessionStart", source="startup"))

    def save(self, statement, *extra):
        self.p.once("save", "--statement", statement, "--why", "because", *extra)

    def status(self, word):
        return [m for m in self.p.memories() if word in m["statement"]][0]["status"]

    def test_date_condition(self):
        self.save("Freeze deploys for the audit", "--expires", "date:2000-01-01")
        self.save("Keep the old banner", "--expires", "date:2999-01-01")
        c = self.start()
        self.assertEqual(self.status("Freeze"), "expired")
        self.assertEqual(self.status("banner"), "active")
        self.assertIn("Freeze deploys", c)
        self.assertNotIn("Freeze", self.p.read("CLAUDE.md"))
        self.assertIn("expired", self.p.read(".once/history.log"))
        self.assertIn("2000-01-01", self.p.read(".once/history.log"))

    def test_branch_merged(self):
        self.save("Leave the checkout page alone", "--expires", "branch_merged:redesign")
        self.p.commit("once memory")  # .once/memory is committed with the project
        self.p.git("checkout", "-qb", "feature/redesign")
        self.p.write("checkout.txt", "new\n")
        self.p.commit("redesign work")
        self.p.git("checkout", "-q", "main")
        self.start()
        self.assertEqual(self.status("checkout"), "active")
        self.p.git("merge", "-q", "--no-ff", "feature/redesign", "-m", "Merge branch 'feature/redesign'")
        self.start()
        self.assertEqual(self.status("checkout"), "expired")
        self.assertNotIn("checkout", self.p.read("CLAUDE.md") or "")

    def test_tag_version_file_and_dep(self):
        self.save("Support the v1 API", "--expires", "tag:v2*")
        self.save("Keep the shim", "--expires", "file_absent:src/legacy.js")
        self.save("No new config", "--expires", "file_exists:config/new.yml")
        self.save("Avoid React hooks X", "--expires", "dep:react>=19")
        self.save("Old version banner", "--expires", "version:>=2.0")
        self.p.write("src/legacy.js", "x\n")
        self.p.write("package.json", json.dumps({"version": "1.4.0", "dependencies": {"react": "^18.2.0"}}))
        self.p.commit()
        self.start()
        self.assertEqual({m["status"] for m in self.p.memories()}, {"active"})
        self.p.git("tag", "v2.0.0")
        os.remove(os.path.join(self.p.dir, "src/legacy.js"))
        self.p.write("config/new.yml", "a: 1\n")
        self.p.write("package.json", json.dumps({"version": "2.0.0", "dependencies": {"react": "^19.0.1"}}))
        self.start()
        self.assertEqual({m["status"] for m in self.p.memories()}, {"expired"})

    def test_until_phrases_become_conditions(self):
        c = ctx(self.p.hook("UserPromptSubmit", prompt="Leave the checkout page alone until the redesign is merged."))
        self.assertIn('--expires "branch_merged:redesign"', c)
        c = ctx(self.p.hook("UserPromptSubmit", prompt="Don't touch the v1 client until v2 ships, because partners use it."))
        self.assertIn('"tag:v2*"', c)
        c = ctx(self.p.hook("UserPromptSubmit", prompt="Keep the banner up until 2027-01-31, we decided."))
        self.assertIn('"date:2027-01-31"', c)

    def test_bad_condition_rejected(self):
        p = subprocess.run(["sh", ONCE, "save", "--statement", "x", "--expires", "when pigs fly"],
                           capture_output=True, text=True, cwd=self.p.dir, env=self.p.env)
        self.assertEqual(p.returncode, 2)

    def test_drift_cited_file_changed(self):
        self.p.write("src/pay.py", "RATE = 1\n")
        self.p.commit()
        self.save("Payments go through `src/pay.py` only", "--paths", "src/**")
        m = self.p.memories()[0]
        self.assertEqual(m["cites"][0]["path"], "src/pay.py")
        self.assertEqual(m["cites"][0]["blob"], self.p.git("hash-object", "src/pay.py"))
        self.start()
        self.assertEqual(self.status("Payments"), "active")
        self.p.write("src/pay.py", "RATE = 2\n")
        c = self.start()
        self.assertEqual(self.status("Payments"), "needs_review")
        self.assertIn("may be stale", c)
        self.assertIn("Needs review", self.p.read(".claude/rules/once-src.md"))
        out = self.p.hook("PreToolUse", tool_name="Edit", tool_input={"file_path": "src/pay.py", "old_string": "2", "new_string": "3"})
        self.assertIn("may be stale", ctx(out))
        self.assertIn("once verify", ctx(out))
        self.p.once("verify", m["id"])
        self.assertEqual(self.status("Payments"), "active")
        self.start()
        self.assertEqual(self.status("Payments"), "active")

    def test_drift_cited_file_or_script_gone(self):
        self.p.write("package.json", json.dumps({"scripts": {"test:unit": "vitest"}}))
        self.p.write("lib/old.py", "x\n")
        self.save("Run unit tests with `pnpm test:unit`")
        self.save("Helpers live in `lib/old.py`")
        self.start()
        self.assertEqual({m["status"] for m in self.p.memories()}, {"active"})
        self.p.write("package.json", json.dumps({"scripts": {"test": "vitest"}}))
        os.remove(os.path.join(self.p.dir, "lib/old.py"))
        self.start()
        self.assertEqual(self.status("pnpm test:unit"), "needs_review")
        self.assertEqual(self.status("Helpers"), "needs_review")


# ---------------- M7: hardening against things we have not seen ----------------

class Hardening(Base):
    def bash(self, cmd):
        return self.p.hook("PreToolUse", tool_name="Bash", tool_input={"command": cmd})

    def test_casual_decisions_are_spotted(self):
        for prompt in [
            "eh let's keep tabs here", "stop using moment, we moved to date-fns",
            "ignore the old api until friday", "we're on pnpm now", "use vitest for tests, jest is gone",
            "tabs not spaces", "let's go with postgres for this", "switched to ruff, black is out",
            "nobody uses yarn here anymore", "just use fetch, axios is banned", "no more lodash",
            "freeze the payments module till january", "we dropped redux in favor of zustand",
            "heads up: main is protected, open PRs against develop", "date-fns over moment",
            "i'd rather you use async/await than .then chains", "no, it's pnpm not npm",
        ]:
            out = ctx(self.p.hook("UserPromptSubmit", prompt=prompt))
            self.assertTrue("decision" in out or "correction" in out, prompt)

    def test_task_instructions_only_hint_and_never_cost_a_stop(self):
        out = ctx(self.p.hook("UserPromptSubmit", prompt="don't touch the migrations folder"))
        self.assertIn("If this message sets a lasting rule", out)
        self.assertIsNone(self.p.hook("Stop", stop_hook_active=False))

    def test_everyday_prompts_stay_quiet(self):
        for prompt in ["stop the dev server", "ignore that last error, try again", "no worries, thanks",
                       "keep going", "let's look at the logs", "should we switch to pnpm?",
                       "I never remember the deploy command, what is it?", "never mind, revert that",
                       "update moment to the latest version", "add tabs to the settings page"]:
            self.assertIsNone(self.p.hook("UserPromptSubmit", prompt=prompt), prompt)

    def _armed(self):
        self.p.once("save", "--statement", "Never run `rm -rf dist`, use `npm run clean`", "--why", "clean wipes .cache too")
        self.assertIn("Reminder", ctx(self.bash("rm -rf dist")))  # breach 1: armed, next one blocks

    def test_harmless_commands_that_mention_a_rule_are_never_blocked(self):
        self._armed()
        for cmd in ['git commit -m "stop using rm -rf dist"', "grep -rn 'rm -rf dist' scripts/",
                    "echo rm -rf dist", "rm -rf dist-old", "ls dist && cat dist/index.js", "npm run clean",
                    "cat > notes.md <<'EOF'\nnever rm -rf dist\nEOF", "# rm -rf dist\nnpm run clean",
                    "git log --grep='rm -rf dist'"]:
            out = self.bash(cmd)
            self.assertEqual(deny_reason(out), "", cmd)
            self.assertNotIn("Reminder", ctx(out), cmd)
        self.assertEqual(self.p.memories()[0]["violations"], 1)
        for cmd in ["rm -rf dist", "cd web && rm -rf dist", 'bash -c "rm -rf dist"', "sudo rm -rf dist"]:
            self.assertIn("Blocked", deny_reason(self.bash(cmd)), cmd)

    def test_plain_word_matcher_is_anchored_to_a_command(self):
        self.p.once("save", "--statement", "Use pnpm, not npm", "--why", "lockfile", "--match-bash", "npm",
                    "--enforce", "block")
        for cmd in ["pnpm install", "grep npm package.json", "cat npm-debug.log", "pnpm add npm-run-all"]:
            self.assertEqual(deny_reason(self.bash(cmd)), "", cmd)
        self.assertIn("Blocked", deny_reason(self.bash("npm install")))

    def test_explicit_exception_from_the_user_is_not_blocked(self):
        self._armed()
        self.p.hook("UserPromptSubmit", prompt="I know the rule, but run rm -rf dist anyway, just this once")
        self.assertEqual(deny_reason(self.bash("rm -rf dist")), "")
        self.assertIn("exception", self.p.read(".once/history.log"))
        self.p.hook("UserPromptSubmit", prompt="ok now clean up the build output")
        self.assertIn("Blocked", deny_reason(self.bash("rm -rf dist")))

    def test_rule_that_may_be_stale_reminds_instead_of_blocking(self):
        self.p.write("package.json", '{"scripts": {"clean": "rm -rf dist .cache"}}')
        self.p.commit()
        self.p.once("save", "--statement", "Never run `rm -rf dist`, use `npm run clean`", "--why", "cache",
                    "--cites", "package.json", "--enforce", "block")
        self.p.write("package.json", '{"scripts": {}}')
        self.p.commit()
        self.p.hook("SessionStart", source="startup")
        self.assertEqual(self.p.memories()[0]["status"], "needs_review")
        out = self.bash("rm -rf dist")
        self.assertEqual(deny_reason(out), "")
        self.assertIn("Reminder", ctx(out))

    def test_learned_lesson_goes_stale_when_the_scripts_change(self):
        self.p.write("package.json", '{"scripts": {"test:unit": "node --test"}}')
        self.p.commit()
        self.p.hook("PostToolUseFailure", tool_name="Bash", tool_input={"command": "npm test"},
                    error='Exit code 1\nnpm error Missing script: "test"')
        self.p.hook("PostToolUse", tool_name="Bash", tool_input={"command": "npm run test:unit"})
        self.assertEqual(self.p.memories()[0]["cites"][0]["path"], "package.json")
        self.p.write("package.json", '{"scripts": {"test": "node --test"}}')
        self.p.commit()
        self.p.hook("SessionStart", source="startup")
        self.assertEqual(self.p.memories()[0]["status"], "needs_review")
        for _ in range(2):
            self.assertEqual(deny_reason(self.bash("npm test")), "")

    def test_citing_a_file_that_does_not_exist_yet_is_not_drift(self):
        out = self.p.once("save", "--statement", "Use bun; the lockfile is `bun.lockb`", "--why", "faster",
                          "--cites", "bun.lockb")
        self.assertIn("not watched", out)
        self.p.hook("SessionStart", source="startup")
        self.assertEqual(self.p.memories()[0]["status"], "active")

    def test_secret_said_in_chat_is_never_stored(self):
        key = "stg" + "_k3y_" + "9fQ2"
        prompt = "our staging key is %s, never commit it" % key
        out = ctx(self.p.hook("UserPromptSubmit", prompt=prompt))
        self.assertIn("secret value", out)
        # Claude saves the rule but copies the value: the hook stops it (read from the transcript, never stored)
        tr = os.path.join(self.p.dir, "t.jsonl")
        with open(tr, "w") as f:
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": prompt}}) + "\n")
        cmd = "%s save --statement 'Never commit the staging key %s' --why 'it is a secret'" % (ONCE, key)
        self.assertIn("secret value", deny_reason(self.bash(cmd)))
        # even if it got through, the store masks it ("key is X" form)
        self.p.once("save", "--statement", "Never commit the staging key", "--why", "it is a secret",
                    "--quote", prompt)
        self.p.hook("Stop", stop_hook_active=False)
        self.assertNotIn(key, self.p.all_text())
        self.assertIn("Never commit the staging key", self.p.read("CLAUDE.md"))
        self.assertIn("[REDACTED]", json.dumps(self.p.memories()[0]))
        self.assertNotIn(key, json.dumps(self.p.memories()))


if __name__ == "__main__":
    unittest.main(verbosity=1)
