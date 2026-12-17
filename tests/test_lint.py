"""Lint parsing and the shared gate."""

import json
from pathlib import Path

from memfix.lint import era, lint_facts, parse_file, parse_text_block
from memfix.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_fixture_export_is_clean():
    facts = parse_file(ROOT / "tests" / "fixtures" / "export.jsonl")
    assert len(facts) == 2
    assert facts[0].bot == "export"
    assert facts[1].type == "user_profile"
    assert facts[1].lib == "/me/profile"
    assert era(facts[0]) == "new"
    assert era(facts[1]) == "legacy"
    report = lint_facts(facts)
    assert report.exit_code == 0
    assert report.violations == 0
    assert report.warnings == 0


def test_bullets_skip_short_lines_and_flag_cuts(tmp_path):
    path = tmp_path / "MEMORY-EXPORT.md"
    long_fact = ("Bot Alpha keeps a synthetic widget. " * 20).strip()
    assert len(long_fact) >= 500
    path.write_text(
        "\n".join(
            [
                "# Notes",
                "- Tiny",
                "- Bot Alpha keeps a synthetic blue widget on shelf three.",
                f"- (learned 2026-12-17) {long_fact}",
                "- Bot Alpha note [truncated]",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    facts = parse_file(path, bot="bot-alpha")
    assert len(facts) == 3
    assert facts[1].date == "2026-12-17"
    report = lint_facts(facts)
    assert report.violations == 2
    assert report.exit_code == 1
    assert any(row["truncated"] == "truncated marker" for row in report.rows)
    assert any(row["truncated"] is None and row["chars"] >= 500 for row in report.rows)


def test_warn_band_and_strict(tmp_path, capsys):
    path = tmp_path / "memory.jsonl"
    warn = ("w" * 460) + "."
    ok = "Bot Alpha keeps a synthetic blue widget on shelf three."
    path.write_text(json.dumps({"text": warn, "date": "2026-12-17"}) + "\n" + json.dumps({"text": ok}) + "\n", encoding="utf-8")
    code = main([str(path), "--bot", "bot-alpha", "--state", str(tmp_path / "state")])
    captured = capsys.readouterr()
    assert code == 0
    assert "WARN" in captured.out
    assert "0 violations, 1 warnings" in captured.err
    strict = main([str(path), "--bot", "bot-alpha", "--strict", "--state", str(tmp_path / "state")])
    assert strict == 1


def test_text_block_skips_headers():
    facts = parse_text_block("| a | b |\n**bold**\n- Bot Alpha keeps a synthetic blue widget.", "mem.md", "bot-alpha")
    assert len(facts) == 1
    assert facts[0].text.startswith("Bot Alpha")
