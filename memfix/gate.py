"""Shared length and cut-text gate.

Suitable for export, verify, and load checks. A fact hard-fails at 500
characters or more (``max_chars`` defaults to 499) and when it looks cut.
Lengths from the target through ``max_chars`` warn. The default target is 450,
so the warning band is 451–499.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

# A fact ends cleanly when its last character is one of these.
TERMINAL = tuple(".!?\"')\u201d\u2019]`*")

# Markers are cut signals at any length. Ellipsis counts only at the end.
_CUT_OFF = re.compile(r"\[\s*(?:text\s+)?cut off\b[^]]*\]?", re.IGNORECASE)
_TRUNCATED = re.compile(r"\[\s*truncated\b[^]]*\]?", re.IGNORECASE)
_TRIMMED = re.compile(r"\(\s*trimmed\s*\)", re.IGNORECASE)
_ELLIPSIS_END = re.compile(r"(?:\u2026|\.{3})[\"'\u201d\u2019)\]]*\s*$")
_MID_WORD = re.compile(
    r"(?:[-/]\s*)$"
    r"|(?:\s[A-Za-z])$"
    r"|(?:\b(?:and|or|the|a|an|of|to|because|with|for|that|in|on|as|at|by|from|into|over)\b\s*)$",
    re.IGNORECASE,
)

# Missing terminal punctuation is only a cut signal past this length.
_SHORT_OK = 120


def looks_cut(text: str) -> str | None:
    """Return a reason when ``text`` looks cut, truncated, or unfinished.

    Cut, truncated, and trimmed markers match at any length. A trailing
    ellipsis does too. Past 120 characters, a mid-word ending or a missing
    final punctuation mark is also a cut.
    """

    if not isinstance(text, str):
        raise TypeError("text must be a str")
    stripped = text.rstrip()
    if not stripped:
        return None
    if _CUT_OFF.search(stripped):
        return "cut-off marker"
    if _TRUNCATED.search(stripped):
        return "truncated marker"
    if _TRIMMED.search(stripped):
        return "trimmed marker"
    if _ELLIPSIS_END.search(stripped):
        return "ellipsis marker"
    if len(stripped) > _SHORT_OK and not stripped.endswith(TERMINAL):
        if _MID_WORD.search(stripped):
            return "ends mid-word"
        return "missing final punctuation"
    return None


@dataclass(frozen=True)
class FactCheck:
    """Result of :func:`check_fact`.

    ``level`` is ``ok``, ``warn``, or ``fail``. ``passed`` is true for ``ok``
    and ``warn``; loaders that must stay on the 450 target should require
    ``level == "ok"``.
    """

    level: str
    chars: int
    cut: str | None
    reason: str | None
    max_chars: int
    target_chars: int

    @property
    def passed(self) -> bool:
        return self.level != "fail"

    def as_dict(self) -> dict:
        return {
            "level": self.level,
            "chars": self.chars,
            "cut": self.cut,
            "reason": self.reason,
            "max_chars": self.max_chars,
            "target_chars": self.target_chars,
            "passed": self.passed,
        }


def check_fact(text: str, max_chars: int = 499, target_chars: int = 450) -> FactCheck:
    """Gate one fact.

    Hard-fail when the text looks cut or when ``len(text) > max_chars``.
    With the defaults that is every fact of 500 characters or more, since
    499 is the greatest legal length. Warn when the length is over
    ``target_chars`` and still within ``max_chars`` (451–499 by default).
    """

    if not isinstance(text, str):
        raise TypeError("text must be a str")
    if max_chars < 1 or target_chars < 0 or target_chars > max_chars:
        raise ValueError("require 0 <= target_chars <= max_chars and max_chars >= 1")
    n = len(text)
    cut = looks_cut(text)
    over = n > max_chars
    if cut and over:
        reason = f"{cut}; length {n} exceeds {max_chars}"
        level = "fail"
    elif cut or over:
        reason = cut if cut else f"length {n} exceeds {max_chars}"
        level = "fail"
    elif n > target_chars:
        reason = f"length {n} is over the {target_chars} target"
        level = "warn"
    else:
        reason = None
        level = "ok"
    return FactCheck(
        level=level,
        chars=n,
        cut=cut,
        reason=reason,
        max_chars=max_chars,
        target_chars=target_chars,
    )
