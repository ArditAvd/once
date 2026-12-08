"""Spot decision and correction language in a prompt. A safety net only: the standing instruction
asks Claude to save decisions whatever the wording; this catches the common phrasings (formal or
casual) so they are not missed.

classify() looks at each sentence on its own and skips questions. It returns:
- "correction": the user says Claude got the project wrong ("no, we use X");
- "decision":   clearly a standing rule ("from now on", "stop using X", "we moved to Y", "X is banned");
- "maybe":      reads like a rule but could be meant for this task only ("don't touch the migrations").
Decisions and corrections arm the Stop safety net; "maybe" only adds a hint, so a task-only
instruction never costs an extra turn.
"""
from __future__ import annotations

import re

_V = (r"(?:use|run|call|commit|push|edit|touch|change|add|write|import|deploy|put|merge|store|log|delete|"
      r"remove|install|create|modify|rename|skip|mock|test|upgrade|bump|hardcode|expose|return|throw|catch|"
      r"rely|depend|reach|bypass|disable|force|rebase|squash|amend|leave|keep|ship|release|publish|format|"
      r"name|hand.?roll|roll|query|call|fetch|send|access|read|depend)")

_DECISION = [
    # explicit time words
    r"\bfrom (?:now|here) on\b", r"\b(?:going|moving) forward\b", r"\bfrom today\b", r"\bhenceforth\b",
    r"\bfrom this point\b", r"\bany ?more\b(?!\s*(?:questions|ideas))", r"\bno longer\b",
    # always / never as a rule (not "I always forget", not "never mind")
    r"(?<!\bi )(?<!\bi'd )\balways\b(?!\s+(?:been|was|were|had|fails?|failing|crash))",
    r"(?<!\bi )\bnever\b(?!\s*mind)(?!\s+(?:been|was|were|had|worked|works|knew|heard|seen))",
    # decided / agreed / settled
    r"\b(?:we|i|team|they)(?:'ve| have)?\s+(?:decided|agreed|chose|chosen|settled on|standardi[sz]ed on|"
    r"went with|are going with|'re going with)\b",
    r"\b(?:as a rule|the rule is|rule of thumb|house rule|make it a rule|our (?:convention|policy|rule|standard|style) is)\b",
    r"\bremember (?:that|to)\b", r"\bkeep in mind\b", r"\bheads up\b", r"\bfyi\b", r"\bjust so you know\b",
    r"\bnote that\b", r"\bfor the record\b",
    # stop / quit / no more / drop / ban
    r"\b(?:stop|quit)\s+(?:using|doing|adding|writing|calling|importing|running|putting|committing|pushing|"
    r"creating|making|touching|editing|mocking|hardcoding|leaving|relying)\b",
    r"\bno more\s+\w", r"\bget rid of\b",
    r"\b(?:is|are)\s+(?:now\s+)?(?:out|gone|banned|deprecated|dead|forbidden|not allowed|off[ -]limits|"
    r"frozen|protected|read[ -]only|retired|legacy|obsolete|a no[ -]go|mandatory|required)\b",
    r"\b(?:banned|forbidden|not allowed|off[ -]limits|verboten)\b",
    # switched / moved / migrated / dropped
    r"\b(?:we|we've|we have|we're|we are|i|i've|team)\s+(?:now\s+)?(?:moved|migrated|switched|moving|"
    r"migrating|switching|dropped|dropping|replaced|ditched|retired|deprecated|standardi[sz]ed)\b",
    r"\b(?:we're|we are)\s+(?:on|using|a \S+ shop)\b",
    r"^\s*(?:switched|moved|migrated)\s+(?:to|from|over)\b", r"\bin favou?r of\b",
    r"\b(?:nobody|no one|noone)\s+(?:uses|runs|touches|writes)\b", r"\bwe (?:don'?t|do not|never) (?:use|do)\b",
    # preference
    r"\bprefer\b", r"\b(?:i'?d|we'?d) rather\b", r"\brather than\b",
    r"\b(?:stick|stay)\s+(?:with|to)\b",
    r"\b(?:let'?s|we'?ll|we will|we should|we must|you should|you must|please|pls|plz)\s+(?:always|never|"
    r"keep|go with|stick|stay|stop|switch|move|avoid|not|standardi[sz]e|use)\b",
    # "use X, not Y" / "X not Y" as a whole message
    r"\buse\s+\S+(?:\s\S+)?,?\s+not\s+\S+", r"^\s*[\w./@-]+(?:\s[\w./@-]+)?,?\s+(?:not|over|instead of)\s+[\w./@-]+\s*[.!]?\s*$",
    # temporary rules: "ignore X until friday", "freeze payments till january"
    r"\b(?:freeze|skip|ignore|pause|hold off(?: on)?|wait on|wait for|leave|park|avoid|don'?t touch|do not touch|"
    r"no changes to|block|disable)\b[^.!?\n]{0,80}\b(?:until|till|til|before)\b",
    r"\buntil\b[^.!?\n]{0,80}\b(?:is |are |gets? |has been )?(?:merged|released|ships|shipped|lands|landed|"
    r"done|finished|out|live|over|migrated|deployed|fixed)\b",
    r"\buntil further notice\b",
    r"\b(?:leave|keep)\b[^.!?\n]{0,50}\b(?:alone|as is|as-is|untouched|frozen)\b",
    r"\bkeep\b[^.!?\n]{0,40}\b(?:here|everywhere|consistent|snake_case|camelcase|kebab-case|pascalcase|"
    r"in sync|under \d+|below \d+|private|out of)\b",
    r"\b(?:don'?t|do not|never)\b[^.!?\n]{0,100}\bbecause\b",
    r"\bin this (?:repo|project|codebase|team|org)\b", r"\b(?:here|in here),? we\b",
    # obligations about the codebase
    r"\b(?:make sure|ensure)\b[^.!?\n]{0,60}\b(?:every|all|each|always|any)\b",
    r"\b(?:every|all|each)\s+(?:new\s+)?\w+(?:\s\w+)?\s+(?:must|should|need|needs|has to|have to|goes|go)\b",
]

