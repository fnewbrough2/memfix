"""Find a longer, complete copy of a cut fact under the configured scan roots.

Scan roots come from config, ``--root``, or ``MEMFIX_SCAN_ROOTS``. Transcript
exports are read only when their path is passed in, or when they sit under a
configured root. Nothing outside those inputs is scanned.
"""

from __future__ import annotations

import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile

from memfix.audit import candidate_files, glob_sorted, newest_per_bot
from memfix.captures import capture
from memfix.config import Settings
from memfix.gate import looks_cut
from memfix.lint import is_shared, parse_file, skipped_path
from memfix.transcripts import iter_export_lines

_EXTRA_PATTERNS = [
    "**/transcripts/**/*.json",
    "**/transcripts/**/*.jsonl",
    "**/transcripts/**/*.txt",
    "**/transcripts/**/*.md",
    "**/*chat-messages.md",
    "**/packs/**/*.md",
    "**/*-text.tar.zst",
]
_CANDIDATE_SPLIT = re.compile(r'(?<!\\)"\s*[,}\]]|\\n|\s+- \((?:learned )?\d{4}-')


def strip_cut(text: str) -> str:
    """Drop a trailing cut marker for matching. Do not use this as a saved fact."""

    cleaned = text
    cleaned = re.sub(r"\s*\*{0,2}\[(?:text\s+)?cut off[^\]]*\]\*{0,2}\s*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*\*{0,2}\[truncated[^\]]*\]\*{0,2}\s*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*\(trimmed\)\s*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"(?:\u2026|\.{3})[\"'\u201d\u2019)\]]*\s*$", "", cleaned)
    return cleaned.rstrip()


def recovery_corpus(roots: tuple[str, ...] | list[str], *, include_backups: bool = True):
    """Yield ``(path, text)`` from exports under ``roots`` only."""

    for path in candidate_files(roots, include_backups=include_backups):
        for fact in parse_file(path):
            yield path, fact.text
    seen: set[str] = set()
    for root in roots:
        for pattern in _EXTRA_PATTERNS:
            for path in glob_sorted(os.path.join(root, pattern)):
                if path in seen or skipped_path(path) or "captures" in Path(path).parts:
                    continue
                seen.add(path)
                yield from _yield_long_lines(path)


def _yield_long_lines(path: str, *, min_len: int = 20):
    try:
        size = os.path.getsize(path)
    except OSError as exc:
        print(f"skip {path}: {exc}", file=sys.stderr)
        return
    if size > 50_000_000:
        return
    if path.endswith(".tar.zst"):
        yield from _yield_archive(path)
        return
    try:
        lines = list(iter_export_lines(path))
    except OSError as exc:
        print(f"skip {path}: {exc}", file=sys.stderr)
        return
    for _line_no, text in lines:
        for line in text.split("\n"):
            if len(line) > min_len:
                yield path, line


def _yield_archive(path: str):
    try:
        proc = subprocess.run(
            ["zstd", "-dc", path],
            capture_output=True,
            timeout=120,
            check=False,
        )
        if proc.returncode != 0:
            print(f"skip {path}: archive reader failed", file=sys.stderr)
            return
        with tarfile.open(fileobj=io.BytesIO(proc.stdout)) as archive:
            for member in archive:
                if not member.isfile() or member.size >= 30_000_000:
                    continue
                if not re.search(r"memor|transcript|profile\.md", member.name):
                    continue
                extracted = archive.extractfile(member)
                if extracted is None:
                    continue
                text = extracted.read().decode("utf-8", "replace")
                for line in text.splitlines():
                    if len(line) > 60:
                        yield f"{path}:{member.name}", line
    except (OSError, tarfile.TarError, subprocess.SubprocessError) as exc:
        print(f"skip {path}: {exc}", file=sys.stderr)


def recover(
    settings: Settings,
    transcript_paths: list[str] | None = None,
    *,
    include_backups: bool = True,
) -> dict:
    """Capture cut facts. Prefer a longer complete copy from the scan roots."""

    cut: dict[str, tuple[str, object]] = {}
    for slug, path in newest_per_bot(settings).items():
        for fact in parse_file(path, bot=slug):
            if looks_cut(fact.text) or len(fact.text) >= settings.hard:
                owner = "shared-profile" if is_shared(fact) else slug
                cut.setdefault(strip_cut(fact.text)[:300], (owner, fact))
    index: dict[str, list] = {}
    for key, (owner, fact) in cut.items():
        stem = strip_cut(fact.text)
        stem = stem[: max(60, len(stem) - 25)]
        stem_key = stem[:60]
        if len(stem_key) < 12:
            continue
        index.setdefault(stem_key, []).append((key, stem, owner, fact))
    found: dict[str, tuple[str, str]] = {}
    for path, line in recovery_corpus(settings.scan_roots, include_backups=include_backups):
        _consider(path, line, index, found)
    for path in transcript_paths or []:
        for _line_no, text in iter_export_lines(path):
            _consider(str(path), text, index, found)
    stats: dict[str, dict[str, int]] = {}
    for key, (owner, fact) in cut.items():
        bucket = stats.setdefault(owner, {"cut": 0, "recovered": 0})
        bucket["cut"] += 1
        if key in found:
            text, path = found[key]
            capture(
                text,
                owner,
                fact.type or "?",
                fact.lib or fact.file,
                captures_dir=settings.captures_dir,
                source="recovered",
                source_path=path,
                note=f"fuller copy of a fact cut at {len(fact.text)} chars in {fact.file}",
                limit=settings.split_limit,
                quiet=True,
            )
            bucket["recovered"] += 1
        else:
            capture(
                fact.text,
                owner,
                fact.type or "?",
                fact.lib or fact.file,
                captures_dir=settings.captures_dir,
                source="cut-unrecovered",
                source_path=fact.file,
                note="no fuller copy found; lost tail not guessed",
                limit=settings.split_limit,
                quiet=True,
            )
    return stats


def _consider(path: str, line: str, index: dict, found: dict) -> None:
    for stem_key, items in index.items():
        if len(stem_key) < 12:
            continue
        at = line.find(stem_key)
        if at < 0:
            continue
        cand = _CANDIDATE_SPLIT.split(line[at:], maxsplit=1)[0]
        cand = strip_cut(cand.replace('\\"', '"').strip())
        for key, stem, _owner, fact in items:
            original = strip_cut(fact.text)
            if cand.startswith(stem) and len(cand) > len(original) + 5 and not looks_cut(cand):
                if key not in found or len(cand) > len(found[key][0]):
                    found[key] = (cand, path)
