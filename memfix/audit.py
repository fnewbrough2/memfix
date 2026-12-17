"""Scan exports and write ``history.csv`` plus ``latest.json`` under the state dir."""

from __future__ import annotations

import csv
import datetime as dt
import glob
import json
import os
from pathlib import Path
import re

from memfix.captures import load_captures, now_et, sha256_text, slugify
from memfix.config import Settings
from memfix.gate import looks_cut
from memfix.lint import Fact, bot_from_path, era, is_shared, parse_file, skipped_path

HIST_COLS = [
    "date_et",
    "source",
    "source_file",
    "total_facts",
    "over_500",
    "warn_480_499",
    "looks_truncated",
    "over_500_new",
    "truncated_new",
    "over_500_legacy",
    "truncated_legacy",
    "captures_open",
    "captures_rewritten",
    "notes",
]
NUM_COLS = HIST_COLS[3:13]

_EXPORT_PATTERNS = [
    "**/raw/memory-raw.jsonl",
    "**/exports/*/memory.jsonl",
    "**/memory/MEMORY-EXPORT.md",
    "**/memory/memory.jsonl",
    "**/memory/*backup*.md",
    "**/memory/profile.md",
    "**/memory-legacy/*.md",
    "**/bot-backup/*.md",
    "**/backup/bots/*.md",
]
_BACKUP_PATTERNS = [
    "**/*memory-raw*.jsonl",
    "**/memory*.jsonl",
    "**/*long-facts*.json",
]
_SKIP_PARTS = {"backup", "backups", "superseded", "scratch"}


def glob_sorted(pattern: str) -> list[str]:
    """``glob.glob`` sorted by path so directory order is stable."""

    return sorted(glob.glob(pattern, recursive=True))


def candidate_files(roots: tuple[str, ...] | list[str], *, include_backups: bool = False) -> list[str]:
    patterns = list(_EXPORT_PATTERNS)
    if include_backups:
        patterns.extend(_BACKUP_PATTERNS)
    seen: set[str] = set()
    found: list[str] = []
    for root in roots:
        for pattern in patterns:
            for path in glob_sorted(os.path.join(root, pattern)):
                if path in seen or skipped_path(path):
                    continue
                parts = set(Path(path).parts)
                if "captures" in parts:
                    continue
                if not include_backups and ((parts & _SKIP_PARTS) or any("-backups" in part for part in parts)):
                    continue
                seen.add(path)
                found.append(path)
    return sorted(found)


def roster(agents_dir: str | None) -> dict[str, str]:
    """Map slug to display name from a configured agent directory.

    The directory is optional. When it is unset or missing, the roster is empty
    and audits rely on files discovered under the scan roots.
    """

    if not agents_dir or not os.path.isdir(agents_dir):
        return {}
    found: dict[str, str] = {}
    for directory in glob_sorted(os.path.join(agents_dir, "*/")):
        name = None
        for path in glob_sorted(directory + "*.json"):
            try:
                raw = Path(path).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            match = re.search(r'"name":\s*"([^"]{3,80})"', raw)
            if match:
                name = match.group(1)
                break
        if not name or re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", name):
            continue
        found[slugify(name)] = name
    return found


def canon(slug: str, known: list[str]) -> str:
    if slug in known:
        return slug
    hits = [item for item in known if item.startswith(slug + "-")]
    return hits[0] if len(hits) == 1 else slug


def newest_per_bot(settings: Settings, *, include_backups: bool = False) -> dict[str, str]:
    known = sorted(roster(settings.agents_dir))
    best: dict[str, tuple] = {}
    for path in candidate_files(settings.scan_roots, include_backups=include_backups):
        if "/migration/" in path and not path.endswith(".jsonl"):
            continue
        slug = canon(bot_from_path(path), known)
        kind = 2 if path.endswith("memory-raw.jsonl") else 1
        modified = os.path.getmtime(path)
        key = (dt.date.fromtimestamp(modified), kind, modified, path)
        if slug not in best or key > best[slug]:
            best[slug] = key
    return {slug: key[-1] for slug, key in sorted(best.items())}


