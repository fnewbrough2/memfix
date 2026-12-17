"""Search caller-supplied transcript exports for a longer copy of a cut fact.

Paths are explicit. This module does not walk implicit directories.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path


@dataclass(frozen=True)
class TranscriptHit:
    path: str
    line_no: int
    text: str
    extra_chars: int


def search_transcripts(
    paths: list[str] | tuple[str, ...],
    needle: str,
    *,
    min_extra: int = 1,
) -> list[TranscriptHit]:
    """Return hits whose text contains ``needle`` and is longer by ``min_extra``.

    ``paths`` are transcript exports in JSONL, JSON, or plain text. Results
    are ordered by path, then line number.
    """

    if not needle or not needle.strip():
        raise ValueError("needle must be non-empty")
    needle_s = needle.strip()
    hits: list[TranscriptHit] = []
    for path in paths:
        for line_no, text in iter_export_lines(path):
            if needle_s not in text:
                continue
            extra = len(text) - len(needle_s)
            if extra < min_extra:
                continue
            hits.append(
                TranscriptHit(path=str(path), line_no=line_no, text=text.strip(), extra_chars=extra)
            )
    hits.sort(key=lambda hit: (hit.path, hit.line_no))
    return hits


def iter_export_lines(path: str | Path):
    """Yield ``(line_no, text)`` fragments from one export file."""

    file_path = Path(path)
    raw = file_path.read_text(encoding="utf-8", errors="replace")
    suffix = file_path.suffix.lower()
    if suffix == ".json":
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            yield from _plain_lines(raw)
            return
        for index, text in enumerate(iter_strings(payload), 1):
            yield index, text
        return
    if suffix == ".jsonl":
        for line_no, line in enumerate(raw.splitlines(), 1):
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                yield line_no, line
                continue
            strings = list(iter_strings(payload))
            if strings:
                for text in strings:
                    yield line_no, text
            else:
                yield line_no, line
        return
    yield from _plain_lines(raw)


def iter_strings(value):
    """Yield every string nested in JSON-like data, in walk order."""

    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from iter_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_strings(item)


def _plain_lines(raw: str):
    for line_no, line in enumerate(raw.splitlines(), 1):
        if line.strip():
            yield line_no, line
