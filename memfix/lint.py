"""Parse memory exports and lint them with the shared gate."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import sys

from memfix.gate import check_fact
from memfix.split import split_fact

LEARNED = re.compile(r"^\((?:learned\s+)?(\d{4}-\d{2}-\d{2})\)\s*")
MEMFILE = re.compile(
    r"(/memory[^/]*\.jsonl?|/MEMORY-EXPORT\.md|/facts\.md|/memory/profile\.md|"
    r"/memory-legacy/[^/]+\.md|/memory/[^/]*backup[^/]*\.md|/bot-backup/[^/]+\.md|"
    r"/(?:user_profile|behavior|workstream|world)\.jsonl|/MEMORY-READABLE\.md|"
    r"/captures/[^/]+\.jsonl)$",
    re.IGNORECASE,
)
SKIP_PARTS = {
    "node_modules",
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "site-packages",
    "test-tmp",
    "test-out",
    "synthetic",
    "e2e",
}
RULE_DATE = "2026-12-16"


@dataclass
class Fact:
    bot: str
    file: str
    line: int
    text: str
    date: str | None = None
    type: str | None = None
    lib: str | None = None

    def as_dict(self) -> dict:
        return {
            "bot": self.bot,
            "file": self.file,
            "line": self.line,
            "text": self.text,
            "date": self.date,
            "type": self.type,
            "lib": self.lib,
        }


@dataclass
class LintReport:
    facts_checked: int = 0
    violations: int = 0
    warnings: int = 0
    strict: bool = False
    rows: list[dict] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        if self.violations:
            return 1
        if self.strict and self.warnings:
            return 1
        return 0


def parse_text_block(text: str, src: str, bot: str) -> list[Fact]:
    facts: list[Fact] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("|") or stripped.startswith("**"):
            continue
        match = re.match(r"^(?:[-*\u2022]|\d+[.)])\s+(.*)$", stripped)
        if not match:
            continue
        body = match.group(1).strip()
        date = None
        learned = LEARNED.match(body)
        if learned:
            date = learned.group(1)
            body = body[learned.end():]
        if len(body) < 20:
            continue
        facts.append(Fact(bot=bot, file=src, line=line_no, text=body, date=date))
    return facts


def parse_file(path: str | Path, bot: str | None = None) -> list[Fact]:
    file_path = Path(path)
    owner = bot or bot_from_path(str(file_path))
    try:
        raw = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"skip {file_path}: {exc}", file=sys.stderr)
        return []
    if file_path.suffix.lower() not in {".json", ".jsonl"}:
        return parse_text_block(raw, str(file_path), owner)
    rows: list[tuple[int, dict]] = []
    if file_path.suffix.lower() == ".json":
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, list):
            items = payload
        elif isinstance(payload, dict):
            items = payload.get("facts", [])
        else:
            items = []
        rows = [(index, item) for index, item in enumerate(items, 1) if isinstance(item, dict)]
    else:
        for line_no, line in enumerate(raw.splitlines(), 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                rows.append((line_no, item))
    facts: list[Fact] = []
    for line_no, item in rows:
        body = item.get("text") or item.get("full_text") or item.get("fact")
        if not isinstance(body, str) or not body.strip():
            continue
        tags = item.get("tags") or []
        lib_tags = [str(tag) for tag in tags if str(tag).startswith("lib:")]
        lib = item.get("file") or ",".join(lib_tags) or None
        if isinstance(lib, str) and not lib:
            lib = None
        facts.append(
            Fact(
                bot=owner,
                file=str(file_path),
                line=line_no,
                text=body,
                date=item.get("date") if isinstance(item.get("date"), str) else None,
                type=item.get("memoryType") or item.get("type") or item.get("memory_type"),
                lib=lib if isinstance(lib, str) else None,
            )
        )
    return facts


def bot_from_path(path: str) -> str:
    parts = path.split("/")
    if "raw" in parts:
        index = parts.index("raw")
        if index > 0:
            return parts[index - 1]
    if "exports" in parts:
        index = len(parts) - 1 - parts[::-1].index("exports")
        if index + 1 < len(parts) - 1:
            return parts[index + 1]
    if "migration" in parts:
        index = parts.index("migration")
        if index + 1 < len(parts):
            return re.sub(r"^\d+-", "", parts[index + 1])
    return os.path.splitext(os.path.basename(path))[0]


def is_shared(fact: Fact) -> bool:
    return fact.lib == "/me/profile" or fact.type == "user_profile" or fact.bot == "shared"


def era(fact: Fact, rule_date: str = RULE_DATE) -> str | None:
    date = (fact.date or "")[:10]
    if not date:
        return None
    return "new" if date >= rule_date else "legacy"


def skipped_path(path: str) -> bool:
    parts = set(Path(path).parts)
    return bool(parts & SKIP_PARTS)


def memory_files(root: str | Path) -> list[Path]:
    """Sorted memory-like files under ``root``."""

    base = Path(root)
    found: list[Path] = []
    if not base.exists():
        return found
    for path in base.rglob("*"):
        if not path.is_file() or skipped_path(str(path)):
            continue
        if MEMFILE.search(path.as_posix()):
            found.append(path)
    return sorted(found)


def lint_facts(
    facts: list[Fact],
    *,
    max_chars: int = 499,
    target_chars: int = 450,
    strict: bool = False,
) -> LintReport:
    report = LintReport(facts_checked=len(facts), strict=strict)
    for fact in facts:
        gate = check_fact(fact.text, max_chars=max_chars, target_chars=target_chars)
        if gate.level == "ok":
            continue
        if gate.level == "fail":
            report.violations += 1
            level = "VIOLATION"
        else:
            report.warnings += 1
            level = "WARN"
        parts, tail, flags = split_fact(fact.text, limit=target_chars)
        report.rows.append(
            {
                "level": level,
                "bot": fact.bot,
                "file": fact.file,
                "line": fact.line,
                "chars": gate.chars,
                "era": era(fact) or "undated",
                "truncated": gate.cut,
                "reason": gate.reason,
                "preview": fact.text[:100],
                "proposed_parts": parts,
                "cut_tail": tail,
                "flags": flags,
            }
        )
    if strict and report.warnings:
        report.violations += report.warnings
    return report


def render_rows(report: LintReport, *, as_json: bool) -> str:
    if as_json:
        return json.dumps(report.rows, indent=1, ensure_ascii=False)
    lines: list[str] = []
    for row in report.rows:
        trunc = f" truncated: {row['truncated']}" if row["truncated"] else ""
        lines.append(
            f"{row['level']} {row['bot']} {row['file']}:{row['line']} {row['chars']} chars [{row['era']}]{trunc}"
        )
        lines.append(f"    {row['preview']}...")
        lengths = [len(part) for part in row["proposed_parts"]]
        tail = row["cut_tail"]
        tail_note = f"; lost tail: ...{tail[-40:]}" if tail else ""
        lines.append(f"    split -> {len(row['proposed_parts'])} part(s) of {lengths} chars{tail_note}")
    return "\n".join(lines)


def render_summary(report: LintReport) -> str:
    return (
        f"{report.facts_checked} facts checked: {report.violations} violations, "
        f"{report.warnings} warnings (over target)."
    )


def collect_facts(paths: list[str], text: str | None, bot: str | None) -> list[Fact]:
    facts: list[Fact] = []
    owner = bot or "pasted"
    for path in paths:
        if path == "-":
            facts.extend(parse_text_block(sys.stdin.read(), "<stdin>", owner))
            continue
        file_path = Path(path)
        if file_path.is_dir():
            for child in memory_files(file_path):
                facts.extend(parse_file(child, bot))
        else:
            facts.extend(parse_file(file_path, bot))
    if text:
        chunks = [
            chunk.strip().lstrip("- ").strip()
            for chunk in re.split(r"\n\s*\n|\n(?=- )", text)
            if chunk.strip()
        ]
        for index, chunk in enumerate(chunks, 1):
            facts.append(Fact(bot=owner, file="<text>", line=index, text=chunk))
    return facts