def summarize(facts: list[Fact], *, hard: int, warn: int, rule_date: str) -> dict:
    counts = {
        "total_facts": len(facts),
        "over_500": 0,
        "warn_480_499": 0,
        "looks_truncated": 0,
        "over_500_new": 0,
        "truncated_new": 0,
        "over_500_legacy": 0,
        "truncated_legacy": 0,
        "undated": 0,
    }
    for fact in facts:
        n = len(fact.text)
        cut = looks_cut(fact.text)
        bucket = era(fact, rule_date)
        if bucket is None:
            counts["undated"] += 1
        if n >= hard:
            counts["over_500"] += 1
            if bucket:
                counts["over_500_" + bucket] += 1
        elif n >= warn:
            counts["warn_480_499"] += 1
        if cut:
            counts["looks_truncated"] += 1
            if bucket:
                counts["truncated_" + bucket] += 1
    return counts


def _capcount(folded: dict, slug: str) -> tuple[int, int]:
    mine = [rec for (owner, _sha), rec in folded.items() if owner == slug]
    open_n = sum(rec.get("status") == "open" for rec in mine)
    rewritten_n = sum(rec.get("status") == "rewritten" for rec in mine)
    return open_n, rewritten_n


def write_history(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    old: list[dict] = []
    if path.exists():
        with path.open(newline="", encoding="utf-8") as handle:
            old = list(csv.DictReader(handle))
    keys = {(row["date_et"], row["source"]) for row in rows}
    old = [row for row in old if (row["date_et"], row["source"]) not in keys]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=HIST_COLS, extrasaction="ignore")
        writer.writeheader()
        for row in old + rows:
            writer.writerow({column: row.get(column, "") for column in HIST_COLS})


def _blank_counts() -> dict:
    return {column: "no data" for column in NUM_COLS[:8]}