_MAYBE = [
    r"\b(?:don'?t|do not|pls don'?t|please don'?t)\s+" + _V + r"\b",
    r"\bavoid\s+\w",
    r"\b(?:all|every)\s+\w+(?:\s\w+)?\s+(?:are|is)\s+(?!\w+ing\b)\w+",
    r"\bgo(?:es)? through\b[^.!?\n]{0,60}\bonly\b", r"\bonly\s+(?:use|run|via|through|with)\b",
    r"\b(?:must|has to|have to|needs? to)\b",
    r"\bput (?:new|all|every)\b",
]

_STRONG_CORRECTION = [
    r"^\s*(?:no|nope|nah|wrong|not quite|that'?s (?:not right|wrong|incorrect))\b(?!\s+(?:worries|problem|"
    r"thanks|need|rush|idea|luck|biggie|prob))[,.!:;\s]",
    r"^\s*actually,?\s+(?:we|it|you|that|this|the|our)\b",
    r"\bthat'?s not how we\b", r"\bwe don'?t do (?:it|that|things) (?:that way|like that)\b",
    r"\byou (?:keep|always) (?:using|doing|forgetting|adding|getting)\b",
    r"\bhow many times\b", r"\bi (?:already )?(?:told|said)\b[^.!?\n]{0,40}\b(?:use|not|don'?t|never|before)\b",
]

_CORRECTION = [
    r"\bwe (?:use|don'?t use|never use)\b",
    r"\b(?:should|must) (?:be|use)\b[^.!?\n]{0,60}\b(?:not|instead of)\b",
    r"\binstead of\b",
]

_C = lambda ps: [re.compile(p, re.I) for p in ps]  # noqa: E731
_DECISION_RE, _MAYBE_RE = _C(_DECISION), _C(_MAYBE)
_CORRECTION_RE, _STRONG_RE = _C(_CORRECTION), _C(_STRONG_CORRECTION)

_QUESTION_START = re.compile(
    r"^\s*(?:what|which|who|whom|whose|when|where|why|how|do|does|did|is|are|was|were|can|could|should|"
    r"would|will|have|has|shall|may|might|any idea|is there|are there)\b", re.I)
_STATED = re.compile(r"\b(?:from now on|going forward|always|never|we decided|no more|stop using)\b", re.I)


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?;\n])\s+|\n+|\s+-\s+|\s*(?:,\s*)?\bbut\b\s*", text) if s and s.strip()]


def _is_question(s):
    """A plain question ("which package manager do we use?") states nothing."""
    t = s.strip()
    if _QUESTION_START.match(t):
        return True
    return t.endswith("?") and not _STATED.search(t)


def classify(prompt):
    """Return 'correction', 'decision', 'maybe' or None."""
    if not prompt:
        return None
    text = prompt.strip()[:4000]  # long pastes: only look at the start
    if any(r.search(text) for r in _STRONG_RE):
        return "correction"
    sents = [s for s in _sentences(text) if not _is_question(s)]
    if any(r.search(s) for s in sents for r in _DECISION_RE):
        return "decision"
    if any(r.search(s) for s in sents for r in _CORRECTION_RE):
        return "correction"
    if any(r.search(s) for s in sents for r in _MAYBE_RE):
        return "maybe"
    return None


def keyword_hits(prompt, keywords):
    """Keywords found in the prompt as word starts ('deploy' matches 'deploying'), case-insensitive."""
    low = (prompt or "").lower()
    hits = []
    for k in keywords or []:
        k = k.strip().lower()
        if k and re.search(r"(?<![a-z0-9])" + re.escape(k), low):
            hits.append(k)
    return hits
