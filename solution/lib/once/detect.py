"""Spot decision and correction language in a prompt. A safety net only: the standing instruction
asks Claude to save decisions whatever the wording; this catches the common phrasings so they
are never missed."""
from __future__ import annotations

import re

_DECISION = [
    r"\b(?:let'?s|we'?ll|we will|we should|we must|you should|you must|please)\s+(?:always|never)\b",
    r"\b(?:always|never)\s+(?:use|run|call|commit|push|edit|touch|change|add|write|import|deploy|put|merge|"
    r"store|log|delete|remove|install|create|modify|rename|skip|mock|test)\b",
    r"\bwe(?:'ve| have)?\s+(?:decided|agreed|chose|chosen|settled on|are going with|go with|standardi[sz]ed on)\b",
    r"\b(?:i|we)\s+(?:decided|agreed)\b",
    r"\bfrom now on\b",
    r"\bgoing forward\b",
    r"\bfrom here on\b",
    r"\bas a rule\b",
    r"\bthe rule is\b",
    r"\bour (?:convention|policy|rule|standard) is\b",
    r"\b(?:don'?t|do not|never)\b[^.!?\n]{0,100}\bbecause\b",
    r"\buntil\b[^.!?\n]{0,80}\b(?:is |are |gets? |has been )?(?:merged|released|ships|shipped|lands|landed|done|"
    r"finished|out|live|over|migrated|deployed)\b",
    r"\b(?:leave|keep)\b[^.!?\n]{0,50}\b(?:alone|as is|as-is|untouched)\b",
    r"\bprefer\b[^.!?\n]{0,60}\b(?:over|to|instead of)\b",
    r"\bremember (?:that|to)\b",
    r"\bmake it a rule\b",
    r"\bin this (?:repo|project|codebase),? we\b",
]

_STRONG_CORRECTION = [
    r"^\s*(?:no|nope|nah|wrong|not quite|that'?s (?:not right|wrong|incorrect))\b[,.!:;\s]",
    r"^\s*actually,?\s+(?:we|it|you|that|this|the)\b",
    r"\bthat'?s not how we\b",
    r"\bwe don'?t do (?:it|that|things) that way\b",
]

_CORRECTION = [
    r"\bwe (?:use|don'?t use|never use)\b",
    r"\b(?:should|must) (?:be|use)\b[^.!?\n]{0,60}\b(?:not|instead of)\b",
    r"\binstead of\b",
]

_DECISION_RE = [re.compile(p, re.I) for p in _DECISION]
_CORRECTION_RE = [re.compile(p, re.I) for p in _CORRECTION]
_STRONG_RE = [re.compile(p, re.I) for p in _STRONG_CORRECTION]


def classify(prompt):
    """Return 'correction', 'decision' or None."""
    if not prompt:
        return None
    text = prompt.strip()
    if len(text) > 4000:  # long pastes: only look at the start
        text = text[:4000]
    if any(r.search(text) for r in _STRONG_RE):
        return "correction"
    if any(r.search(text) for r in _DECISION_RE):
        return "decision"
    if not _is_question(text) and any(r.search(text) for r in _CORRECTION_RE):
        return "correction"
    return None


_QUESTION_START = re.compile(
    r"^\s*(?:what|which|who|whom|whose|when|where|why|how|do|does|did|is|are|was|were|can|could|should|"
    r"would|will|have|has)\b", re.I)


def _is_question(text):
    """A plain question ("which package manager do we use?") states nothing: skip the loose patterns."""
    t = text.strip()
    return t.endswith("?") or bool(_QUESTION_START.match(t))


def keyword_hits(prompt, keywords):
    """Keywords found in the prompt as word starts ('deploy' matches 'deploying'), case-insensitive."""
    low = (prompt or "").lower()
    hits = []
    for k in keywords or []:
        k = k.strip().lower()
        if k and re.search(r"(?<![a-z0-9])" + re.escape(k), low):
            hits.append(k)
    return hits