def audit(settings: Settings, record: list[tuple[str, str]] | None = None, *, include_backups: bool = False) -> dict:
    today = now_et().strftime("%Y-%m-%d")
    folded = load_captures(settings.captures_dir)
    rows: list[dict] = []
    if record:
        for name, path in record:
            facts = parse_file(path, bot=name)
            counts = summarize(facts, hard=settings.hard, warn=settings.warn, rule_date=settings.rule_date)
            slug = "shared-profile" if name.lower().startswith("shared") else slugify(name)
            open_n, rewritten_n = _capcount(folded, slug)
            note = "recall dump; a fact at the hard limit is a cut fact"
            if counts["undated"]:
                note += f"; {counts['undated']} undated facts not split new/legacy"
            counts.pop("undated")
            rows.append(
                {
                    "date_et": today,
                    "source": name,
                    "source_file": path,
                    "captures_open": open_n,
                    "captures_rewritten": rewritten_n,
                    "notes": note,
                    **counts,
                }
            )
    else:
        newest = newest_per_bot(settings, include_backups=include_backups)
        team = roster(settings.agents_dir)
        shared: dict[str, Fact] = {}
        for slug in sorted(set(team) | set(newest)):
            if slug in {"shared", "shared-profile"}:
                continue
            open_n, rewritten_n = _capcount(folded, slug)
            if slug not in newest:
                rows.append(
                    {
                        "date_et": today,
                        "source": slug,
                        "source_file": "",
                        "captures_open": open_n,
                        "captures_rewritten": rewritten_n,
                        "notes": "no memory export under the scan roots",
                        **_blank_counts(),
                    }
                )
                continue
            path = newest[slug]
            all_facts = parse_file(path, bot=slug)
            own = [fact for fact in all_facts if not is_shared(fact)]
            for fact in all_facts:
                if is_shared(fact):
                    shared.setdefault(sha256_text(fact.text), fact)
            counts = summarize(own, hard=settings.hard, warn=settings.warn, rule_date=settings.rule_date)
            age = dt.date.fromtimestamp(os.path.getmtime(path)).isoformat()
            note = f"own facts only (shared profile counted once below); export dated {age}"
            if age < settings.rule_date:
                note += "; export predates the rule, so new columns are 0 by construction"
            if counts["undated"]:
                note += f"; {counts['undated']} undated"
            if not path.endswith("memory-raw.jsonl"):
                note += "; processed export (long facts may be held out)"
            counts.pop("undated")
            rows.append(
                {
                    "date_et": today,
                    "source": slug,
                    "source_file": path,
                    "captures_open": open_n,
                    "captures_rewritten": rewritten_n,
                    "notes": note,
                    **counts,
                }
            )
        if shared:
            counts = summarize(
                list(shared.values()), hard=settings.hard, warn=settings.warn, rule_date=settings.rule_date
            )
            open_n, rewritten_n = _capcount(folded, "shared-profile")
            counts.pop("undated")
            rows.append(
                {
                    "date_et": today,
                    "source": "shared-profile (export)",
                    "source_file": "union of the bot dumps above",
                    "captures_open": open_n,
                    "captures_rewritten": rewritten_n,
                    "notes": "deduplicated shared user_profile facts seen in bot exports",
                    **counts,
                }
            )
    write_history(settings.history_path, rows)

    def _num(column: str) -> int:
        return sum(row[column] for row in rows if isinstance(row.get(column), int))

    latest = {
        "date_et": today,
        "generated_at_et": now_et().strftime("%Y-%m-%d %H:%M %Z").strip(),
        "rule_date": settings.rule_date,
        "totals": {column: _num(column) for column in NUM_COLS},
        "bots_with_data": sum(isinstance(row["total_facts"], int) for row in rows),
        "bots_no_data": [row["source"] for row in rows if row["total_facts"] == "no data"],
        "per_bot": {
            row["source"]: {**{column: row[column] for column in HIST_COLS[3:14]}, "source_file": row["source_file"]}
            for row in rows
        },
    }
    if record and settings.latest_path.exists():
        prev = json.loads(settings.latest_path.read_text(encoding="utf-8"))
        if prev.get("date_et") == today:
            prev["per_bot"].update(latest["per_bot"])
            prev["totals"] = {
                column: sum(item[column] for item in prev["per_bot"].values() if isinstance(item.get(column), int))
                for column in NUM_COLS
            }
            prev["generated_at_et"] = latest["generated_at_et"]
            latest = prev
    settings.latest_path.parent.mkdir(parents=True, exist_ok=True)
    settings.latest_path.write_text(json.dumps(latest, indent=2) + "\n", encoding="utf-8")
    return {
        "rows": rows,
        "latest": latest,
        "history_path": str(settings.history_path),
        "latest_path": str(settings.latest_path),
    }


def format_audit(result: dict) -> str:
    rows = result["rows"]
    if not rows:
        return "no audit rows\n"
    width = max(len(str(row["source"])) for row in rows)
    lines = [f"{'source':<{width}}  total  >=500  480-499  trunc  new500/newtr  leg500/legtr  caps open/rw"]
    for row in rows:
        lines.append(
            f"{row['source']:<{width}}  {row['total_facts']!s:>5}  {row['over_500']!s:>5}  "
            f"{row['warn_480_499']!s:>7}  {row['looks_truncated']!s:>5}  "
            f"{row['over_500_new']!s:>6}/{row['truncated_new']!s:<5}  "
            f"{row['over_500_legacy']!s:>6}/{row['truncated_legacy']!s:<5}  "
            f"{row['captures_open']}/{row['captures_rewritten']}"
        )
    lines.append("TOTALS " + json.dumps(result["latest"]["totals"]))
    lines.append(f"wrote {result['history_path']} and {result['latest_path']}")
    return "\n".join(lines) + "\n"
