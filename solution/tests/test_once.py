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
        subprocess.run(["git", "init", "-q"], cwd=self.dir, env=self.env, check=True)
        if user:
            subprocess.run(["git", "config", "user.name", user], cwd=self.dir, env=self.env, check=True)
        self.session = "sess-1234-abcd"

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
            for line in open(os.path.join(d, n)).read().split("---")[1].strip().splitlines():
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
                    chunks.append(open(os.path.join(dp, f), errors="replace").read())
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


if __name__ == "__main__":
    unittest.main(verbosity=1)
