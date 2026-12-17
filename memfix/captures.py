"""Append-only per-bot capture logs.

State is folded on the composite key ``(bot, sha256)``. A status event is
written only to ``captures/<slug>.jsonl`` and never applied to another bot,
even when the fact text (and therefore the sha256) is identical.
"""

from __future__ import annotations

from dataclasses import dataclass
import datetime as dt
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

from memfix.split import split_fact


class CaptureLookupError(Exception):
    """A sha prefix matched zero captures or more than one capture for a bot."""

    def __init__(self, message: str):
        super().__init__(message)
        self.code = 2


def now_et() -> dt.datetime:
    try:
        from zoneinfo import ZoneInfo

        return dt.datetime.now(ZoneInfo("America/New_York"))
    except Exception:
        return dt.datetime.now()


def stamp(moment: dt.datetime | None = None) -> str:
    current = moment or now_et()
    return current.strftime("%Y-%m-%d %H:%M %Z").strip()


def slugify(name: str) -> str:
    """Turn a display name into a capture-file slug."""

    text = name.split("\u00b7")[0]
    text = re.sub(r"^(Dr\.?\s+)", "", text.strip())
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()


def capture_files(captures_dir: Path, bot: str | None = None) -> list[Path]:
    """Return capture logs. Directory globs are sorted by path."""

    directory = Path(captures_dir)
    if bot is not None:
        slug = slugify(bot)
        if not slug:
            return []
        path = directory / f"{slug}.jsonl"
        return [path] if path.is_file() else []
    if not directory.is_dir():
        return []
    return sorted(path for path in directory.glob("*.jsonl") if path.is_file())


def read_jsonl(path: Path) -> list[tuple[int, dict]]:
    rows: list[tuple[int, dict]] = []
    with path.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as exc:
                print(f"skip {path}:{line_no}: {exc}", file=sys.stderr)
                continue
            if isinstance(rec, dict):
                rows.append((line_no, rec))
    return rows


def iter_records(captures_dir: Path, bot: str | None = None):
    """Yield ``(file_bot, line_no, record)`` from capture logs, files sorted."""

    for path in capture_files(captures_dir, bot):
        file_bot = path.stem
        for line_no, rec in read_jsonl(path):
            yield file_bot, line_no, rec


def load_captures(captures_dir: Path, bot: str | None = None) -> dict[tuple[str, str], dict]:
    """Fold capture lines and status events on ``(bot, sha256)``.

    A status event applies only inside the file named for that bot. The same
    sha256 in another bot's file is a different fact.
    """

    folded: dict[tuple[str, str], dict] = {}
    pending: dict[tuple[str, str], dict] = {}
    for file_bot, _line_no, rec in iter_records(captures_dir, bot):
        if rec.get("event") == "status":
            declared = rec.get("bot") or file_bot
            sha = rec.get("sha256")
            if declared != file_bot or not isinstance(sha, str):
                continue
            key = (file_bot, sha)
            pending[key] = rec
            if key in folded:
                _apply_status(folded[key], rec)
            continue
        sha = rec.get("sha256")
        if not isinstance(sha, str):
            continue
        owner = rec.get("bot") or file_bot
        key = (str(owner), sha)
        folded.setdefault(key, dict(rec))
        if key in pending:
            _apply_status(folded[key], pending[key])
    return folded


def _apply_status(record: dict, event: dict) -> None:
    record["status"] = event.get("status")
    if event.get("at_et"):
        record["status_at_et"] = event["at_et"]
    if event.get("reason"):
        record["status_reason"] = event["reason"]


def capture(
    text: str,
    bot: str,
    mtype: str,
    meta: str,
    *,
    captures_dir: Path,
    source: str = "captured",
    source_path: str | None = None,
    note: str | None = None,
    limit: int = 450,
    quiet: bool = False,
) -> bool:
    """Append one capture. Return False when this bot already has the sha256."""

    body = text.strip()
    slug = slugify(bot)
    if not slug:
        raise CaptureLookupError("bot slug is empty")
    digest = sha256_text(body)
    existing = load_captures(captures_dir, slug)
    if (slug, digest) in existing:
        if not quiet:
            print(f"duplicate, already captured: {digest[:12]}")
        return False
    parts, tail, flags = split_fact(body, limit=limit)
    record = {
        "captured_at_et": stamp(),
        "bot": slug,
        "memory_type": mtype,
        "file_or_meta": meta,
        "char_count": len(body),
        "full_text": body,
        "sha256": digest,
        "status": "open",
        "source": source,
        "source_path": source_path,
        "proposed_parts": parts,
        "part_lengths": [len(part) for part in parts],
        "cut_tail": tail,
        "flags": flags,
        "note": note,
    }
    path = Path(captures_dir) / f"{slug}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    if not quiet:
        print(f"captured {slug} {digest[:12]} ({len(body)} chars, {len(parts)} proposed parts)")
    return True


def resolve_sha(captures_dir: Path, bot: str, prefix: str) -> str:
    """Return the one sha256 for ``bot`` that starts with ``prefix``."""

    slug = slugify(bot)
    if not slug:
        raise CaptureLookupError("bot slug is empty")
    if not prefix:
        raise CaptureLookupError("sha prefix is empty")
    folded = load_captures(captures_dir, slug)
    matches = sorted(sha for (owner, sha) in folded if owner == slug and sha.startswith(prefix))
    if not matches:
        raise CaptureLookupError(
            f"no capture for bot {slug} matches sha prefix {prefix} "
            f"(looked only in captures/{slug}.jsonl)"
        )
    if len(matches) > 1:
        shown = ", ".join(item[:12] for item in matches)
        raise CaptureLookupError(
            f"sha prefix {prefix} matches {len(matches)} captures for bot {slug}: {shown}"
        )
    return matches[0]


