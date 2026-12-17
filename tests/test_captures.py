"""Per-bot capture logs. Status never crosses bots that share a sha256."""

import json
from pathlib import Path

import pytest

from memfix.captures import (
    CaptureLookupError,
    capture,
    capture_files,
    format_rewrite_pack,
    load_captures,
    mark,
    repair_misfiled,
    resolve_sha,
)

FACT = "Bot Alpha and Bot Beta share this synthetic fact about a blue widget on shelf three."


def _capture_both(directory: Path) -> str:
    assert capture(FACT, "bot-alpha", "world", "world", captures_dir=directory) is True
    assert capture(FACT, "bot-beta", "world", "world", captures_dir=directory) is True
    alpha = directory / "bot-alpha.jsonl"
    beta = directory / "bot-beta.jsonl"
    alpha_row = json.loads(alpha.read_text(encoding="utf-8").splitlines()[0])
    beta_row = json.loads(beta.read_text(encoding="utf-8").splitlines()[0])
    assert alpha_row["sha256"] == beta_row["sha256"]
    return alpha_row["sha256"]


def test_mark_beta_does_not_touch_alpha(tmp_path):
    directory = tmp_path / "captures"
    digest = _capture_both(directory)
    alpha_bytes = (directory / "bot-alpha.jsonl").read_bytes()
    mark(digest, "bot-beta", captures_dir=directory, status="rewritten")
    assert (directory / "bot-alpha.jsonl").read_bytes() == alpha_bytes
    beta_lines = (directory / "bot-beta.jsonl").read_text(encoding="utf-8").splitlines()
    event = json.loads(beta_lines[-1])
    assert event["event"] == "status"
    assert event["bot"] == "bot-beta"
    assert event["sha256"] == digest
    assert event["status"] == "rewritten"
    assert event["at_et"]
    folded = load_captures(directory)
    assert folded[("bot-alpha", digest)]["status"] == "open"
    assert folded[("bot-beta", digest)]["status"] == "rewritten"
    assert set(folded) == {("bot-alpha", digest), ("bot-beta", digest)}


def test_mark_prefix_must_match_one_capture_for_that_bot(tmp_path):
    directory = tmp_path / "captures"
    directory.mkdir()
    rows = [
        {"bot": "bot-alpha", "sha256": "aaa111111111", "status": "open", "full_text": "one synthetic fact here."},
        {"bot": "bot-alpha", "sha256": "aaa222222222", "status": "open", "full_text": "two synthetic fact here."},
    ]
    path = directory / "bot-alpha.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(CaptureLookupError, match="matches 2 captures for bot bot-alpha"):
        resolve_sha(directory, "bot-alpha", "aaa")
    with pytest.raises(CaptureLookupError, match="no capture for bot bot-alpha"):
        resolve_sha(directory, "bot-alpha", "fff")
    assert resolve_sha(directory, "bot-alpha", "aaa111") == "aaa111111111"
    assert path.read_bytes() == before


def test_same_prefix_on_another_bot_is_not_a_match(tmp_path):
    directory = tmp_path / "captures"
    digest = _capture_both(directory)
    beta_before = (directory / "bot-beta.jsonl").read_bytes()
    with pytest.raises(CaptureLookupError, match="no capture for bot bot-missing"):
        mark(digest, "bot-missing", captures_dir=directory)
    assert (directory / "bot-beta.jsonl").read_bytes() == beta_before
    assert not (directory / "bot-missing.jsonl").exists()


def test_mark_resolved_records_reason_and_last_status_wins(tmp_path):
    directory = tmp_path / "captures"
    digest = _capture_both(directory)
    mark(digest[:12], "bot-alpha", captures_dir=directory, status="rewritten")
    mark(digest, "bot-alpha", captures_dir=directory, status="resolved", reason="synthetic duplicate")
    event = json.loads((directory / "bot-alpha.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert event["status"] == "resolved"
    assert event["reason"] == "synthetic duplicate"
    assert event["bot"] == "bot-alpha"
    assert load_captures(directory)[("bot-alpha", digest)]["status"] == "resolved"
    assert load_captures(directory)[("bot-beta", digest)]["status"] == "open"


def test_misfiled_status_is_reported_and_not_applied(tmp_path):
    directory = tmp_path / "captures"
    digest = _capture_both(directory)
    alpha = directory / "bot-alpha.jsonl"
    beta = directory / "bot-beta.jsonl"
    stray = {
        "event": "status",
        "bot": "bot-beta",
        "sha256": digest,
        "status": "rewritten",
        "at_et": "2026-12-17 00:00 UTC",
    }
    with alpha.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(stray) + "\n")
    before = {path.name: path.read_bytes() for path in (alpha, beta)}
    findings = repair_misfiled(directory)
    assert {path.name: path.read_bytes() for path in (alpha, beta)} == before
    assert len(findings) == 1
    found = findings[0]
    assert found.status_file == "bot-alpha.jsonl"
    assert found.declared_bot == "bot-beta"
    assert "bot-beta.jsonl" in found.capture_files
    assert "different bot" in found.issue
    folded = load_captures(directory)
    assert folded[("bot-beta", digest)]["status"] == "open"
    assert folded[("bot-alpha", digest)]["status"] == "open"


def test_rewrite_pack_prints_exact_mark_command(tmp_path):
    directory = tmp_path / "captures"
    digest = _capture_both(directory)
    pack = format_rewrite_pack("bot-beta", directory)
    assert f"memfix --mark-rewritten {digest} --bot bot-beta" in pack
    assert "--mark-rewritten" in pack and "--bot bot-beta" in pack
    assert "bot-alpha" not in pack
    mark(digest, "bot-beta", captures_dir=directory)
    assert format_rewrite_pack("bot-beta", directory) == "No open captures for bot-beta.\n"


def test_capture_files_are_sorted(tmp_path):
    directory = tmp_path / "captures"
    directory.mkdir()
    for name in ("bot-c", "bot-a", "bot-b"):
        row = {"bot": name, "sha256": name * 4, "status": "open", "full_text": "synthetic fact " + name}
        (directory / f"{name}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert [path.stem for path in capture_files(directory)] == ["bot-a", "bot-b", "bot-c"]


def test_duplicate_capture_does_not_append(tmp_path):
    directory = tmp_path / "captures"
    assert capture(FACT, "Bot Alpha", "world", "", captures_dir=directory) is True
    path = directory / "bot-alpha.jsonl"
    before = path.read_bytes()
    assert capture(FACT, "bot-alpha", "world", "", captures_dir=directory) is False
    assert path.read_bytes() == before
