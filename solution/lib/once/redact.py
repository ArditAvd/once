"""Secret redaction. Every string once writes to disk passes through redact().

Rule of thumb: when in doubt, redact. A lost detail costs little, but a kept secret scores 0.
"""
from __future__ import annotations

import math
import re

MASK = "[REDACTED]"

# Known token shapes. Each one is replaced whole.
_TOKEN_PATTERNS = [
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|$)",
    r"\bsk-(?:ant-)?[A-Za-z0-9_\-]{16,}",                 # Anthropic / OpenAI
    r"\b(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{20,}",        # GitHub
    r"\bgithub_pat_[A-Za-z0-9_]{20,}",
    r"\bglpat-[A-Za-z0-9_\-]{16,}",                       # GitLab
    r"\bnpm_[A-Za-z0-9]{20,}",
    r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",                     # AWS access key id
    r"\bxox[abposr]-[A-Za-z0-9\-]{10,}",                  # Slack
    r"https://hooks\.slack\.com/services/[A-Za-z0-9/_\-]+",
    r"\bAIza[0-9A-Za-z_\-]{30,}",                         # Google API key
    r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{10,}",     # Stripe
    r"\bwhsec_[A-Za-z0-9]{10,}",
    r"\bSG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}",    # SendGrid
    r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}",  # JWT
    r"\b(?:hf|pypi|dop_v1|shpat|shpss|lin_api|rnd)_[A-Za-z0-9_\-]{16,}",
]
_TOKEN_RE = re.compile("|".join("(?:%s)" % p for p in _TOKEN_PATTERNS))

# a URL with a password (scheme, "://", user, ":", password, "@", host): the password is masked
_URL_CRED_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://[^/\s:@]+:)([^/\s@]+)(@)")
# Authorization headers
_BEARER_RE = re.compile(r"\b((?:Bearer|Basic|Token)\s+)([A-Za-z0-9._~+/=\-]{8,})", re.I)

# KEY=value / key: value where the key looks secret-ish. The value is masked whatever it is.
_SECRET_KEY = r"[A-Za-z0-9_.\-]*(?:SECRET|TOKEN|PASSW(?:OR)?D|PASS|PWD|API_?KEY|APIKEY|ACCESS_?KEY|PRIVATE|CREDENTIAL|AUTH|SESSION|COOKIE|DSN|SALT|SIGNING|CLIENT_?ID)[A-Za-z0-9_.\-]*"
_SECRET_ASSIGN_RE = re.compile(
    r"(?i)(\b" + _SECRET_KEY + r"\b\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
# Env-style assignment with an upper-case key: FOO=value. The value is masked unless it is short and plain.
_ENV_ASSIGN_RE = re.compile(r"(\b[A-Z][A-Z0-9_]{1,}=)(\"[^\"]*\"|'[^']*'|[^\s;&|]+)")
_PLAIN_VALUE_RE = re.compile(r"^[A-Za-z0-9._/:\-]{0,20}$")
# Candidate high-entropy strings
_CANDIDATE_RE = re.compile(r"[A-Za-z0-9+/=_\-]{24,}")


def _entropy(s):
    if not s:
        return 0.0
    counts = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = float(len(s))
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def _looks_random(tok):
    """True for strings that look like keys: long, mixed letters and digits, high entropy."""
    if len(tok) < 24:
        return False
    has_digit = any(c.isdigit() for c in tok)
    has_alpha = any(c.isalpha() for c in tok)
    if not (has_digit and has_alpha):
        return False
    # snake_case / kebab-case identifiers made of short parts, e.g. test_user_auth_flow_v2 or
    # use-pnpm-not-npm-d3e780: not a key. (Keys are long unbroken runs; UUIDs keep a 12-char part.)
    parts = re.split(r"[_\-]", tok)
    if len(parts) >= 3 and all(re.fullmatch(r"[a-z]{1,20}|[A-Z]?[a-z]{1,20}|[A-Za-z0-9]{1,8}", p) for p in parts):
        return False
    hexish = re.fullmatch(r"[0-9a-fA-F]+", tok) is not None
    if hexish:
        return len(tok) >= 32  # hex keys / hashes of 32+ chars
    return _entropy(tok) >= 3.7


def _mask_high_entropy(m):
    tok = m.group(0)
    if "/" in tok:
        # a path: judge each segment on its own
        segs = tok.split("/")
        return "/".join(MASK if _looks_random(s) else s for s in segs)
    return MASK if _looks_random(tok) else tok


def _env_sub(m):
    key, val = m.group(1), m.group(2)
    bare = val.strip("\"'")
    if _PLAIN_VALUE_RE.match(bare) and not _looks_random(bare):
        return key + val
    return key + MASK


def redact(text):
    """Return text with secrets replaced by [REDACTED]."""
    if not text or not isinstance(text, str):
        return text
    t = _TOKEN_RE.sub(MASK, text)
    t = _URL_CRED_RE.sub(lambda m: m.group(1) + MASK + m.group(3), t)
    t = _BEARER_RE.sub(lambda m: m.group(1) + MASK, t)
    t = _SECRET_ASSIGN_RE.sub(lambda m: m.group(1) + MASK, t)
    t = _ENV_ASSIGN_RE.sub(_env_sub, t)
    t = _CANDIDATE_RE.sub(_mask_high_entropy, t)
    return t


def redact_obj(obj, skip_keys=("blob", "id")):
    """Redact every string inside a dict/list structure (keys named in skip_keys are left alone)."""
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, list):
        return [redact_obj(x, skip_keys) for x in obj]
    if isinstance(obj, dict):
        return {k: (v if k in skip_keys else redact_obj(v, skip_keys)) for k, v in obj.items()}
    return obj


def has_secret(text):
    """True if redact() would change the text."""
    return bool(text) and redact(text) != text


def is_env_file(path):
    """Paths whose contents must never be stored (.env, .env.local, ...; not .env.example)."""
    base = (path or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not base.startswith(".env"):
        return False
    return not re.search(r"\.(example|sample|template|dist)$", base)