def mark(
    prefix: str,
    bot: str,
    *,
    captures_dir: Path,
    status: str = "rewritten",
    reason: str | None = None,
) -> str:
    """Append a status event to ``captures/<bot>.jsonl`` only. Return the full sha256."""

    slug = slugify(bot)
    digest = resolve_sha(captures_dir, slug, prefix)
    event = {
        "event": "status",
        "bot": slug,
        "sha256": digest,
        "status": status,
        "at_et": stamp(),
    }
    if reason:
        event["reason"] = reason
    path = Path(captures_dir) / f"{slug}.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    print(f"{digest[:12]} -> {status} ({slug})")
    return digest


@dataclass(frozen=True)
class Misfile:
    status_file: str
    line: int
    sha256: str
    declared_bot: str
    capture_files: tuple[str, ...]
    issue: str

    def as_dict(self) -> dict:
        return {
            "status_file": self.status_file,
            "line": self.line,
            "sha256": self.sha256,
            "declared_bot": self.declared_bot,
            "capture_files": list(self.capture_files),
            "issue": self.issue,
        }


def repair_misfiled(captures_dir: Path) -> list[Misfile]:
    """Report status events whose capture lives in a different bot's file.

    Read-only: this function does not create, rewrite, or append files.
    """

    directory = Path(captures_dir)
    captures: list[tuple[str, str, str]] = []
    statuses: list[tuple[str, int, dict]] = []
    for file_bot, line_no, rec in iter_records(directory):
        if rec.get("event") == "status":
            statuses.append((file_bot, line_no, rec))
            continue
        sha = rec.get("sha256")
        if isinstance(sha, str):
            owner = str(rec.get("bot") or file_bot)
            captures.append((file_bot, owner, sha))

    by_pair: dict[tuple[str, str], list[str]] = {}
    by_sha: dict[str, list[str]] = {}
    for file_bot, owner, sha in captures:
        by_pair.setdefault((owner, sha), [])
        if file_bot not in by_pair[(owner, sha)]:
            by_pair[(owner, sha)].append(file_bot)
        by_sha.setdefault(sha, [])
        if file_bot not in by_sha[sha]:
            by_sha[sha].append(file_bot)

    findings: list[Misfile] = []
    for file_bot, line_no, rec in statuses:
        sha = rec.get("sha256")
        if not isinstance(sha, str):
            continue
        declared = str(rec.get("bot") or file_bot)
        issues: list[str] = []
        if rec.get("bot") and rec["bot"] != file_bot:
            issues.append("status bot does not match the capture file")
        pair_files = tuple(by_pair.get((declared, sha), ()))
        sha_files = tuple(by_sha.get(sha, ()))
        if pair_files and file_bot not in pair_files:
            issues.append("capture lives in a different bot file")
        elif not pair_files and sha_files and file_bot not in sha_files:
            issues.append("capture lives in a different bot file")
        elif not pair_files and not sha_files:
            issues.append("no capture record for this status event")
        if not issues:
            continue
        where = tuple(f"{name}.jsonl" for name in (pair_files or sha_files))
        findings.append(
            Misfile(
                status_file=f"{file_bot}.jsonl",
                line=line_no,
                sha256=sha,
                declared_bot=declared,
                capture_files=where,
                issue="; ".join(issues),
            )
        )
    findings.sort(key=lambda item: (item.status_file, item.line, item.sha256))
    return findings


def format_rewrite_pack(bot: str, captures_dir: Path) -> str:
    """Render open captures and the exact mark command for each one."""

    slug = slugify(bot)
    if not slug:
        raise CaptureLookupError("bot slug is empty")
    folded = load_captures(captures_dir, slug)
    open_caps = [rec for (owner, _sha), rec in folded.items() if owner == slug and rec.get("status") == "open"]
    # File order follows sorted capture logs, then append order.
    if not open_caps:
        return f"No open captures for {slug}.\n"
    lines = [
        f"# Rewrite pack for {slug}: {len(open_caps)} open capture(s)",
        "For each: forget the old fact (match its opening words), save each part as its own fact,",
        "then run the mark command printed under that fact.",
        "",
    ]
    for index, rec in enumerate(open_caps, 1):
        digest = rec["sha256"]
        lines.append(
            f"## {index}. sha256 {digest}  ({rec.get('memory_type')}, {rec.get('char_count')} chars, {rec.get('source')})"
        )
        preview = str(rec.get("full_text") or "")[:90]
        lines.append(f"Old fact starts: {preview}")
        if rec.get("cut_tail"):
            lines.append(f"LOST TAIL (not in the parts; recover it from source): {rec['cut_tail']}")
        for flag in rec.get("flags") or []:
            lines.append(f"Note: {flag}")
        for part_no, part in enumerate(rec.get("proposed_parts") or [], 1):
            lines.append(f"Part {part_no} ({len(part)} chars):")
            lines.append(part)
        lines.append(f"memfix --mark-rewritten {digest} --bot {slug}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
