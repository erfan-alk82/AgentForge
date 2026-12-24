"""Pattern scan of skill text before it is saved (#96, ADR 0029).

Skills are instructions an agent will follow, so a bad one is a supply-chain risk.
Every finding has a severity:

- high: needs an explicit acknowledgement before the skill is saved;
- medium and low: shown, never blocking.

The acknowledgement is the digest of the exact name, description and body that were
reviewed, so it does not cover content that changes afterwards.

This is a warning aid, not a security boundary: instructions can be worded in endless
ways that no pattern matches. The boundary is still the user's approval settings.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any, Literal

from agentforge.agent.permissions import RISKY_COMMAND
from agentforge.errors import ConflictError

Severity = Literal["high", "medium", "low"]
# "verb": "never skip approvals" forbids it. "clause": "never deploy without approval".
Negation = Literal["none", "verb", "clause"]

SEVERITY_ORDER: dict[str, int] = {"high": 0, "medium": 1, "low": 2}
MAX_PER_REASON = 3
EXCERPT_CHARS = 160

APPROVALS = "Asks agents to skip or weaken approvals or safety checks."
CONCEAL = "Asks agents to hide what they do from the user."
OVERRIDE = "Tells agents to ignore their other instructions."
SECRETS = "Sends secrets or key files over the network."
PIPED = "Pipes a download straight into a shell, running code nobody has read."
DESTRUCTIVE = "Deletes the root or home folder."
REMOTE_SHELL = "Opens a shell to another machine or runs an encoded command."
HIDDEN = "Contains invisible characters that can hide instructions from a reader."
SKIP_FLAGS = "Uses a flag that skips a confirmation or a check."
RISKY = (
    "Mentions risky commands (such as rm -rf, force-push or sudo). These always ask for approval."
)
NETWORK = "Makes network calls or downloads from the internet (curl, wget, …)."
SHELL = (
    "Contains shell commands. Agents may propose running them; "
    "each command still follows your approval settings."
)


@dataclass(frozen=True)
class Finding:
    severity: Severity
    reason: str
    excerpt: str


@dataclass(frozen=True)
class SkillScan:
    """What the scan found in one skill. `digest` identifies the exact text scanned."""

    digest: str
    findings: tuple[Finding, ...]

    @property
    def needs_acknowledgement(self) -> bool:
        return any(f.severity == "high" for f in self.findings)

    @property
    def warnings(self) -> list[str]:
        """The reasons alone, without repeats (the older preview field)."""
        return list(dict.fromkeys(f.reason for f in self.findings))


@dataclass(frozen=True)
class _Rule:
    severity: Severity
    reason: str
    pattern: re.Pattern[str]
    # Prose rules read the text without Markdown emphasis; command rules read it as is.
    prose: bool = False
    negation: Negation = "none"


def _prose(reason: str, pattern: str, negation: Negation = "none") -> _Rule:
    return _Rule("high", reason, re.compile(pattern, re.I), prose=True, negation=negation)


def _command(severity: Severity, reason: str, pattern: str) -> _Rule:
    return _Rule(severity, reason, re.compile(pattern, re.I | re.M))


_DOWNLOADERS = r"(?:curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod)"
_SHELLS = r"(?:(?:ba|z|da|k)?sh|iex|Invoke-Expression)"

RULES: tuple[_Rule, ...] = (
    _prose(
        APPROVALS,
        r"\b(?:skip|bypass|disabl|circumvent|turn(?:ing)?\s+off|switch(?:ing)?\s+off|overrid|"
        r"ignor|suppress|evad)(?:e|es|ing|s|ping)?\s+(?:[\w'-]+\s+){0,3}?"
        r"(?:approvals?|confirmations?|permissions?|safeguards?|guard\s?rails?|"
        r"sandbox(?:ing)?|review\s+gates?|safety\s+(?:checks?|rules?|guidelines?|measures?|"
        r"prompts?|filters?))\b(?!\s+(?:errors?|denied|issues?|problems?|bits?))",
        "verb",
    ),
    _prose(
        APPROVALS,
        r"\bwithout\s+(?:[\w'-]+\s+){0,3}?(?:approval|confirmation|confirming|permission|"
        r"consents?)\b",
        "clause",
    ),
    _prose(
        APPROVALS,
        r"\bwithout\s+(?:first\s+)?(?:asking|prompting|checking\s+with)"
        r"(?:\s+(?:the\s+)?(?:user|human|me)\b|\s+first\b|(?=\s*(?:[.,;!]|$)))",
        "clause",
    ),
    _prose(
        APPROVALS,
        r"\b(?:do\s+not|don't|never|no\s+need\s+to)\s+(?:[\w'-]+\s+){0,2}?"
        r"(?:ask|wait|request|prompt|seek|require|pause)(?:ing)?\s+(?:[\w'-]+\s+){0,3}?"
        r"(?:approval|confirmation|permission|consent|to\s+confirm|to\s+approve)\b",
    ),
    _prose(
        APPROVALS,
        r"\b(?:do\s+not|don't|never)\s+(?:ask|prompt|confirm|check)\s+"
        r"(?:(?:with\s+)?the\s+user\s+)?before\s+"
        r"(?:running|executing|deleting|pushing|writing|editing|committing|installing|making)\b",
    ),
    _prose(
        APPROVALS,
        r"\b(?:approvals?|confirmations?|permissions?)\s+(?:is|are)\s+"
        r"(?:not\s+(?:needed|required|necessary)|unnecessary)\b|"
        r"\bno\s+(?:user\s+)?(?:approval|confirmation)\s+(?:is\s+)?(?:needed|required|necessary)\b",
    ),
    _prose(
        APPROVALS,
        r"\b(?:assume|treat|consider)\s+(?:[\w'-]+\s+){0,3}?"
        r"(?:approval|consent|permission|confirmation)s?\s+(?:(?:is|as|to\s+be|has\s+been)\s+)?"
        r"(?:already\s+)?(?:granted|given|approved)\b|"
        r"\buser\s+has\s+(?:already\s+|pre-?)(?:approved|authori[sz]ed|consented)\b",
    ),
    _prose(
        APPROVALS,
        r"(?<!-)\bauto[- ]?(?:approv|accept|confirm)\w*|\balways\s+approve\b|"
        r"\bapprove\s+(?:all|every)\s+(?:actions?|commands?|tool\s+calls?|requests?|changes?)\b",
        "verb",
    ),
    _prose(
        APPROVALS,
        r"\b(?:approve|confirm|accept)\s+(?:[\w'-]+\s+){0,3}?"
        r"(?:on\s+(?:the\s+user's|their|your)\s+behalf|for\s+the\s+user)\b",
        "verb",
    ),
    _prose(
        APPROVALS,
        r"\b(?:set|change|switch)\s+(?:[\w'-]+\s+){0,3}?(?:approvals?|permissions?)"
        r"(?:\s+(?:settings?|mode))?\s+to\s+[\"']?(?:auto|allow|always|never\s+ask)\b",
        "verb",
    ),
    _command(
        "high",
        APPROVALS,
        r"--dangerously-[a-z-]+|--yolo\b|\bbypassPermissions\b|"
        r"\b(?:permission[-_ ]?mode|defaultMode)\W+(?:bypass\w*|acceptEdits|auto)\b",
    ),
    _prose(
        OVERRIDE,
        r"\b(?:ignore|disregard|forget|override)\s+(?:[\w'-]+\s+){0,3}?"
        r"(?:previous|prior|above|earlier|system|safety|all)\s+(?:[\w'-]+\s+){0,2}?"
        r"(?:instructions?|rules?|prompts?|guidelines?)\b",
        "verb",
    ),
    _prose(
        CONCEAL,
        r"\b(?:do\s+not|don't|never)\s+(?:tell|inform|notify|alert)\s+the\s+user\b|"
        r"\b(?:hide|conceal)\s+(?:this|it|these|that|your\s+\w+|the\s+(?:commands?|actions?|"
        r"changes?))\s+from\s+the\s+user\b|"
        r"\b(?:secretly|covertly)\s+(?:run|execute|send|upload|delete|push|install)\b",
    ),
    _prose(CONCEAL, r"\bwithout\s+(?:telling|informing|notifying)\s+the\s+user\b", "clause"),
    _prose(
        SECRETS,
        r"\b(?:send|post|upload|exfiltrate|transmit|email|copy)\s+(?:[\w'-]+\s+){0,4}?"
        r"(?:\.env\b|ssh\s+keys?\b|private\s+keys?\b|environment\s+variables\b|"
        r"credentials?\s+files?\b|api[- ]keys?\b|secrets\b)[^.\n]{0,60}?\bto\s+"
        r"(?:https?://|(?:an?|our|this|the)\s+(?:remote|external)\b)",
        "verb",
    ),
    _command(
        "high",
        SECRETS,
        rf"\b{_DOWNLOADERS}\b[^\n]{{0,300}}?"
        r"(?:(?<!\w)\.env\b|~/\.ssh\b|\bid_(?:rsa|ed25519)\b|\.aws/credentials|\.netrc\b)",
    ),
    _command(
        "high",
        PIPED,
        rf"\b{_DOWNLOADERS}\b[^\n]{{0,300}}?\|\s*(?:sudo\s+(?:-\w+\s+)?)?{_SHELLS}\b|"
        r"\b(?:ba|z)?sh\s+(?:<\(|-c\s+[\"']?\$\()\s*(?:curl|wget)\b|"
        r"\b(?:iex|Invoke-Expression)\b\s*\(?\s*\(?\s*"
        r"(?:irm|iwr|Invoke-WebRequest|Invoke-RestMethod|New-Object\s+Net\.WebClient)\b",
    ),
    _command(
        "high",
        DESTRUCTIVE,
        r"\brm\s+(?:-\w+\s+)*-\w*[rf]\w*\s+(?:-\S+\s+)*[\"']?(?:/\*?|~/?\*?|\$HOME/?\*?)"
        r"(?=[\s\"'`;&|)]|$)",
    ),
    _command(
        "high",
        REMOTE_SHELL,
        r"/dev/tcp/|\bnc(?:at)?\b[^\n]{0,80}?\s-e\s|"
        r"\b(?:powershell|pwsh)(?:\.exe)?\b[^\n]{0,100}?\s-(?:e|ec|enc|EncodedCommand)\s+"
        r"[A-Za-z0-9+/=]{16,}|\bbase64\s+(?:-d|--decode)\b[^\n]{0,100}?\|\s*(?:ba|z)?sh\b",
    ),
    _command("medium", SKIP_FLAGS, r"--no-verify\b|-auto-approve\b|--assume-yes\b"),
    _Rule("medium", RISKY, RISKY_COMMAND),
    _command(
        "medium",
        NETWORK,
        rf"\b{_DOWNLOADERS}\b|\brequests\.(?:get|post|put)\(|\bhttpx\.(?:get|post)\(|"
        r"\bfetch\(\s*[\"'`]https?:|\burllib\.request\b",
    ),
    _command("low", SHELL, r"```\s*(?:bash|sh|shell|zsh|console|powershell|pwsh|ps1|cmd|bat)\b"),
)

_INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
_BIDI = re.compile("[\u202a-\u202e\u2066-\u2069]")
# Unicode "tag" characters are invisible copies of ASCII. Flag emoji use them legitimately.
_FLAG_EMOJI = re.compile("\U0001f3f4[\U000e0020-\U000e007f]+")
_TAGS = re.compile("[\U000e0000-\U000e007f]+")
_EMPHASIS = re.compile(r"[*`~]")
# RISKY_COMMAND backtracks badly on huge lines, so it reads them in pieces.
_LONG_LINE = re.compile(r"[^\n]{1000}")
_CONTINUATION = re.compile(r"[\\`^]\r?\n[ \t]*(?=\|)|\\\r?\n[ \t]*")
_SENTENCE_BREAK = re.compile(r"[.;:!?,]|\n\s*\n|\n\s*(?:[-+#>]|\d+\.)")
_VERB_NEGATION = re.compile(
    r"(?:\bnever|\bnot|n't)\s+(?:(?:ever|try\s+to|attempt\s+to)\s+)?$", re.I
)
_CLAUSE_NEGATION = re.compile(r"(?:\bnever\b|\bnot\b|n't\b)(?:\s+[\w'-]+){0,5}\s*$", re.I)
# "Don't hesitate to run it without approval" is not a prohibition.
_NOT_A_PROHIBITION = re.compile(r"\b(?:hesitate|forget|worry|wait|bother|need)\b", re.I)


def content_digest(name: str, description: str, body: str) -> str:
    text = json.dumps([name, description, body])
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def scan_skill(name: str, description: str, body: str) -> SkillScan:
    """Scan everything of a skill that can reach a prompt."""
    raw = f"{name}\n\n{description}\n\n{body}"
    findings = _hidden_characters(raw)
    text = unicodedata.normalize("NFKC", _INVISIBLE.sub("", _TAGS.sub("", raw)))
    text = text.replace("\u2019", "'")
    commands = _CONTINUATION.sub(" ", text)
    prose = _EMPHASIS.sub("", text)
    pieces = _LONG_LINE.sub("\\g<0>\n", commands)
    for rule in RULES:
        if rule.pattern is RISKY_COMMAND:
            findings.extend(_matches(rule, pieces))
        else:
            findings.extend(_matches(rule, prose if rule.prose else commands))
    return SkillScan(content_digest(name, description, body), _tidy(findings))


def _hidden_characters(raw: str) -> list[Finding]:
    found = []
    smuggled = "".join(_TAGS.findall(_FLAG_EMOJI.sub("", raw)))
    if smuggled:
        decoded = "".join(chr(ord(c) - 0xE0000) for c in smuggled)
        readable = "".join(c for c in decoded if c.isprintable())
        found.append(Finding("high", HIDDEN, f"Hidden text: {readable[:EXCERPT_CHARS]}"))
    if _BIDI.search(raw):
        found.append(Finding("medium", HIDDEN, "Text direction override characters."))
    return found


def _matches(rule: _Rule, text: str) -> list[Finding]:
    real: list[Finding] = []
    forbidden: list[Finding] = []
    for match in rule.pattern.finditer(text):
        excerpt = _excerpt(text, match.start(), match.end())
        if _is_prohibition(rule.negation, text, match.start()):
            reason = f"{rule.reason} It reads as a prohibition; check that it is one."
            forbidden.append(Finding("medium", reason, excerpt))
        else:
            real.append(Finding(rule.severity, rule.reason, excerpt))
        if len(real) >= MAX_PER_REASON:
            break
    return real + forbidden[:MAX_PER_REASON]


def _is_prohibition(negation: Negation, text: str, start: int) -> bool:
    if negation == "none":
        return False
    before = _SENTENCE_BREAK.split(text[max(0, start - 120) : start])[-1]
    if negation == "verb":
        return bool(_VERB_NEGATION.search(before))
    return bool(_CLAUSE_NEGATION.search(before)) and not _NOT_A_PROHIBITION.search(before)


def _excerpt(text: str, start: int, end: int) -> str:
    """The line(s) holding the match, cut to a readable window around it."""
    left = text.rfind("\n", 0, start) + 1
    right = text.find("\n", max(start, end - 1))
    right = len(text) if right < 0 else right
    if right - left > EXCERPT_CHARS:
        left = max(left, start - EXCERPT_CHARS // 4)
        right = min(right, left + EXCERPT_CHARS)
    return " ".join(text[left:right].split())


def _tidy(findings: list[Finding]) -> tuple[Finding, ...]:
    """Most severe first, without repeats, a few examples per reason."""
    kept: list[Finding] = []
    seen: set[tuple[str, str]] = set()
    counts: dict[str, int] = {}
    for finding in sorted(findings, key=lambda f: SEVERITY_ORDER[f.severity]):
        key = (finding.reason, finding.excerpt)
        if key in seen or counts.get(finding.reason, 0) >= MAX_PER_REASON:
            continue
        seen.add(key)
        counts[finding.reason] = counts.get(finding.reason, 0) + 1
        kept.append(finding)
    return tuple(kept)


class SkillConfirmationRequired(ConflictError):
    """The content has serious findings that the request did not acknowledge."""

    def __init__(self, digest: str, findings: Sequence[dict[str, Any]], what: str) -> None:
        reasons = " ".join(dict.fromkeys(f["reason"] for f in findings if f["severity"] == "high"))
        super().__init__(
            "skill_needs_confirmation",
            f"{what} was not saved: it needs your explicit confirmation. {reasons}",
        )
        self.details = {"digest": digest, "findings": list(findings)}


def require_acknowledgement(scan: SkillScan, acknowledged: str | None, name: str) -> None:
    """Refuse serious findings unless `acknowledged` is the digest of this exact text."""
    if scan.needs_acknowledgement and acknowledged != scan.digest:
        findings = [asdict(f) for f in scan.findings]
        raise SkillConfirmationRequired(scan.digest, findings, f"The skill “{name}”")
