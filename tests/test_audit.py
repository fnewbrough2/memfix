"""Audit writes history under the state dir and folds captures per bot."""

import csv
import json

from memfix.audit import audit, candidate_files, format_audit, roster
from memfix.captures import capture, mark
from memfix.config import Settings
from memfix.lint import bot_from_path


def _ended(n: int) -> str:
    return ("w" * (n - 1)) + "."


def test_candidate_files_are_sorted_and_bot_comes_from_raw(tmp_path):
    root = tmp_path / "exports"
    for slug in ("bot-zeta", "bot-alpha"):
        path = root / slug / "raw" / "memory-raw.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text("{}\n", encoding="utf-8")
        assert bot_from_path(str(path)) == slug
    found = candidate_files((str(root),))
    assert [bot_from_path(path) for path in found] == ["bot-alpha", "bot-zeta"]


def test_audit_counts_and_capture_status(tmp_path):
    root = tmp_path / "exports"
    path = root / "bot-alpha" / "raw" / "memory-raw.jsonl"
    path.parent.mkdir(parents=True)
    rows = [
        {"text": "Bot Alpha keeps a synthetic blue widget on shelf three.", "date": "2026-12-17", "memoryType": "world"},
        {"text": _ended(490), "date": "2026-12-17", "memoryType": "world"},
        {"text": _ended(510), "date": "2026-12-01", "memoryType": "world"},
        {"text": "Bot Alpha keeps a synthetic note [truncated]", "date": "2026-12-17", "memoryType": "world"},
    ]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    agents = tmp_path / "agents" / "beta"
    agents.mkdir(parents=True)
    (agents / "card.json").write_text('{"name": "Bot Beta"}\n', encoding="utf-8")
    (tmp_path / "agents" / "room").mkdir()
    (tmp_path / "agents" / "room" / "card.json").write_text(
        '{"name": "Room chat \U0001F600"}\n', encoding="utf-8"
    )
    state = tmp_path / "state"
    settings = Settings(state_dir=state, scan_roots=(str(root),), agents_dir=str(tmp_path / "agents"))
    assert roster(settings.agents_dir) == {"bot-beta": "Bot Beta"}
    capture("A synthetic capture that is long enough to store.", "bot-alpha", "world", "", captures_dir=settings.captures_dir)
    result = audit(settings)
    rendered = format_audit(result)
    assert "TOTALS" in rendered
    assert "bot-alpha" in rendered
    alpha = result["latest"]["per_bot"]["bot-alpha"]
    assert alpha["total_facts"] == 4
    assert alpha["over_500"] == 1
    assert alpha["warn_480_499"] == 1
    assert alpha["looks_truncated"] == 1
    assert alpha["over_500_legacy"] == 1
    assert alpha["over_500_new"] == 0
    assert alpha["truncated_new"] == 1
    assert alpha["captures_open"] == 1
    assert alpha["captures_rewritten"] == 0
    assert result["latest"]["per_bot"]["bot-beta"]["total_facts"] == "no data"
    assert (state / "history.csv").is_file()
    assert (state / "latest.json").is_file()
    digest = json.loads((settings.captures_dir / "bot-alpha.jsonl").read_text(encoding="utf-8").splitlines()[0])["sha256"]
    mark(digest, "bot-alpha", captures_dir=settings.captures_dir)
    again = audit(settings)
    assert again["latest"]["per_bot"]["bot-alpha"]["captures_open"] == 0
    assert again["latest"]["per_bot"]["bot-alpha"]["captures_rewritten"] == 1
    with (state / "history.csv").open(encoding="utf-8", newline="") as handle:
        history_rows = list(csv.DictReader(handle))
    sources = [row["source"] for row in history_rows]
    assert sources.count("bot-alpha") == 1
    assert sources.count("bot-beta") == 1
