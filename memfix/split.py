"""Propose-only sentence splits.

``split_fact`` never rewrites a cut tail and never closes one with a new
period. Parts are proposals sized ``<= limit`` (default 450). A cut tail is
returned separately and flagged as needing source recovery.
"""

from __future__ import annotations

import re

from memfix.gate import looks_cut

# Whitespace after a sentence end, when the next sentence starts like prose.
_SENT = re.compile(r"(?<=[.!?])[\"\u201d']?\s+(?=[A-Z\"\u201c(\[])")
_PREFIX = re.compile(r"^([^.:;]{3,110}?\)?):\s")
_PREFIX_KEEP = re.compile(r"\d{4}|\brule\b", re.IGNORECASE)
_RECOVERY = (
    "cut tail needs source recovery; propose-only, the tail was not trimmed or closed"
)


def split_fact(text: str, limit: int = 450) -> tuple[list[str], str | None, list[str]]:
    """Split ``text`` into self-contained parts of at most ``limit`` characters.

    Returns ``(parts, cut_tail, flags)``. ``limit`` is inclusive: a fact of
    exactly 450 characters stays one part when it is not cut. Cut tails are
    not shortened and are not given a new final period.
    """

    if not isinstance(text, str):
        raise TypeError("text must be a str")
    if limit < 1:
        raise ValueError("limit must be >= 1")
    raw = text.strip()
    if not raw:
        return [], None, ["empty fact"]
    if looks_cut(raw):
        return _split_cut(raw, limit)
    return _split_complete(raw, limit, flags=[])


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """Return ``[start, end)`` spans for sentences inside ``text``."""

    spans: list[tuple[int, int]] = []
    start = 0
    for match in _SENT.finditer(text):
        spans.append((start, match.start()))
        start = match.end()
    spans.append((start, len(text)))
    return [(a, b) for a, b in spans if text[a:b].strip()]


def _split_cut(raw: str, limit: int) -> tuple[list[str], str | None, list[str]]:
    flags = [_RECOVERY]
    complete: list[str] = []
    tail_start: int | None = None
    for start, end in sentence_spans(raw):
        piece = raw[start:end]
        if _sentence_is_complete(piece):
            complete.append(piece.strip())
            continue
        tail_start = start
        break
    if tail_start is None:
        flags.append("truncated with no complete sentence to keep")
        _flag_balance(raw, flags, "the cut fact")
        return [], raw, flags
    cut_tail = raw[tail_start:].strip()
    if not complete:
        flags.append("truncated with no complete sentence to keep")
        _flag_balance(raw, flags, "the cut fact")
        return [], cut_tail, flags
    head = " ".join(complete)
    parts, _, more = _split_complete(head, limit, flags=[])
    flags.extend(more)
    if cut_tail and _unbalanced(cut_tail):
        flags.append("the cut tail has an unbalanced bracket or quote; recover it from source")
    return parts, cut_tail, flags


def _sentence_is_complete(piece: str) -> bool:
    stripped = piece.strip()
    if not stripped or looks_cut(stripped):
        return False
    core = stripped.rstrip("\"'\u201d\u2019)]`*").rstrip()
    return core.endswith((".", "!", "?"))


def _split_complete(
    raw: str, limit: int, flags: list[str]
) -> tuple[list[str], str | None, list[str]]:
    if len(raw) <= limit:
        _flag_balance(raw, flags, "a part")
        return [raw], None, flags
    prefix = ""
    match = _PREFIX.match(raw)
    if match and _PREFIX_KEEP.search(match.group(1)):
        prefix = match.group(1) + ":"
    body = raw[len(prefix):].strip() if prefix else raw
    pieces: list[str] = []
    lead_len = len(prefix) + 1 if prefix else 0
    budget = limit - lead_len
    if budget < 1:
        flags.append("a part is still over the limit; split by hand")
        _flag_balance(raw, flags, "a part")
        return [raw], None, flags
    for sentence in _sentences(body):
        if len(sentence) <= budget:
            pieces.append(sentence)
            continue
        chunks = re.split(r"(?<=;)\s+", sentence)
        if any(len(chunk) > budget for chunk in chunks):
            chunks = re.split(r"(?<=,)\s+", sentence)
            flags.append("a sentence needed a comma split; review wording")
        pieces.extend(chunk for chunk in chunks if chunk)
    parts = _pack(pieces, prefix, limit)
    if any(len(part) > limit for part in parts):
        flags.append("a part is still over the limit; split by hand")
    for part in parts:
        _flag_balance(part, flags, "a part")
    return parts, None, flags


def _sentences(text: str) -> list[str]:
    return [text[start:end].strip() for start, end in sentence_spans(text)]


def _pack(pieces: list[str], prefix: str, limit: int) -> list[str]:
    lead = f"{prefix} " if prefix else ""
    parts: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current} {piece}".strip() if current else piece
        if len(lead + candidate) <= limit or not current:
            current = candidate
            continue
        parts.append(lead + current)
        current = piece
    if current:
        parts.append(lead + current)
    return parts


def _unbalanced(text: str) -> bool:
    return text.count("(") != text.count(")") or text.count('"') % 2 == 1


def _flag_balance(text: str, flags: list[str], what: str) -> None:
    if _unbalanced(text):
        message = f"{what} has an unbalanced bracket or quote; review before saving"
        if message not in flags:
            flags.append(message)
